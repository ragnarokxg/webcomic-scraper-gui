"""
Optimized scraper utilities for the webcomic scraper application.
"""

import concurrent.futures
import threading
import time
from collections import deque
from pathlib import Path
import logging
import gc
import requests

# Import our utility modules
from utils.memory import BoundedSet, run_garbage_collection
from utils.network import normalize_url, same_origin, AdaptiveRateLimiter, DomainRateLimiters, build_optimized_session, get_with_rate_limiting, optimize_image_url
from utils.progress import OperationCancelledError
from utils.error_handling import retry_with_backoff, NetworkError, ImageDownloadError, safe_execute
from persistence.checkpoint import CheckpointManager, generate_job_id, create_checkpoint_data
import hashlib
import os
import img_scraper

logger = logging.getLogger(__name__)

def optimized_crawl_and_download(start_url, out_dir, max_pages, max_depth, offsite, max_workers,
                               stop_at_non_comic=False, page_pattern=None, ui_update_callback=None,
                               cancellation_token=None, job_id=None, resume=False):
    """
    Optimized version of crawl_and_download with memory efficiency improvements.
    
    Args:
        start_url: Starting URL
        out_dir: Output directory
        max_pages: Maximum number of pages to visit
        max_depth: Maximum crawl depth
        offsite: Whether to allow leaving the start domain
        max_workers: Maximum number of worker threads
        stop_at_non_comic: Whether to stop when non-comic images are detected
        page_pattern: Custom regex pattern to identify comic page images
        ui_update_callback: Callback function for UI updates
        
    Returns:
        dict: Results of the crawl
    """
    # Generate or use provided job ID for checkpointing
    if job_id is None:
        job_id = generate_job_id("scrape")
    
    # Initialize checkpoint manager
    checkpoint_mgr = CheckpointManager()
    
    # Use optimized session with better connection pooling
    session = build_optimized_session()
    robots = img_scraper.RobotsCache(session, img_scraper.USER_AGENT)
    
    # Create domain rate limiters for adaptive rate limiting
    rate_limiters = DomainRateLimiters()

    Path(out_dir).mkdir(parents=True, exist_ok=True)

    # Initialize state variables
    visited_pages = None
    to_visit = None
    seen_img_urls = None
    seen_hashes = None
    saved_count = 0
    skipped_count = 0
    stopped_reason = None
    
    # Try to resume from checkpoint if requested
    if resume:
        checkpoint = checkpoint_mgr.load_checkpoint(job_id)
        if checkpoint:
            logger.info(f"Resuming job {job_id} from checkpoint")
            checkpoint_data = checkpoint["data"]
            
            # Extract state from checkpoint
            visited_pages = BoundedSet(max_size=max_pages * 2)
            for url in checkpoint_data.get("visited_pages", []):
                visited_pages.add(url)
                
            to_visit = deque(checkpoint_data.get("to_visit", []))
            
            seen_img_urls = BoundedSet(max_size=max_pages * 50)
            for url in checkpoint_data.get("seen_img_urls", []):
                seen_img_urls.add(url)
                
            seen_hashes = BoundedSet(max_size=max_pages * 50)
            for hash_val in checkpoint_data.get("seen_hashes", []):
                seen_hashes.add(hash_val)
                
            saved_count = checkpoint_data.get("saved_count", 0)
            skipped_count = checkpoint_data.get("skipped_count", 0)
            
            # Update UI if callback provided
            if ui_update_callback:
                ui_update_callback(
                    visited_pages=len(visited_pages),
                    saved_images=saved_count,
                    status=f"Resumed scraping from checkpoint ({len(visited_pages)} pages visited)"
                )
    
    # If not resuming or no checkpoint found, initialize new state
    if visited_pages is None:
        # Use BoundedSet for memory efficiency
        visited_pages = BoundedSet(max_size=max_pages * 2)  # Allow some buffer
        to_visit = deque([(start_url, 0)])
        seen_img_urls = BoundedSet(max_size=max_pages * 50)  # Assuming ~50 images per page max
        seen_hashes = BoundedSet(max_size=max_pages * 50)
    
    # Add a lock for thread-safe access to seen_hashes
    seen_hashes_lock = threading.Lock()

    saved_count = 0
    skipped_count = 0
    stopped_reason = None
    
    # Track consecutive non-comic images for better detection
    consecutive_non_comic = 0
    max_consecutive_non_comic = 5  # Stop after this many consecutive non-comic images
    
    # Compile the page pattern if provided
    compiled_page_pattern = None
    if page_pattern:
        import re
        compiled_page_pattern = re.compile(page_pattern)

    # Run garbage collection before starting
    run_garbage_collection()
    
    # Schedule periodic garbage collection
    def periodic_gc():
        run_garbage_collection()
        
    gc_timer = threading.Timer(60.0, periodic_gc)  # Run GC every minute
    gc_timer.daemon = True
    gc_timer.start()

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = set()

            while to_visit and len(visited_pages) < max_pages:
                # Check for cancellation
                if cancellation_token and cancellation_token.is_cancelled:
                    logger.info("Cancellation requested, stopping crawl")
                    stopped_reason = "Cancelled by user"
                    raise OperationCancelledError("Operation was cancelled by user")
                # Get the next URL to visit
                url, depth = to_visit.popleft()
                
                # Log the URL being processed
                logger.debug(f"Processing URL: {url} (depth {depth})")
                if url in visited_pages:
                    continue
                if not offsite and not same_origin(start_url, url):
                    continue

                # Check robots.txt
                allowed, crawl_delay = robots.allowed(url)
                if not allowed:
                    logger.info(f"[robots] Disallowed page: {url}")
                    continue
    
                # Use rate-limited request with adaptive delay and retry
                try:
                    resp = get_page_with_retry(session, url, rate_limiters)
                except NetworkError as e:
                    logger.error(f"[fetch] Error {url}: {e}")
                    continue

                # For comic sites, be more lenient with content type checking
                is_comic = img_scraper.is_comic_site(url)
                content_type = resp.headers.get("Content-Type", "")
                
                if not resp.ok:
                    continue
                    
                if "text/html" not in content_type and not is_comic:
                    continue

                visited_pages.add(url)
                
                # Update UI if callback provided
                if ui_update_callback:
                    ui_update_callback(
                        visited_pages=len(visited_pages),
                        saved_images=saved_count,
                        status=f"Scraping {url}..."
                    )
                
                links, img_urls, last_page_detected = img_scraper.extract_links_and_images(url, resp.text)
                
                # If we detected the last page indicator, stop crawling
                if last_page_detected:
                    logger.info(f"[stop] Detected 'last page' indicator on {url}")
                    stopped_reason = "Detected last page of comic"
                    to_visit.clear()  # Clear the queue to stop crawling

                if depth < max_depth:
                    for link in links:
                        if link not in visited_pages:
                            to_visit.append((link, depth + 1))

                for img_url in img_urls:
                    if img_url in seen_img_urls:
                        continue
                    
                    # Check for cancellation
                    if cancellation_token and cancellation_token.is_cancelled:
                        logger.info("Cancellation requested, stopping image processing")
                        raise OperationCancelledError("Operation was cancelled by user")
                    
                    # Check if this is a comic page image
                    is_comic_page = img_scraper.is_comic_page_image(img_url, compiled_page_pattern)
                    
                    # If we're in stop-at-non-comic mode and this isn't a comic page
                    if stop_at_non_comic:
                        if is_comic_page:
                            consecutive_non_comic = 0  # Reset counter when we find a comic page
                        else:
                            consecutive_non_comic += 1
                            logger.info(f"[info] Detected non-comic image: {img_url}")
                            
                            # If we've seen enough consecutive non-comic images, stop
                            if consecutive_non_comic >= max_consecutive_non_comic:
                                logger.info(f"[stop] Detected {consecutive_non_comic} consecutive non-comic images. Stopping.")
                                stopped_reason = "Detected end of comic pages"
                                to_visit.clear()  # Clear the queue to stop crawling
                                break
                    
                    # Use the is_comic_site function for consistent detection
                    if not img_scraper.is_comic_site(url) and not img_scraper.is_likely_image_url(img_url):
                        logger.info(f"[skip] Not likely an image URL: {img_url}")
                        continue
                        
                    seen_img_urls.add(img_url)

                    # Check robots.txt for image URL
                    allowed_img, _ = robots.allowed(img_url)
                    if not allowed_img:
                        logger.info(f"[robots] Disallowed image: {img_url}")
                        continue
                    
                    # Use adaptive rate limiting for image downloads
                    # This is more efficient than fixed delays
                    rate_limiter = rate_limiters.get_limiter(img_url)
                    rate_limiter.wait()
                    
                    # Save checkpoint periodically
                    if len(futures) % 10 == 0:  # Save after every 10 image submissions
                        save_checkpoint(
                            checkpoint_mgr, job_id, visited_pages, to_visit,
                            seen_img_urls, seen_hashes, saved_count, skipped_count,
                            start_url, out_dir, max_pages, max_depth, offsite
                        )
                    
                    # Submit download task to thread pool with optimized image URL
                    futures.add(pool.submit(
                        download_image_optimized,
                        session,
                        img_url,
                        out_dir,
                        seen_hashes_lock,
                        seen_hashes,
                        rate_limiters
                    ))

            if not to_visit and not stopped_reason:
                stopped_reason = "All pages crawled (no more URLs in queue)"
            elif len(visited_pages) >= max_pages and not stopped_reason:
                stopped_reason = f"Reached max pages limit ({max_pages})"

            # Process completed futures
            for fut in concurrent.futures.as_completed(futures):
                # Check for cancellation
                if cancellation_token and cancellation_token.is_cancelled:
                    logger.info("Cancellation requested, stopping result processing")
                    raise OperationCancelledError("Operation was cancelled by user")
                ok, msg = fut.result()
                if ok:
                    saved_count += 1
                    logger.info(f"[ok] {msg}")
                else:
                    skipped_count += 1
                    logger.info(f"[skip] {msg}")
                
                # Update UI if callback provided
                if ui_update_callback:
                    ui_update_callback(
                        visited_pages=len(visited_pages),
                        saved_images=saved_count
                    )

        logger.info(f"\nCrawl finished — {stopped_reason}")
        logger.info(f"Pages visited: {len(visited_pages)}")
        logger.info(f"Images saved: {saved_count}")
        logger.info(f"Images skipped: {skipped_count}")
        
        # Run final garbage collection
        run_garbage_collection()
        
        return {
            "visited_pages": len(visited_pages),
            "saved_images": saved_count,
            "skipped_images": skipped_count,
            "stopped_reason": stopped_reason
        }
    finally:
        # Cancel the GC timer
        gc_timer.cancel()


