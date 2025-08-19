#!/usr/bin/env python3
"""
img_scraper.py — Crawl a site and download images politely.

Usage:
  python img_scraper.py https://example.com --out images --max-pages 100 --max-depth 2

Notes:
- Honors robots.txt per origin (scheme+host+port).
- Stays within the start domain by default (--offsite to allow leaving).
"""

import argparse
import concurrent.futures
import hashlib
import os
import re
import sys
import time
from collections import deque
from pathlib import Path
from urllib.parse import urljoin, urlparse, urldefrag

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from urllib import robotparser

USER_AGENT = "ImageScraper/1.0 (+https://example.org/bot) requests"
DEFAULT_TIMEOUT = 20
DEFAULT_DELAY = 0.5  # seconds between page fetches if robots has no crawl-delay
DEFAULT_IMG_DELAY = 0.2  # seconds between image downloads if robots has no crawl-delay

IMG_EXT_DEFAULT = ".bin"
IMG_CONTENT_TYPE_TO_EXT = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "image/bmp": ".bmp",
    "image/tiff": ".tiff",
    "image/svg+xml": ".svg",
    "image/avif": ".avif",
}

# Common image file extensions for URL validation
VALID_IMG_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".gif", ".webp",
    ".bmp", ".tiff", ".tif", ".svg", ".avif"
}

def is_likely_image_url(url):
    """Check if a URL is likely to point to an image based on extension or path patterns."""
    parsed = urlparse(url)
    path = parsed.path.lower()
    
    # Check file extension
    ext = os.path.splitext(path)[1].lower()
    if ext in VALID_IMG_EXTENSIONS:
        return True
    
    # Check for image-like paths even without extension
    if any(pattern in path.lower() for pattern in [
        "/image", "/img/", "pictures", "/comics/", "/strips/", "/cartoon",
        "/content/", "/uploads/", "/media/", "/assets/"
    ]):
        return True
        
    # Check for common CDN image patterns
    if any(pattern in url.lower() for pattern in [
        "cdn", "media", "uploads", "photos", "comics", "strips",
        "dilbert", "assets", "content", "images"
    ]):
        return True
        
    # Check for common image hosting domains
    if any(pattern in parsed.netloc.lower() for pattern in [
        "imgur", "cloudfront", "amazonaws", "wp.com", "media", "assets",
        "images", "static", "comics"
    ]):
        return True
        
    # Check for URLs with dimensions in them (common for comic sites)
    if re.search(r'\d+x\d+', url) or re.search(r'[_-]\d+[_-]\d+', url):
        return True
        
    return False

def build_session():
    s = requests.Session()
    s.headers.update({"User-Agent": USER_AGENT})
    retries = Retry(
        total=3,
        connect=3,
        read=3,
        backoff_factor=0.5,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET", "HEAD"],
        raise_on_status=False,
    )
    s.mount("http://", HTTPAdapter(max_retries=retries))
    s.mount("https://", HTTPAdapter(max_retries=retries))
    return s

class RobotsCache:
    """Cache robot.txt parsers per origin."""
    def __init__(self, session, user_agent):
        self.session = session
        self.user_agent = user_agent
        self.cache = {}

    def _origin(self, url):
        u = urlparse(url)
        host = u.hostname or ""
        port = f":{u.port}" if u.port else ""
        return f"{u.scheme}://{host}{port}"

    def allowed(self, url):
        origin = self._origin(url)
        rp = self.cache.get(origin)
        if rp is None:
            rp = robotparser.RobotFileParser()
            rp.set_url(urljoin(origin, "/robots.txt"))
            try:
                resp = self.session.get(rp.url, timeout=DEFAULT_TIMEOUT)
                if resp.status_code == 200 and resp.text:
                    rp.parse(resp.text.splitlines())
                else:
                    rp.parse(["User-agent: *", "Allow: /"])
            except requests.RequestException:
                rp.parse(["User-agent: *", "Allow: /"])
            self.cache[origin] = rp
        return rp.can_fetch(self.user_agent, url), rp.crawl_delay(self.user_agent)

def normalize_url(base, link):
    if not link:
        return None
    link = link.strip()
    try:
        resolved = urljoin(base, link)
        resolved, _ = urldefrag(resolved)
        return resolved
    except Exception:
        return None

def same_origin(a, b):
    pa, pb = urlparse(a), urlparse(b)
    return (pa.scheme, pa.hostname, pa.port) == (pb.scheme, pb.hostname, pb.port)

