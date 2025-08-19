"""
Network efficiency utilities for the webcomic scraper application.
"""

import time
import random
import logging
import threading
from urllib.parse import urlparse, urljoin, urldefrag
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logger = logging.getLogger(__name__)

# Default constants
DEFAULT_TIMEOUT = 20
DEFAULT_DELAY = 0.5  # seconds between page fetches if robots has no crawl-delay
DEFAULT_IMG_DELAY = 0.2  # seconds between image downloads if robots has no crawl-delay
USER_AGENT = "ImageScraper/1.0 (+https://example.org/bot) requests"


class AdaptiveRateLimiter:
    """
    Adaptive rate limiter that adjusts delay based on server response.
    """
    def __init__(self, initial_delay=0.5, min_delay=0.1, max_delay=5.0, 
                 backoff_factor=1.5, success_factor=0.9):
        """
        Initialize an adaptive rate limiter.
        
        Args:
            initial_delay: Initial delay between requests (seconds)
            min_delay: Minimum delay between requests (seconds)
            max_delay: Maximum delay between requests (seconds)
            backoff_factor: Factor to increase delay by on failure
            success_factor: Factor to decrease delay by on success
        """
        self.current_delay = initial_delay
        self.min_delay = min_delay
        self.max_delay = max_delay
        self.backoff_factor = backoff_factor
        self.success_factor = success_factor
        self.last_request_time = 0
        self.lock = threading.Lock()
        
    def wait(self):
        """
        Wait the appropriate amount of time before the next request.
        """
        with self.lock:
            now = time.time()
            elapsed = now - self.last_request_time
            
            if elapsed < self.current_delay:
                time.sleep(self.current_delay - elapsed)
                
            self.last_request_time = time.time()
            
    def success(self):
        """
        Call this when a request succeeds to potentially reduce delay.
        """
        with self.lock:
            self.current_delay = max(self.min_delay, self.current_delay * self.success_factor)
            
    def failure(self):
        """
        Call this when a request fails to increase delay.
        """
        with self.lock:
            self.current_delay = min(self.max_delay, self.current_delay * self.backoff_factor)


class DomainRateLimiters:
    """
    Manage rate limiters for multiple domains.
    """
    def __init__(self):
        """Initialize domain rate limiters."""
        self.limiters = {}
        self.lock = threading.Lock()
        
    def get_limiter(self, url):
        """
        Get a rate limiter for a domain.
        
        Args:
            url: The URL to get a rate limiter for
            
        Returns:
            AdaptiveRateLimiter: A rate limiter for the domain
        """
        domain = urlparse(url).netloc
        
        with self.lock:
            if domain not in self.limiters:
                self.limiters[domain] = AdaptiveRateLimiter()
                
            return self.limiters[domain]


def build_optimized_session():
    """
    Build an optimized requests session with connection pooling and retries.
    
    Returns:
        requests.Session: An optimized session
    """
    session = requests.Session()
    
    # Set user agent
    session.headers.update({"User-Agent": USER_AGENT})
    
    # Configure connection pooling and retries
    adapter = HTTPAdapter(
        pool_connections=20,  # Number of connection pools
        pool_maxsize=50,      # Connections per pool
        max_retries=Retry(
            total=3,
            connect=3,
            read=3,
            backoff_factor=0.5,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["GET", "HEAD"]
        )
    )
    
    # Mount the adapter for both HTTP and HTTPS
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    
    # Set default timeout
    original_request = session.request
    session.request = lambda method, url, **kwargs: original_request(
        method=method, url=url, timeout=DEFAULT_TIMEOUT if 'timeout' not in kwargs else kwargs.pop('timeout'), **kwargs
    )
    
    return session


def normalize_url(base, link):
    """
    Normalize a URL by resolving it against a base URL and removing fragments.
    
    Args:
        base: The base URL
        link: The link to normalize
        
    Returns:
        str: The normalized URL, or None if invalid
    """
    if not link:
        return None
        
    link = link.strip()
    
    try:
        resolved = urljoin(base, link)
        resolved, _ = urldefrag(resolved)
        return resolved
    except Exception as e:
        logger.error(f"Error normalizing URL {link}: {e}")
        return None


def same_origin(a, b):
    """
    Check if two URLs have the same origin (scheme, hostname, port).
    
    Args:
        a: First URL
        b: Second URL
        
    Returns:
        bool: True if the URLs have the same origin, False otherwise
    """
    try:
        pa, pb = urlparse(a), urlparse(b)
        return (pa.scheme, pa.hostname, pa.port) == (pb.scheme, pb.hostname, pb.port)
    except Exception as e:
        logger.error(f"Error comparing URL origins: {e}")
        return False


def optimize_image_url(url):
    """
    Optimize an image URL by using CDN subdomains if available.
    Many sites use numbered subdomains for parallel downloads.
    
    Args:
        url: The URL to optimize
        
    Returns:
        str: The optimized URL
    """
    try:
        parsed = urlparse(url)
        
        # Check for common CDN patterns
        if parsed.netloc.startswith(('cdn.', 'img.', 'images.')):
            # Try to use a random shard
            domain_parts = parsed.netloc.split('.')
            if len(domain_parts) >= 3:
                # Use a random number between 1-4 for the shard
                shard = random.randint(1, 4)
                domain_parts[0] = f"{domain_parts[0]}{shard}"
                new_netloc = '.'.join(domain_parts)
                
                # Reconstruct the URL with the new netloc
                from urllib.parse import urlunparse
                return urlunparse((
                    parsed.scheme,
                    new_netloc,
                    parsed.path,
                    parsed.params,
                    parsed.query,
                    parsed.fragment
                ))
        
        return url
    except Exception as e:
        logger.error(f"Error optimizing image URL {url}: {e}")
        return url


def get_with_rate_limiting(session, url, rate_limiters, timeout=DEFAULT_TIMEOUT):
    """
    Get a URL with rate limiting.
    
    Args:
        session: The requests session to use
        url: The URL to get
        rate_limiters: The DomainRateLimiters instance to use
        timeout: Request timeout in seconds
        
    Returns:
        requests.Response: The response
        
    Raises:
        requests.RequestException: If the request fails
    """
    limiter = rate_limiters.get_limiter(url)
    limiter.wait()
    
    try:
        response = session.get(url, timeout=timeout)
        limiter.success()
        return response
    except requests.RequestException as e:
        limiter.failure()
        raise