def download_image_optimized(session, url, out_dir, seen_hashes_lock, seen_hashes, rate_limiters, timeout=img_scraper.DEFAULT_TIMEOUT):
    """
    Optimized version of download_image with adaptive rate limiting and URL optimization.
    
    Args:
        session: The requests session to use
        url: The URL of the image to download
        out_dir: The output directory
        seen_hashes_lock: Lock for thread-safe access to seen_hashes
        seen_hashes: Set of seen image hashes
        rate_limiters: Domain rate limiters for adaptive rate limiting
        timeout: Request timeout in seconds
        
    Returns:
        tuple: (success, message)
    """
    # Optimize the image URL (e.g., use CDN sharding)
    optimized_url = optimize_image_url(url)
    
    try:
        # Get the rate limiter for this domain
        rate_limiter = rate_limiters.get_limiter(optimized_url)
        
        # Make the request with rate limiting
        try:
            r = session.get(optimized_url, stream=True, timeout=timeout)
            # Signal success to the rate limiter
            rate_limiter.success()
        except Exception as e:
            # Signal failure to the rate limiter
            rate_limiter.failure()
            return False, f"Error {optimized_url}: {e}"
            
        ct = r.headers.get("Content-Type", "").split(";")[0].lower()
        
        # More lenient content type validation - some servers misconfigure image types
        is_image = ct.startswith("image/")
        
        # If content type doesn't indicate an image but URL looks like an image, proceed anyway
        if not is_image and img_scraper.is_likely_image_url(optimized_url):
            logger.info(f"[info] Proceeding with {optimized_url} despite content type: {ct}")
            is_image = True
            
        if not is_image:
            return False, f"Skip {optimized_url} (not an image: {ct})"
            
        data = r.content if r.ok else b""
        if not r.ok or not data:
            return False, f"Skip {optimized_url} (status {r.status_code})"
            
        # Skip if file is too small to be a valid image (likely error page)
        if len(data) < 100:
            return False, f"Skip {optimized_url} (too small: {len(data)} bytes)"
            
        # Calculate hash for deduplication
        digest = sha256_bytes(data)
        
        # Use lock to safely check and update seen_hashes
        with seen_hashes_lock:
            if digest in seen_hashes:
                return False, f"Duplicate {optimized_url}"
            seen_hashes.add(digest)
            
        # Generate filename and save the image
        fname = safe_filename_from_url(optimized_url, content_type=ct)
        path = Path(out_dir) / fname
        i = 1
        while path.exists():
            stem, ext = os.path.splitext(fname)
            path = Path(out_dir) / f"{stem}_{i}{ext}"
            i += 1
            
        with open(path, "wb") as f:
            f.write(data)
            
        return True, f"Saved {path.name}"
    except Exception as e:
        return False, f"Error {optimized_url}: {e}"