def extract_links_and_images(base_url, html):
    soup = BeautifulSoup(html, "html.parser")
    links = []
    
    # Check if this is likely a comic site
    is_comic = is_comic_site(base_url)
    
    # Check for "last page" indicators (especially for readcomicsonline.ru)
    last_page_detected = detect_last_page(base_url, soup)
    
    # Find all links
    for a in soup.find_all("a", href=True):
        href = a.get("href")
        u = normalize_url(base_url, href)
        if not u:
            continue
            
        # For comic sites, prioritize navigation links
        if is_comic:
            # Check if this is a navigation link (next, previous, random)
            link_text = a.get_text().lower()
            is_nav = any(nav in link_text for nav in ['next', 'previous', 'prev', 'random', 'latest', 'first', 'last', 'archive'])
            
            # Also check for navigation in the href itself
            href_lower = href.lower()
            is_nav_href = any(nav in href_lower for nav in ['next', 'prev', 'random', 'latest', 'first', 'last', 'archive'])
            
            # Check for date patterns in the URL (common in comic sites)
            has_date = re.search(r'\d{4}[-/]\d{1,2}[-/]\d{1,2}', href_lower) is not None
            
            # Add navigation links at the beginning for priority
            if is_nav or is_nav_href or has_date:
                links.insert(0, u)
            else:
                links.append(u)
        else:
            links.append(u)

    img_urls = set()

    # Standard image tags
    for img in soup.find_all("img"):
        src = normalize_url(base_url, img.get("src"))
        if src:
            img_urls.add(src)
        srcset = img.get("srcset")
        if srcset:
            best = pick_best_from_srcset(base_url, srcset)
            if best:
                img_urls.add(best)
                
        # Some sites use data-src or other attributes for lazy loading
        for attr in ['data-src', 'data-original', 'data-lazy-src', 'data-url']:
            if img.get(attr):
                data_src = normalize_url(base_url, img.get(attr))
                if data_src:
                    img_urls.add(data_src)

    # Source tags (often used in picture elements)
    for source in soup.find_all("source"):
        srcset = source.get("srcset")
        if srcset:
            best = pick_best_from_srcset(base_url, srcset)
            if best:
                img_urls.add(best)
        
        # Check for src attribute in source tags too
        src = source.get("src")
        if src:
            src_url = normalize_url(base_url, src)
            if src_url:
                img_urls.add(src_url)

    # Extract from inline styles
    for tag in soup.find_all(style=True):
        for url in extract_urls_from_style(tag["style"]):
            u = normalize_url(base_url, url)
            if u:
                img_urls.add(u)
                
    # Extract from style tags
    for style in soup.find_all('style'):
        if style.string:
            for url in extract_urls_from_style(style.string):
                u = normalize_url(base_url, url)
                if u:
                    img_urls.add(u)
    
    # Look for comic-specific patterns
    # Many comic sites use specific div structures or classes
    comic_containers = soup.find_all(['div', 'figure'], class_=lambda c: c and any(
        pattern in str(c).lower() for pattern in ['comic', 'strip', 'image-container', 'cartoon']
    ))
    
    for container in comic_containers:
        # Check all images inside these containers
        for img in container.find_all('img'):
            src = normalize_url(base_url, img.get('src'))
            if src:
                img_urls.add(src)
    
    # Check for background images in divs (common in some comic sites)
    for div in soup.find_all(['div', 'figure']):
        style = div.get('style', '')
        if style and 'background' in style and 'url(' in style:
            for url in extract_urls_from_style(style):
                u = normalize_url(base_url, url)
                if u:
                    img_urls.add(u)

    return links, list(img_urls), last_page_detected

def pick_best_from_srcset(base_url, srcset_value):
    candidates = []
    for part in srcset_value.split(","):
        part = part.strip()
        if not part:
            continue
        bits = part.split()
        url = normalize_url(base_url, bits[0])
        if not url:
            continue
        
        # Parse width descriptor (e.g., "100w") or density descriptor (e.g., "2x")
        width = 0
        density = 1.0
        
        if len(bits) > 1:
            descriptor = bits[1]
            if descriptor.endswith("w"):
                try:
                    width = int(descriptor[:-1])
                except ValueError:
                    width = 0
            elif descriptor.endswith("x"):
                try:
                    density = float(descriptor[:-1])
                except ValueError:
                    density = 1.0
        
        # Store both width and density for better sorting
        candidates.append((width, density, url))
    
    if not candidates:
        return None
    
    # Sort by width first (higher is better), then by density (higher is better)
    candidates.sort(key=lambda x: (x[0], x[1]))
    
    # Return the URL with highest width/density
    return candidates[-1][2]

