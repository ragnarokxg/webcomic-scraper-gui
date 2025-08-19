"""
Enhanced progress tracking for the webcomic scraper application.
"""

import time
import threading
import tkinter as tk
import logging
from queue import Queue, Empty

from utils.ui import ThrottledUpdater

logger = logging.getLogger(__name__)

class EnhancedProgressTracker:
    """
    Enhanced progress tracking with batched updates and throttling.
    """
    def __init__(self, ui_queue, progress_var, status_var,
                pages_var, images_var, max_pages, update_interval=0.2, progress_bar=None):
        """
        Initialize an enhanced progress tracker.
        
        Args:
            ui_queue: The UI update queue
            progress_var: The progress bar variable
            status_var: The status text variable
            pages_var: The pages visited counter variable
            images_var: The images downloaded counter variable
            max_pages: The maximum number of pages to visit
            update_interval: Minimum interval between UI updates (seconds)
            progress_bar: The progress bar widget (optional)
        """
        self.ui_queue = ui_queue
        self.progress_var = progress_var
        self.status_var = status_var
        self.pages_var = pages_var
        self.images_var = images_var
        self.max_pages = max_pages
        self.progress_bar = progress_bar
        
        # Create update queue for batching updates
        self.update_queue = Queue()
        
        # Create throttled updater for UI updates
        self.throttled_updater = ThrottledUpdater(self._process_updates, update_interval)
        
        # Initialize state
        self.visited_pages = 0
        self.saved_images = 0
        self.current_status = "Ready"
        self.progress_mode = "determinate"
        
        # Start update processing thread
        self.stop_event = threading.Event()
        self.update_thread = threading.Thread(target=self._update_thread_func, daemon=True)
        self.update_thread.start()
    
    def _update_thread_func(self):
        """Background thread for processing updates."""
        while not self.stop_event.is_set():
            try:
                # Wait for updates with a timeout to allow checking stop_event
                updates = []
                try:
                    # Get at least one update
                    updates.append(self.update_queue.get(timeout=0.5))
                    
                    # Get any additional pending updates (batch processing)
                    while not self.update_queue.empty():
                        updates.append(self.update_queue.get_nowait())
                except Empty:
                    # No updates available, continue waiting
                    continue
                
                # Process the batch of updates
                self._apply_updates(updates)
                
                # Trigger the throttled updater
                self.throttled_updater.update(True)
                
                # Mark all updates as done
                for _ in updates:
                    self.update_queue.task_done()
                    
            except Exception as e:
                logger.error(f"Error in progress update thread: {e}")
    
    def _apply_updates(self, updates):
        """Apply a batch of updates to the internal state."""
        status_updated = False
        pages_updated = False
        images_updated = False
        progress_mode_updated = False
        
        for update in updates:
            update_type = update.get("type")
            
            if update_type == "status":
                self.current_status = update.get("value")
                status_updated = True
            elif update_type == "pages":
                self.visited_pages = update.get("value")
                pages_updated = True
            elif update_type == "images":
                self.saved_images = update.get("value")
                images_updated = True
            elif update_type == "progress_mode":
                self.progress_mode = update.get("value")
                progress_mode_updated = True
    
    def _process_updates(self, _):
        """Process all pending updates and update the UI."""
        # Calculate progress percentage
        if self.max_pages > 0:
            progress = min(100, (self.visited_pages / self.max_pages) * 100)
        else:
            progress = 0
            
        # Update UI elements
        def _update():
            self.progress_var.set(progress)
            self.pages_var.set(str(self.visited_pages))
            self.images_var.set(str(self.saved_images))
            self.status_var.set(self.current_status)
            
            # Update progress bar mode if needed
            if self.progress_bar:
                # Save the current length before changing mode
                current_length = self.progress_bar.cget("length")
                self.progress_bar.config(mode=self.progress_mode)
                # Ensure the length is maintained
                self.progress_bar.config(length=current_length)
                if self.progress_mode == "indeterminate":
                    self.progress_bar.start(10)  # Animation speed
                else:
                    self.progress_bar.stop()
                
        self.ui_queue.queue_update(_update)
    
    def update_progress(self, visited_pages=None, saved_images=None, status=None):
        """
        Update the progress tracking UI elements.
        
        Args:
            visited_pages: Number of pages visited (or None to keep current)
            saved_images: Number of images saved (or None to keep current)
            status: Status message (or None to keep current)
        """
        if visited_pages is not None:
            self.update_queue.put({
                "type": "pages",
                "value": visited_pages
            })
            
        if saved_images is not None:
            self.update_queue.put({
                "type": "images",
                "value": saved_images
            })
            
        if status is not None:
            self.update_queue.put({
                "type": "status",
                "value": status
            })
    
    def start_indeterminate_progress(self, message):
        """
        Switch to indeterminate progress mode for operations with unknown duration.
        
        Args:
            message: Status message to display
        """
        self.update_queue.put({
            "type": "progress_mode",
            "value": "indeterminate"
        })
        
        if message:
            self.update_queue.put({
                "type": "status",
                "value": message
            })
    
    def stop_indeterminate_progress(self):
        """Return to determinate progress mode."""
        self.update_queue.put({
            "type": "progress_mode",
            "value": "determinate"
        })
    
    def shutdown(self):
        """Shut down the progress tracker."""
        self.stop_event.set()
        if self.update_thread.is_alive():
            self.update_thread.join(timeout=1.0)


class CancellationToken:
    """
    Token for cancelling long-running operations.
    """
    def __init__(self):
        """Initialize a cancellation token."""
        self.is_cancelled = False
        self.callbacks = []
        self.lock = threading.Lock()
    
    def cancel(self):
        """Cancel the operation."""
        with self.lock:
            self.is_cancelled = True
            # Execute callbacks
            for callback in self.callbacks:
                try:
                    callback()
                except Exception as e:
                    logger.error(f"Error in cancellation callback: {e}")
    
    def add_callback(self, callback):
        """
        Add a callback to be executed when cancelled.
        
        Args:
            callback: Function to call when cancelled
        """
        with self.lock:
            self.callbacks.append(callback)
            # If already cancelled, execute immediately
            if self.is_cancelled:
                try:
                    callback()
                except Exception as e:
                    logger.error(f"Error in cancellation callback: {e}")
    
    def check_cancelled(self):
        """
        Check if the operation has been cancelled.
        
        Returns:
            bool: True if cancelled, False otherwise
            
        Raises:
            OperationCancelledError: If the operation has been cancelled
        """
        if self.is_cancelled:
            raise OperationCancelledError("Operation was cancelled")
        return self.is_cancelled


class OperationCancelledError(Exception):
    """Exception raised when an operation is cancelled."""
    pass