def sha256_bytes(data):
    """Calculate SHA-256 hash of bytes."""
    h = hashlib.sha256()
    h.update(data)
    return h.hexdigest()


def safe_filename_from_url(url, content_type=None):
    """Generate a safe filename from a URL."""
    return img_scraper.safe_filename_from_url(url, content_type)


@retry_with_backoff(retries=5, backoff_factor=0.5, exceptions=(requests.RequestException,))
def get_page_with_retry(session, url, rate_limiters):
    """
    Get a page with retry and backoff.
    
    Args:
        session: The requests session to use
        url: The URL to get
        rate_limiters: The DomainRateLimiters instance to use
        
    Returns:
        requests.Response: The response
        
    Raises:
        NetworkError: If the request fails after all retries
    """
    try:
        return get_with_rate_limiting(session, url, rate_limiters)
    except requests.RequestException as e:
        # Convert to our custom exception type
        raise NetworkError(f"Failed to fetch {url}: {str(e)}")


def cleanup_non_comic_files(out_dir, move_to_subfolder=True, delete=False, page_pattern=None):
    """
    Clean up files that don't appear to be comic pages from the output directory.
    
    Args:
        out_dir: The output directory containing downloaded images
        move_to_subfolder: If True, move non-comic files to a 'non_comic_files' subfolder
                          If False and delete is False, only report non-comic files
        delete: If True, delete non-comic files instead of moving them
                If move_to_subfolder is True, this parameter is ignored
        page_pattern: Optional regex pattern to identify comic page images
        
    Returns:
        dict: Results of the cleanup operation with counts of files processed
    """
    import os
    import re
    import shutil
    from pathlib import Path
    
    # Compile the page pattern if provided
    compiled_page_pattern = None
    if page_pattern:
        compiled_page_pattern = re.compile(page_pattern)
    
    # Create non_comic_files directory if needed
    non_comic_dir = None
    if move_to_subfolder and not delete:
        non_comic_dir = os.path.join(out_dir, "non_comic_files")
        os.makedirs(non_comic_dir, exist_ok=True)
    
    # Initialize counters
    total_files = 0
    comic_files = 0
    non_comic_files = 0
    moved_files = 0
    deleted_files = 0
    
    # Get all files in the directory
    files = [f for f in os.listdir(out_dir) if os.path.isfile(os.path.join(out_dir, f))]
    total_files = len(files)
    
    # Process each file
    for filename in files:
        file_path = os.path.join(out_dir, filename)
        
        # Skip directories and the non_comic_files directory itself
        if os.path.isdir(file_path) or (non_comic_dir and file_path == non_comic_dir):
            continue
        
        # Check if this is a comic page image
        is_comic = False
        
        # Check file extension first
        ext = os.path.splitext(filename)[1].lower()
        if ext in img_scraper.VALID_IMG_EXTENSIONS:
            # Use the same logic as in img_scraper.is_comic_page_image
            if compiled_page_pattern and re.search(compiled_page_pattern, filename):
                is_comic = True
            elif re.search(r'(?:^|\W)(?:page[-_]?)?(\d+)(?:\.\w+)?$', filename):
                is_comic = True
            elif re.search(r'\d{4}[-_]\d{2}[-_]\d{2}', filename):
                is_comic = True
            # Check for sequential numbering (common in comics)
            elif re.match(r'^\d+\.\w+$', filename):
                is_comic = True
            # Check for common comic page naming patterns
            elif re.match(r'^p\d+\.\w+$', filename) or re.match(r'^page\d+\.\w+$', filename):
                is_comic = True
            # Check for non-comic patterns
            elif any(pattern in filename.lower() for pattern in [
                'thumb', 'icon', 'logo', 'banner', 'button', 'avatar',
                'loading', 'background', 'header', 'footer', 'nav',
                'small', 'tiny', 'menu', 'ui-', 'ui_', 'user', 'cover_'
            ]):
                is_comic = False
            else:
                # Default to treating it as a comic page if it's an image
                is_comic = True
        else:
            # Non-image files are not comic pages
            is_comic = False
        
        if is_comic:
            comic_files += 1
        else:
            non_comic_files += 1
            
            # Handle non-comic files
            if move_to_subfolder and non_comic_dir:
                # Move to non_comic_files directory
                try:
                    dest_path = os.path.join(non_comic_dir, filename)
                    # Handle filename conflicts
                    if os.path.exists(dest_path):
                        base, ext = os.path.splitext(filename)
                        i = 1
                        while os.path.exists(os.path.join(non_comic_dir, f"{base}_{i}{ext}")):
                            i += 1
                        dest_path = os.path.join(non_comic_dir, f"{base}_{i}{ext}")
                    
                    shutil.move(file_path, dest_path)
                    moved_files += 1
                    logger.info(f"Moved non-comic file: {filename} to {non_comic_dir}")
                except Exception as e:
                    logger.error(f"Error moving file {filename}: {e}")
            elif delete:
                # Delete the file
                try:
                    os.remove(file_path)
                    deleted_files += 1
                    logger.info(f"Deleted non-comic file: {filename}")
                except Exception as e:
                    logger.error(f"Error deleting file {filename}: {e}")
            else:
                # Just report
                logger.info(f"Identified non-comic file: {filename}")
    
    # Prepare results
    results = {
        "total_files": total_files,
        "comic_files": comic_files,
        "non_comic_files": non_comic_files,
        "moved_files": moved_files,
        "deleted_files": deleted_files
    }
    
    # Log summary
    logger.info(f"Cleanup complete: {comic_files} comic files, {non_comic_files} non-comic files")
    if moved_files > 0:
        logger.info(f"Moved {moved_files} files to {non_comic_dir}")
    if deleted_files > 0:
        logger.info(f"Deleted {deleted_files} files")
    
    return results