URL_IN_CSS_RE = re.compile(r"url\((['\"]?)(.+?)\1\)")

def extract_urls_from_style(style_value):
    return [m.group(2) for m in URL_IN_CSS_RE.finditer(style_value)]

def safe_filename_from_url(url, content_type=None):
    parsed = urlparse(url)
    name = os.path.basename(parsed.path) or "image"
    ext = os.path.splitext(name)[1].lower()
    if not ext or len(ext) > 6:
        ext = IMG_CONTENT_TYPE_TO_EXT.get(content_type or "", IMG_EXT_DEFAULT)
    name = re.sub(r"[^A-Za-z0-9._-]", "_", os.path.splitext(name)[0]) + ext
    return name

def sha256_bytes(data: bytes) -> str:
    h = hashlib.sha256()
    h.update(data)
    return h.hexdigest()

def download_image(session, url, out_dir, seen_hashes_lock, seen_hashes, timeout=DEFAULT_TIMEOUT):
    try:
        r = session.get(url, stream=True, timeout=timeout)
        ct = r.headers.get("Content-Type", "").split(";")[0].lower()
        
        # More lenient content type validation - some servers misconfigure image types
        is_image = ct.startswith("image/")
        
        # If content type doesn't indicate an image but URL looks like an image, proceed anyway
        if not is_image and is_likely_image_url(url):
            print(f"[info] Proceeding with {url} despite content type: {ct}")
            is_image = True
            
        if not is_image:
            return False, f"Skip {url} (not an image: {ct})"
            
        data = r.content if r.ok else b""
        if not r.ok or not data:
            return False, f"Skip {url} (status {r.status_code})"
            
        # Skip if file is too small to be a valid image (likely error page)
        if len(data) < 100:
            return False, f"Skip {url} (too small: {len(data)} bytes)"
            
        digest = sha256_bytes(data)
        
        # Use lock to safely check and update seen_hashes
        with seen_hashes_lock:
            if digest in seen_hashes:
                return False, f"Duplicate {url}"
            seen_hashes.add(digest)
        fname = safe_filename_from_url(url, content_type=ct)
        path = Path(out_dir) / fname
        i = 1
        while path.exists():
            stem, ext = os.path.splitext(fname)
            path = Path(out_dir) / f"{stem}_{i}{ext}"
            i += 1
        with open(path, "wb") as f:
            f.write(data)
        return True, f"Saved {path.name}"
    except requests.RequestException as e:
        return False, f"Error {url}: {e}"

