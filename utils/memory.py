"""
Memory optimization utilities for the webcomic scraper application.
"""

from collections import OrderedDict
import gc
import weakref
import logging

logger = logging.getLogger(__name__)

class BoundedSet:
    """
    A set-like container with a maximum size limit.
    When the size limit is reached, the oldest items are removed.
    """
    def __init__(self, max_size=10000):
        """
        Initialize a bounded set.
        
        Args:
            max_size: Maximum number of items to store
        """
        self.max_size = max_size
        self.data = OrderedDict()
        
    def add(self, item):
        """
        Add an item to the set.
        If the set is full, the oldest item is removed.
        
        Args:
            item: The item to add
        """
        self.data[item] = None
        if len(self.data) > self.max_size:
            self.data.popitem(last=False)  # Remove oldest item
            
    def __contains__(self, item):
        """
        Check if an item is in the set.
        
        Args:
            item: The item to check
            
        Returns:
            bool: True if the item is in the set, False otherwise
        """
        return item in self.data
        
    def __len__(self):
        """
        Get the number of items in the set.
        
        Returns:
            int: The number of items in the set
        """
        return len(self.data)
        
    def clear(self):
        """Clear all items from the set."""
        self.data.clear()
        
    def __iter__(self):
        """
        Make the BoundedSet iterable.
        
        Returns:
            iterator: An iterator over the items in the set
        """
        return iter(self.data.keys())
        
    def keys(self):
        """
        Get the keys in the set.
        
        Returns:
            list: The keys in the set
        """
        return list(self.data.keys())


class WeakCache:
    """
    A cache that uses weak references to allow garbage collection of values.
    """
    def __init__(self):
        """Initialize a weak cache."""
        self.data = weakref.WeakValueDictionary()
        
    def get(self, key):
        """
        Get a value from the cache.
        
        Args:
            key: The key to look up
            
        Returns:
            The value associated with the key, or None if not found
        """
        return self.data.get(key)
        
    def set(self, key, value):
        """
        Set a value in the cache.
        
        Args:
            key: The key to store
            value: The value to store
        """
        self.data[key] = value
        
    def __contains__(self, key):
        """
        Check if a key is in the cache.
        
        Args:
            key: The key to check
            
        Returns:
            bool: True if the key is in the cache, False otherwise
        """
        return key in self.data
        
    def __len__(self):
        """
        Get the number of items in the cache.
        
        Returns:
            int: The number of items in the cache
        """
        return len(self.data)


def run_garbage_collection():
    """
    Run a full garbage collection cycle.
    This can be called during idle periods to free memory.
    
    Returns:
        int: The number of objects collected
    """
    logger.debug("Running garbage collection")
    collected = gc.collect()
    logger.debug(f"Garbage collection freed {collected} objects")
    return collected


def get_memory_usage():
    """
    Get the current memory usage of the process.
    
    Returns:
        dict: Memory usage information
    """
    try:
        import psutil
        import os
        
        process = psutil.Process(os.getpid())
        memory_info = process.memory_info()
        
        return {
            "rss": memory_info.rss,  # Resident Set Size
            "vms": memory_info.vms,  # Virtual Memory Size
            "percent": process.memory_percent(),
            "gc_objects": len(gc.get_objects())
        }
    except ImportError:
        logger.warning("psutil not installed, memory usage information not available")
        return {
            "gc_objects": len(gc.get_objects())
        }