def save_checkpoint(checkpoint_mgr, job_id, visited_pages, to_visit, seen_img_urls,
                   seen_hashes, saved_count, skipped_count, start_url, out_dir,
                   max_pages, max_depth, offsite):
    """
    Save a checkpoint for resumable scraping.
    
    Args:
        checkpoint_mgr: The CheckpointManager instance
        job_id: The job ID
        visited_pages: Set of visited pages
        to_visit: Queue of pages to visit
        seen_img_urls: Set of seen image URLs
        seen_hashes: Set of seen image hashes
        saved_count: Number of saved images
        skipped_count: Number of skipped images
        start_url: Starting URL
        out_dir: Output directory
        max_pages: Maximum number of pages to visit
        max_depth: Maximum crawl depth
        offsite: Whether to allow leaving the start domain
    """
    # Create checkpoint data
    checkpoint_data = {
        "visited_pages": list(visited_pages),
        "to_visit": list(to_visit),
        "seen_img_urls": list(seen_img_urls),
        "seen_hashes": list(seen_hashes),
        "saved_count": saved_count,
        "skipped_count": skipped_count,
        "config": {
            "start_url": start_url,
            "out_dir": out_dir,
            "max_pages": max_pages,
            "max_depth": max_depth,
            "offsite": offsite
        }
    }
    
    # Save checkpoint
    checkpoint_mgr.save_checkpoint(job_id, checkpoint_data)
    logger.debug(f"Saved checkpoint for job {job_id}")