def crawl_and_download(start_url, out_dir, max_pages, max_depth, offsite, max_workers,
                      stop_at_non_comic=False, page_pattern=None):
    session = build_session()
    robots = RobotsCache(session, USER_AGENT)

    Path(out_dir).mkdir(parents=True, exist_ok=True)

    visited_pages = set()
    to_visit = deque([(start_url, 0)])
    seen_img_urls = set()
    seen_hashes = set()
    
    # Add a lock for thread-safe access to seen_hashes
    import threading
    seen_hashes_lock = threading.Lock()

    saved_count = 0
    skipped_count = 0
    stopped_reason = None
    
    # Track consecutive non-comic images for better detection
    consecutive_non_comic = 0
    max_consecutive_non_comic = 5  # Stop after this many consecutive non-comic images
    
    # Compile the page pattern if provided
    compiled_page_pattern = re.compile(page_pattern) if page_pattern else None

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = set()

        while to_visit and len(visited_pages) < max_pages:
            url, depth = to_visit.popleft()
            if url in visited_pages:
                continue
            if not offsite and not same_origin(start_url, url):
                continue

            allowed, crawl_delay = robots.allowed(url)
            delay = crawl_delay if crawl_delay is not None else DEFAULT_DELAY
            if not allowed:
                print(f"[robots] Disallowed page: {url}")
                continue

            try:
                time.sleep(delay)
                resp = session.get(url, timeout=DEFAULT_TIMEOUT)
            except requests.RequestException as e:
                print(f"[fetch] Error {url}: {e}")
                continue

            # For comic sites, be more lenient with content type checking
            is_comic = is_comic_site(url)
            content_type = resp.headers.get("Content-Type", "")
            
            if not resp.ok:
                continue
                
            if "text/html" not in content_type and not is_comic:
                continue

            visited_pages.add(url)
            links, img_urls, last_page_detected = extract_links_and_images(url, resp.text)
            
            # If we detected the last page indicator, stop crawling
            if last_page_detected:
                print(f"[stop] Detected 'last page' indicator on {url}")
                stopped_reason = "Detected last page of comic"
                to_visit.clear()  # Clear the queue to stop crawling

            if depth < max_depth:
                for link in links:
                    if link not in visited_pages:
                        to_visit.append((link, depth + 1))

            for img_url in img_urls:
                if img_url in seen_img_urls:
                    continue
                
                # Check if this is a comic page image
                is_comic_page = is_comic_page_image(img_url, compiled_page_pattern)
                
                # If we're in stop-at-non-comic mode and this isn't a comic page
                if stop_at_non_comic:
                    if is_comic_page:
                        consecutive_non_comic = 0  # Reset counter when we find a comic page
                    else:
                        consecutive_non_comic += 1
                        print(f"[info] Detected non-comic image: {img_url}")
                        
                        # If we've seen enough consecutive non-comic images, stop
                        if consecutive_non_comic >= max_consecutive_non_comic:
                            print(f"[stop] Detected {consecutive_non_comic} consecutive non-comic images. Stopping.")
                            stopped_reason = "Detected end of comic pages"
                            to_visit.clear()  # Clear the queue to stop crawling
                            break
                
                # Use the is_comic_site function for consistent detection
                if not is_comic_site(url) and not is_likely_image_url(img_url):
                    print(f"[skip] Not likely an image URL: {img_url}")
                    continue
                    
                seen_img_urls.add(img_url)

                allowed_img, img_delay = robots.allowed(img_url)
                if not allowed_img:
                    print(f"[robots] Disallowed image: {img_url}")
                    continue

                # Ensure we respect the delay from robots.txt or use DEFAULT_IMG_DELAY
                img_delay_time = img_delay if img_delay is not None else DEFAULT_IMG_DELAY
                if img_delay_time > 0:
                    time.sleep(img_delay_time)
                
                # Submit download task to thread pool
                futures.add(pool.submit(
                    download_image,
                    session,
                    img_url,
                    out_dir,
                    seen_hashes_lock,
                    seen_hashes
                ))

        if not to_visit and not stopped_reason:
            stopped_reason = "All pages crawled (no more URLs in queue)"
        elif len(visited_pages) >= max_pages and not stopped_reason:
            stopped_reason = f"Reached max pages limit ({max_pages})"

        for fut in concurrent.futures.as_completed(futures):
            ok, msg = fut.result()
            if ok:
                saved_count += 1
            else:
                skipped_count += 1
            print(("[ok] " if ok else "[skip] ") + msg)

    print(f"\nCrawl finished — {stopped_reason}")
    print(f"Pages visited: {len(visited_pages)}")
    print(f"Images saved: {saved_count}")
    print(f"Images skipped: {skipped_count}")

def is_comic_site(url):
    """Determine if a URL is likely a comic website."""
    url_lower = url.lower()
    comic_patterns = [
        'comic', 'dilbert', 'cartoon', 'strip', 'manga', 'webcomic'
    ]
    return any(pattern in url_lower for pattern in comic_patterns)

