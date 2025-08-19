"""
HTTP response caching for the webcomic scraper application.
"""

import os
import pickle
import time
import hashlib
from pathlib import Path
import logging

logger = logging.getLogger(__name__)

class HTTPCache:
    """
    Cache HTTP responses to avoid redundant requests.
    """
    def __init__(self, cache_dir=".cache/http", max_age=3600):
        """
        Initialize an HTTP cache.
        
        Args:
            cache_dir: Directory to store cached responses
            max_age: Maximum age of cached responses in seconds
        """
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.max_age = max_age
        
    def _get_cache_key(self, url):
        """
        Generate a cache key from a URL.
        
        Args:
            url: The URL to generate a key for
            
        Returns:
            str: The cache key
        """
        return hashlib.md5(url.encode()).hexdigest()
        
    def _get_cache_path(self, key):
        """
        Get the file path for a cache key.
        
        Args:
            key: The cache key
            
        Returns:
            Path: The file path
        """
        return self.cache_dir / key
        
    def get(self, url):
        """
        Get a cached response for a URL if it exists and is fresh.
        
        Args:
            url: The URL to get a cached response for
            
        Returns:
            object: The cached response, or None if not found or expired
        """
        key = self._get_cache_key(url)
        path = self._get_cache_path(key)
        
        if not path.exists():
            return None
            
        try:
            with open(path, "rb") as f:
                cached = pickle.load(f)
                
            # Check if cache is still fresh
            if time.time() - cached["timestamp"] > self.max_age:
                logger.debug(f"Cache expired for {url}")
                return None
                
            logger.debug(f"Cache hit for {url}")
            return cached["response"]
        except Exception as e:
            logger.error(f"Error reading cache for {url}: {e}")
            # If any error occurs, return None to fetch fresh data
            return None
            
    def set(self, url, response):
        """
        Cache a response for a URL.
        
        Args:
            url: The URL to cache a response for
            response: The response to cache
        """
        key = self._get_cache_key(url)
        path = self._get_cache_path(key)
        
        # Only cache successful responses
        if hasattr(response, 'status_code') and response.status_code != 200:
            return
            
        # Store response data and timestamp
        cached = {
            "timestamp": time.time(),
            "response": response
        }
        
        try:
            with open(path, "wb") as f:
                pickle.dump(cached, f)
            logger.debug(f"Cached response for {url}")
        except Exception as e:
            logger.error(f"Error caching response for {url}: {e}")
            
    def clear(self):
        """Clear all cached responses."""
        for path in self.cache_dir.glob("*"):
            try:
                path.unlink()
            except Exception as e:
                logger.error(f"Error deleting cache file {path}: {e}")
                
    def clear_expired(self):
        """Clear expired cached responses."""
        now = time.time()
        for path in self.cache_dir.glob("*"):
            try:
                with open(path, "rb") as f:
                    cached = pickle.load(f)
                    
                if now - cached["timestamp"] > self.max_age:
                    path.unlink()
            except Exception as e:
                logger.error(f"Error checking cache file {path}: {e}")
                # Delete the file if we can't read it
                try:
                    path.unlink()
                except:
                    pass