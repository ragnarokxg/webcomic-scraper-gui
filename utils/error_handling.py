"""
Error handling utilities for the webcomic scraper application.
"""

import logging
import traceback
import sys
import time
import functools
import threading
import random
from datetime import datetime

logger = logging.getLogger(__name__)

# Custom exception hierarchy
class ScraperError(Exception):
    """Base class for all scraper exceptions."""
    pass
    
class NetworkError(ScraperError):
    """Raised when a network operation fails."""
    pass
    
class ParsingError(ScraperError):
    """Raised when HTML parsing fails."""
    pass
    
class ImageDownloadError(ScraperError):
    """Raised when an image download fails."""
    def __init__(self, url, reason, *args, **kwargs):
        self.url = url
        self.reason = reason
        super().__init__(f"Failed to download image from {url}: {reason}", *args, **kwargs)
        
class RobotsError(ScraperError):
    """Raised when there's an issue with robots.txt."""
    pass


def retry_with_backoff(retries=3, backoff_factor=0.3, jitter=True, 
                      exceptions=(Exception,), on_retry=None):
    """
    Retry decorator with exponential backoff.
    
    Args:
        retries: Number of times to retry
        backoff_factor: Backoff multiplier
        jitter: Whether to add random jitter to delay
        exceptions: Tuple of exceptions to catch
        on_retry: Callback function to execute on retry
        
    Returns:
        decorator: A decorator function
    """
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            retry_count = 0
            while True:
                try:
                    return func(*args, **kwargs)
                except exceptions as e:
                    retry_count += 1
                    if retry_count > retries:
                        logger.error(f"Failed after {retries} retries: {e}")
                        raise
                        
                    # Calculate delay with exponential backoff
                    delay = backoff_factor * (2 ** (retry_count - 1))
                    
                    # Add jitter if enabled
                    if jitter:
                        delay = delay * (0.5 + random.random())
                        
                    logger.warning(f"Retry {retry_count}/{retries} after {delay:.2f}s: {e}")
                    
                    # Execute callback if provided
                    if on_retry:
                        on_retry(retry_count, delay, e)
                        
                    time.sleep(delay)
        return wrapper
    return decorator


class ErrorReporter:
    """
    Report and log errors with detailed information.
    """
    def __init__(self, app_name, log_dir="logs"):
        """
        Initialize an error reporter.
        
        Args:
            app_name: The name of the application
            log_dir: The directory to store error logs
        """
        self.app_name = app_name
        self.log_dir = log_dir
        
        # Ensure log directory exists
        import os
        os.makedirs(log_dir, exist_ok=True)
        
        # Set up error log
        self.error_logger = logging.getLogger(f"{app_name}.error")
        self.error_logger.setLevel(logging.ERROR)
        
        # Create error log file handler
        import os.path
        error_log_path = os.path.join(log_dir, f"{app_name}_errors.log")
        handler = logging.FileHandler(error_log_path)
        formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
        handler.setFormatter(formatter)
        self.error_logger.addHandler(handler)
        
    def report_error(self, exception, context=None):
        """
        Report an error with detailed information.
        
        Args:
            exception: The exception that occurred
            context: Additional context information (dict)
            
        Returns:
            dict: Error information
        """
        # Get exception details
        exc_type, exc_value, exc_traceback = sys.exc_info()
        tb_str = ''.join(traceback.format_tb(exc_traceback))
        
        # Get system information
        import platform
        system_info = {
            "platform": platform.platform(),
            "python_version": platform.python_version(),
            "time": datetime.now().isoformat()
        }
        
        # Combine all information
        error_info = {
            "exception_type": exc_type.__name__,
            "exception_message": str(exc_value),
            "traceback": tb_str,
            "system_info": system_info,
            "context": context or {}
        }
        
        # Log the error
        self.error_logger.error(f"Error: {error_info['exception_type']}: {error_info['exception_message']}")
        self.error_logger.error(f"Traceback: {error_info['traceback']}")
        self.error_logger.error(f"Context: {error_info['context']}")
        
        return error_info
        
    def get_error_report(self, error_info):
        """
        Generate a user-friendly error report.
        
        Args:
            error_info: Error information from report_error
            
        Returns:
            str: User-friendly error report
        """
        report = [
            f"Error Report - {self.app_name}",
            f"Time: {error_info['system_info']['time']}",
            f"Error: {error_info['exception_type']}: {error_info['exception_message']}",
            "",
            "Technical Details:",
            error_info['traceback'],
            "",
            "System Information:",
            f"Platform: {error_info['system_info']['platform']}",
            f"Python Version: {error_info['system_info']['python_version']}"
        ]
        
        return "\n".join(report)


def safe_execute(func, default_return=None, log_error=True):
    """
    Execute a function safely, catching any exceptions.
    
    Args:
        func: The function to execute
        default_return: The value to return if an exception occurs
        log_error: Whether to log the error
        
    Returns:
        The return value of the function, or default_return if an exception occurs
    """
    try:
        return func()
    except Exception as e:
        if log_error:
            logger.error(f"Error in safe_execute: {e}")
            logger.debug(traceback.format_exc())
        return default_return


class ErrorHandler:
    """
    Handle errors in a consistent way.
    """
    def __init__(self, error_reporter=None):
        """
        Initialize an error handler.
        
        Args:
            error_reporter: An ErrorReporter instance, or None to create a new one
        """
        self.error_reporter = error_reporter or ErrorReporter("webcomic-scraper")
        
    def handle_error(self, exception, context=None, show_message=True, 
                    retry_func=None, retry_args=None, retry_kwargs=None):
        """
        Handle an error.
        
        Args:
            exception: The exception that occurred
            context: Additional context information (dict)
            show_message: Whether to show a message to the user
            retry_func: A function to retry
            retry_args: Arguments for the retry function
            retry_kwargs: Keyword arguments for the retry function
            
        Returns:
            bool: True if the error was handled, False otherwise
        """
        # Report the error
        error_info = self.error_reporter.report_error(exception, context)
        
        # Show a message to the user if requested
        if show_message:
            import tkinter.messagebox as messagebox
            messagebox.showerror(
                "Error",
                f"An error occurred: {error_info['exception_message']}\n\n"
                f"See the log for details."
            )
            
        # Retry if requested
        if retry_func is not None:
            retry_args = retry_args or ()
            retry_kwargs = retry_kwargs or {}
            
            try:
                retry_func(*retry_args, **retry_kwargs)
                return True
            except Exception as e:
                logger.error(f"Retry failed: {e}")
                return False
                
        return True