def is_comic_page_image(url, page_pattern=None):
    """
    Determine if an image URL is likely a comic page rather than a UI element or thumbnail.
    
    Args:
        url: The image URL to check
        page_pattern: Optional regex pattern to match comic page URLs
        
    Returns:
        bool: True if the URL is likely a comic page image
    """
    url_lower = url.lower()
    parsed = urlparse(url)
    path = parsed.path
    filename = os.path.basename(path)
    
    # If a specific pattern was provided, use it
    if page_pattern and re.search(page_pattern, url):
        return True
    
    # Check for sequential numbering patterns in filename
    # Common patterns: 01.jpg, page-01.jpg, 1.jpg, etc.
    if re.search(r'(?:^|\W)(?:page[-_]?)?(\d+)(?:\.\w+)?$', filename):
        return True
        
    # Check for date-based comic naming (common in newspaper comics)
    if re.search(r'\d{4}[-_]\d{2}[-_]\d{2}', filename):
        return True
        
    # Check for chapter/page pattern in URL path
    # Example: /comic/name/chapter/page
    path_parts = [p for p in path.split('/') if p]
    if len(path_parts) >= 3 and path_parts[-2].isdigit() and path_parts[-1].isdigit():
        return True
        
    # Check for common comic page indicators in URL
    comic_page_indicators = [
        '/page/', '/p/', '/comic/', '/strip/', '/issue/',
        'page=', 'pg=', 'p=', 'issue=', 'chapter='
    ]
    if any(indicator in url_lower for indicator in comic_page_indicators):
        return True
    
    # Exclude common non-comic image patterns
    non_comic_patterns = [
        'thumb', 'icon', 'logo', 'banner', 'button', 'avatar',
        'loading', 'background', 'header', 'footer', 'nav',
        'small', 'tiny', 'menu', 'ui-', 'ui_', 'user'
    ]
    if any(pattern in url_lower for pattern in non_comic_patterns):
        return False
        
    # Specifically filter out cover images on readcomicsonline.ru
    if "readcomicsonline.ru" in url_lower:
        # Filter out cover images (like cover_250x350_1.jpg)
        if "cover_" in filename.lower() or re.search(r'cover[_-]\d+x\d+', filename.lower()):
            print(f"[info] Skipping cover image: {url}")
            return False
        
    # If the image is large, it's more likely to be a comic page
    # We can't check dimensions here, but we can look for size indicators in the URL
    size_indicators = ['large', 'full', 'hd', 'high']
    if any(indicator in url_lower for indicator in size_indicators):
        return True
        
    # Default to true for other cases if it passed the non-comic patterns check
    return True

def detect_last_page(url, soup):
    """
    Detect if the current page contains indicators that it's the last page of a comic.
    Specifically designed for readcomicsonline.ru and similar sites.
    
    Args:
        url: The URL of the page
        soup: BeautifulSoup object of the page
        
    Returns:
        bool: True if last page indicators are detected
    """
    # Only check for readcomicsonline.ru and similar sites
    if "readcomicsonline.ru" not in url:
        return False
        
    # Check for hash fragment in URL which often indicates a specific page
    # Example: https://readcomicsonline.ru/comic/stranger-things-and-dungeons-dragons-the-rise-of-hellfire-2025/4/23#
    parsed_url = urlparse(url)
    if parsed_url.fragment and not parsed_url.fragment.isdigit():
        print(f"[info] Detected URL with empty hash fragment, likely last page: {url}")
        return True
        
    # Check for the end-of-comic popup that appears on the last page
    # This popup typically has specific text or class names
    
    # Check for popup messages
    popup_texts = [
        "You've reached the end",
        "You have reached the latest chapter",
        "This is the last page",
        "End of chapter",
        "There are no more pages",
        "There is no next page",
        "No next page",
        "End of comic",
        "End of issue",
        "Last page"
    ]
    
    # Look for these texts in the page
    page_text = soup.get_text().lower()
    for text in popup_texts:
        if text.lower() in page_text:
            return True
    
    # Check for specific popup elements by class or ID
    popup_selectors = [
        ".popup", "#popup", ".modal", "#modal",
        ".alert", "#alert", ".notification", "#notification",
        ".end-message", "#end-message", ".last-page", "#last-page",
        ".swal2-popup", ".swal2-modal", ".swal2-container",  # SweetAlert2 popups (common in modern sites)
        "#alertModal", ".alert-modal", ".message-box", "#message-box"
    ]
    
    for selector in popup_selectors:
        try:
            elements = soup.select(selector)
            if elements:
                for element in elements:
                    # Check if the element contains end-of-comic text
                    element_text = element.get_text().lower()
                    if any(text.lower() in element_text for text in popup_texts):
                        return True
                    
                    # Check for specific class names that might indicate end of comic
                    if element.has_attr('class'):
                        classes = ' '.join(element['class']).lower()
                        if any(term in classes for term in ['end', 'last', 'final', 'complete']):
                            return True
        except:
            pass
    
    # Check for disabled "next" buttons or links
    next_buttons = soup.find_all(['a', 'button'], string=lambda s: s and 'next' in s.lower())
    for button in next_buttons:
        if button.has_attr('disabled') or button.has_attr('class') and 'disabled' in ' '.join(button['class']).lower():
            return True
            
    # Check if there's no "next" link but there is a "previous" link
    # This often indicates you're on the last page
    next_links = soup.find_all('a', href=True, string=lambda s: s and 'next' in s.lower())
    prev_links = soup.find_all('a', href=True, string=lambda s: s and ('prev' in s.lower() or 'previous' in s.lower()))
    
    if not next_links and prev_links:
        return True
        
    # Check for URL patterns that indicate last page
    if re.search(r'[/=](final|last|end)([^a-z]|$)', url.lower()):
        return True
        
    return False

