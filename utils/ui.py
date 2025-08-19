"""
UI responsiveness utilities for the webcomic scraper application.
"""

import queue
import threading
import time
import tkinter as tk
import logging

logger = logging.getLogger(__name__)

class UIUpdateQueue:
    """
    A queue for UI updates to prevent blocking the main thread.
    This implements a producer-consumer pattern for UI updates.
    """
    def __init__(self, root, process_interval=50):
        """
        Initialize a UI update queue.
        
        Args:
            root: The Tkinter root window
            process_interval: How often to process updates (milliseconds)
        """
        self.root = root
        self.process_interval = process_interval
        self.queue = queue.Queue()
        self.is_processing = False
        self.progress_bar = None  # Store reference to progress bar widget
        
    def start(self):
        """Start processing UI updates."""
        self.is_processing = True
        self.process_updates()
        
    def stop(self):
        """Stop processing UI updates."""
        self.is_processing = False
        
    def process_updates(self):
        """Process pending UI updates from the queue."""
        if not self.is_processing:
            return
            
        try:
            # Process up to 10 updates at once to prevent UI lag
            for _ in range(10):
                if self.queue.empty():
                    break
                update_func, args, kwargs = self.queue.get_nowait()
                try:
                    update_func(*args, **kwargs)
                except Exception as e:
                    logger.error(f"Error in UI update: {e}")
                finally:
                    self.queue.task_done()
        except queue.Empty:
            pass
        finally:
            # Schedule the next update
            self.root.after(self.process_interval, self.process_updates)
            
    def queue_update(self, update_func, *args, **kwargs):
        """
        Queue a UI update to be processed by the main thread.
        
        Args:
            update_func: The function to call for the update
            *args: Arguments to pass to the function
            **kwargs: Keyword arguments to pass to the function
        """
        self.queue.put((update_func, args, kwargs))


class ThrottledUpdater:
    """
    Throttle updates to prevent UI overload from rapidly changing values.
    """
    def __init__(self, update_func, min_interval=0.1):
        """
        Initialize a throttled updater.
        
        Args:
            update_func: The function to call for updates
            min_interval: Minimum time between updates (seconds)
        """
        self.update_func = update_func
        self.min_interval = min_interval
        self.last_update = 0
        self.pending_value = None
        self.pending_update = False
        self.lock = threading.Lock()
        
    def update(self, value):
        """
        Update with a new value, throttling if updates are too frequent.
        
        Args:
            value: The value to update with
        """
        with self.lock:
            current_time = time.time()
            self.pending_value = value
            
            if current_time - self.last_update >= self.min_interval:
                # Update immediately
                self.update_func(value)
                self.last_update = current_time
                self.pending_update = False
            elif not self.pending_update:
                # Schedule a delayed update
                self.pending_update = True
                threading.Timer(
                    self.min_interval - (current_time - self.last_update),
                    self._do_pending_update
                ).start()
                
    def _do_pending_update(self):
        """Perform a pending update with the most recent value."""
        with self.lock:
            if self.pending_update:
                self.update_func(self.pending_value)
                self.last_update = time.time()
                self.pending_update = False


class ProgressTracker:
    """
    Track progress of long-running operations and update the UI.
    """
    def __init__(self, ui_queue, progress_var, status_var,
                 pages_var, images_var, max_pages, progress_bar=None):
        """
        Initialize a progress tracker.
        
        Args:
            ui_queue: The UI update queue
            progress_var: The progress bar variable
            status_var: The status text variable
            pages_var: The pages visited counter variable
            images_var: The images downloaded counter variable
            max_pages: The maximum number of pages to visit
            progress_bar: The progress bar widget (optional)
        """
        self.ui_queue = ui_queue
        self.progress_var = progress_var
        self.status_var = status_var
        self.pages_var = pages_var
        self.images_var = images_var
        self.max_pages = max_pages
        self.progress_bar = progress_bar
        self.visited_pages = 0
        self.saved_images = 0
        
    def update_progress(self, visited_pages=None, saved_images=None, status=None):
        """
        Update the progress tracking UI elements.
        
        Args:
            visited_pages: Number of pages visited (or None to keep current)
            saved_images: Number of images saved (or None to keep current)
            status: Status message (or None to keep current)
        """
        if visited_pages is not None:
            self.visited_pages = visited_pages
            
        if saved_images is not None:
            self.saved_images = saved_images
            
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
            if status is not None:
                self.status_var.set(status)
                
        self.ui_queue.queue_update(_update)
        
    def start_indeterminate_progress(self, message):
        """
        Switch to indeterminate progress mode for operations with unknown duration.
        
        Args:
            message: Status message to display
        """
        def _update():
            # Update the progress bar if available
            if self.progress_bar:
                # Save the current length before changing mode
                current_length = self.progress_bar.cget("length")
                self.progress_bar.config(mode="indeterminate")
                # Ensure the length is maintained
                self.progress_bar.config(length=current_length)
                self.progress_bar.start(10)  # Animation speed
            self.status_var.set(message)
            
        self.ui_queue.queue_update(_update)
        
    def stop_indeterminate_progress(self):
        """Return to determinate progress mode."""
        def _update():
            # Update the progress bar if available
            if self.progress_bar:
                # Save the current length before changing mode
                current_length = self.progress_bar.cget("length")
                self.progress_bar.stop()
                self.progress_bar.config(mode="determinate")
                # Ensure the length is maintained
                self.progress_bar.config(length=current_length)
                    
        self.ui_queue.queue_update(_update)


class LogHandler:
    """
    Handle log messages and update the UI.
    """
    def __init__(self, log_text, autoscroll_var, max_lines=1000):
        """
        Initialize a log handler.
        
        Args:
            log_text: The text widget to display logs in
            autoscroll_var: Boolean variable controlling auto-scrolling
            max_lines: Maximum number of lines to keep in the log
        """
        self.log_text = log_text
        self.autoscroll_var = autoscroll_var
        self.max_lines = max_lines
        self.buffer = ""
        
    def write(self, string):
        """
        Write a string to the log.
        
        Args:
            string: The string to write
        """
        self.buffer += string
        if '\n' in self.buffer:
            lines = self.buffer.split('\n')
            self.buffer = lines[-1]  # Keep the last incomplete line in the buffer
            
            # Process complete lines
            complete_lines = '\n'.join(lines[:-1]) + '\n'
            self.log_text.after(0, self.update_text_widget, complete_lines)
            
    def update_text_widget(self, text):
        """
        Update the text widget with new log text.
        
        Args:
            text: The text to add to the log
        """
        self.log_text.config(state=tk.NORMAL)
        
        # Count lines and trim if needed
        line_count = int(self.log_text.index('end-1c').split('.')[0])
        
        if line_count > self.max_lines:
            # Delete oldest lines, keeping the most recent
            self.log_text.delete('1.0', f'{line_count - self.max_lines + 1}.0')
            
        self.log_text.insert(tk.END, text)
        self.log_text.config(state=tk.DISABLED)
        
        # Auto-scroll if enabled
        if self.autoscroll_var.get():
            self.log_text.see(tk.END)
            
    def flush(self):
        """Flush the buffer."""
        if self.buffer:
            self.log_text.after(0, self.update_text_widget, self.buffer)
            self.buffer = ""