def main():
    ap = argparse.ArgumentParser(description="Polite image scraper")
    ap.add_argument("start_url", help="Starting page URL (e.g., https://example.com)")
    ap.add_argument("--out", dest="out_dir", default="images", help="Output folder")
    ap.add_argument("--max-pages", type=int, default=100, help="Max HTML pages to fetch")
    ap.add_argument("--max-depth", type=int, default=2, help="Max crawl depth")
    ap.add_argument("--offsite", action="store_true", help="Allow leaving the start domain")
    ap.add_argument("--workers", type=int, default=8, help="Concurrent image downloads")
    ap.add_argument("--comic-mode", action="store_true", help="Optimize for comic websites")
    ap.add_argument("--stop-at-non-comic", action="store_true",
                   help="Stop when non-comic images are detected (prevents downloading thumbnails)")
    ap.add_argument("--page-pattern", type=str, default=None,
                   help="Custom regex pattern to identify comic page images")
    ap.add_argument("--include-covers", action="store_true",
                   help="Include cover images in the download (excluded by default for comic sites)")
    args = ap.parse_args()

    try:
        # Auto-detect comic sites and adjust parameters
        if args.comic_mode or is_comic_site(args.start_url):
            print("[info] Comic site detected or comic mode enabled. Optimizing parameters.")
            # For comic sites, we want to crawl more pages but with less depth
            # since comics are usually in a flat structure
            max_pages = max(args.max_pages, 500)  # Increase page limit for comics
            max_depth = max(args.max_depth, 5)    # Ensure sufficient depth for comic archives
            
            # Enable stop-at-non-comic by default for comic sites unless explicitly disabled
            if not args.stop_at_non_comic:
                args.stop_at_non_comic = True
                print("[info] Enabled automatic stopping at non-comic images")
        else:
            max_pages = args.max_pages
            max_depth = args.max_depth
            
        # Site-specific optimizations
        if "readcomicsonline.ru" in args.start_url:
            print("[info] Detected readcomicsonline.ru - applying site-specific optimizations")
            
            # If no custom pattern was provided, use a site-specific one
            if not args.page_pattern:
                # This pattern matches the typical comic page URL format for this site
                # Example: https://readcomicsonline.ru/uploads/manga/captain-planet-2025/chapters/1/01.jpg
                # Exclude cover images unless --include-covers is specified
                if args.include_covers:
                    args.page_pattern = r'/uploads/manga/[^/]+/chapters/\d+/\d+\.(jpg|jpeg|png|webp)'
                    print("[info] Including cover images in download")
                else:
                    args.page_pattern = r'/uploads/manga/[^/]+/chapters/\d+/(?!cover_)\d+\.(jpg|jpeg|png|webp)'
                    print("[info] Excluding cover images from download")
                print(f"[info] Using site-specific page pattern: {args.page_pattern}")
                
            # Enable stop-at-non-comic for this site by default
            if not args.stop_at_non_comic:
                args.stop_at_non_comic = True
                print("[info] Enabled automatic stopping at non-comic images for this site")
                
            # Adjust max_depth to ensure we can navigate through chapter pages
            max_depth = max(max_depth, 10)
            print(f"[info] Adjusted max depth to {max_depth} for better chapter navigation")
            
            # For readcomicsonline.ru, we need to ensure we visit pages in the right order
            # The site uses a specific URL format for comic pages
            if "#" in args.start_url:
                # If the URL contains a hash (like page number), make sure we start from page 1
                base_url = args.start_url.split("#")[0]
                if not base_url.endswith("/1"):
                    # Ensure we start from page 1 of the chapter
                    if base_url.endswith("/"):
                        args.start_url = base_url + "1"
                    else:
                        args.start_url = base_url + "/1"
                    print(f"[info] Adjusted start URL to begin from page 1: {args.start_url}")
            
        crawl_and_download(
            start_url=args.start_url,
            out_dir=args.out_dir,
            max_pages=max_pages,
            max_depth=max_depth,
            offsite=args.offsite,
            max_workers=args.workers,
            stop_at_non_comic=args.stop_at_non_comic,
            page_pattern=args.page_pattern
        )
    except KeyboardInterrupt:
        print("\nInterrupted by user.", file=sys.stderr)

if __name__ == "__main__":
    main()
