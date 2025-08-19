import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext
import threading
import sys
import os
import builtins
import importlib
import gc
import logging
from pathlib import Path

# Import our utility modules
from utils.memory import run_garbage_collection
from utils.ui import UIUpdateQueue, LogHandler
from utils.progress import EnhancedProgressTracker, CancellationToken, OperationCancelledError
from utils.scraper import optimized_crawl_and_download
from utils.error_handling import ErrorHandler, ScraperError, NetworkError, ImageDownloadError, retry_with_backoff
from persistence.checkpoint import CheckpointManager, generate_job_id

# Import the img_scraper module
import img_scraper

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

class OptimizedImageScraperGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Webcomic Scraper (Optimized)")
        self.root.geometry("800x600")
        self.root.minsize(600, 500)
        
        # Set application icon
        try:
            icon = tk.PhotoImage(file='icons/app_icon_64.png')
            self.root.iconphoto(True, icon)
        except Exception as e:
            logger.warning(f"Could not load application icon: {e}")
        
        # Initialize UI update queue
        self.ui_queue = UIUpdateQueue(root)
        self.ui_queue.start()
        
        # Initialize error handler, cancellation token, and checkpoint manager
        self.error_handler = ErrorHandler()
        self.cancellation_token = None
        self.checkpoint_mgr = CheckpointManager()
        self.current_job_id = None
        
        # Create main frames
        self.create_basic_options_frame()
        self.create_advanced_options_frame()
        self.create_progress_frame()
        self.create_log_frame()
        
        # Initialize variables
        self.scraping_in_progress = False
        self.visited_pages_count = 0
        self.saved_images_count = 0
        
        # Set up output redirection and progress tracking
        self.redirect_stdout()
        self.add_progress_tracking()
        
        # Set up periodic garbage collection
        self.setup_garbage_collection()
    
    def create_basic_options_frame(self):
        basic_frame = ttk.LabelFrame(self.root, text="Basic Options")
        basic_frame.pack(fill="x", expand=False, padx=10, pady=5)
        
        # URL input
        url_frame = ttk.Frame(basic_frame)
        url_frame.pack(fill="x", expand=True, padx=5, pady=5)
        
        url_label = ttk.Label(url_frame, text="Target Site URL:")
        url_label.pack(side="left", padx=5)
        
        self.url_var = tk.StringVar()
        url_entry = ttk.Entry(url_frame, textvariable=self.url_var, width=50)
        url_entry.pack(side="left", fill="x", expand=True, padx=5)
        
        # Output folder input
        folder_frame = ttk.Frame(basic_frame)
        folder_frame.pack(fill="x", expand=True, padx=5, pady=5)
        
        folder_label = ttk.Label(folder_frame, text="Output Folder:")
        folder_label.pack(side="left", padx=5)
        
        self.folder_var = tk.StringVar(value="images")
        folder_entry = ttk.Entry(folder_frame, textvariable=self.folder_var, width=40)
        folder_entry.pack(side="left", fill="x", expand=True, padx=5)
        
        browse_button = ttk.Button(folder_frame, text="Browse...", command=self.browse_output_folder)
        browse_button.pack(side="left", padx=5)
        
        # Advanced options toggle
        toggle_frame = ttk.Frame(basic_frame)
        toggle_frame.pack(fill="x", expand=True, padx=5, pady=5)
        
        self.advanced_visible = tk.BooleanVar(value=False)
        advanced_check = ttk.Checkbutton(
            toggle_frame, 
            text="Show Advanced Options", 
            variable=self.advanced_visible,
            command=self.toggle_advanced_options
        )
        advanced_check.pack(side="left", padx=5)
        
        # Scrape button
        button_frame = ttk.Frame(basic_frame)
        button_frame.pack(fill="x", expand=True, padx=5, pady=10)
        
        self.scrape_button = ttk.Button(
            button_frame, 
            text="Start Scraping", 
            command=self.start_scraping
        )
        self.scrape_button.pack(side="right", padx=5)
        
        # Cancel button (initially disabled)
        self.cancel_button = ttk.Button(
            button_frame,
            text="Cancel",
            command=self.cancel_scraping,
            state=tk.DISABLED
        )
        self.cancel_button.pack(side="right", padx=5)
        
        # Resume button (initially disabled)
        self.resume_button = ttk.Button(
            button_frame,
            text="Resume Last",
            command=self.resume_scraping,
            state=tk.DISABLED
        )
        self.resume_button.pack(side="right", padx=5)
        
        # Clean Up button
        self.cleanup_button = ttk.Button(
            button_frame,
            text="Clean Up",
            command=self.cleanup_non_comic_files,
            state=tk.NORMAL
        )
        self.cleanup_button.pack(side="right", padx=5)
    
    def create_advanced_options_frame(self):
        self.advanced_frame = ttk.LabelFrame(self.root, text="Advanced Options")
        
        # Initially hidden
        if not self.advanced_visible.get():
            self.advanced_frame.pack_forget()
        else:
            self.advanced_frame.pack(fill="x", expand=False, padx=10, pady=5)
        
        # Create a grid for advanced options
        options_frame = ttk.Frame(self.advanced_frame)
        options_frame.pack(fill="x", expand=True, padx=5, pady=5)
        
        # Max pages
        ttk.Label(options_frame, text="Max Pages:").grid(row=0, column=0, sticky="w", padx=5, pady=2)
        self.max_pages_var = tk.IntVar(value=100)
        ttk.Spinbox(options_frame, from_=1, to=1000, textvariable=self.max_pages_var, width=5).grid(
            row=0, column=1, sticky="w", padx=5, pady=2
        )
        
        # Max depth
        ttk.Label(options_frame, text="Max Depth:").grid(row=1, column=0, sticky="w", padx=5, pady=2)
        self.max_depth_var = tk.IntVar(value=2)
        ttk.Spinbox(options_frame, from_=1, to=20, textvariable=self.max_depth_var, width=5).grid(
            row=1, column=1, sticky="w", padx=5, pady=2
        )
        
        # Workers
        ttk.Label(options_frame, text="Workers:").grid(row=2, column=0, sticky="w", padx=5, pady=2)
        self.workers_var = tk.IntVar(value=8)
        ttk.Spinbox(options_frame, from_=1, to=32, textvariable=self.workers_var, width=5).grid(
            row=2, column=1, sticky="w", padx=5, pady=2
        )
        
        # Checkboxes
        self.comic_mode_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(options_frame, text="Comic Mode", variable=self.comic_mode_var).grid(
            row=0, column=2, sticky="w", padx=5, pady=2
        )
        
        self.stop_non_comic_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(options_frame, text="Stop at Non-Comic", variable=self.stop_non_comic_var).grid(
            row=1, column=2, sticky="w", padx=5, pady=2
        )
        
        self.offsite_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(options_frame, text="Allow Offsite", variable=self.offsite_var).grid(
            row=2, column=2, sticky="w", padx=5, pady=2
        )
        
        self.include_covers_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(options_frame, text="Include Covers", variable=self.include_covers_var).grid(
            row=0, column=3, sticky="w", padx=5, pady=2
        )
        
        # Page pattern
        ttk.Label(options_frame, text="Page Pattern:").grid(row=3, column=0, sticky="w", padx=5, pady=2)
        self.page_pattern_var = tk.StringVar()
        ttk.Entry(options_frame, textvariable=self.page_pattern_var, width=40).grid(
            row=3, column=1, columnspan=3, sticky="we", padx=5, pady=2
        )
    
    def create_progress_frame(self):
        progress_frame = ttk.LabelFrame(self.root, text="Progress")
        progress_frame.pack(fill="x", expand=False, padx=10, pady=5)
        
        # Status label
        self.status_var = tk.StringVar(value="Ready")
        status_label = ttk.Label(progress_frame, textvariable=self.status_var)
        status_label.pack(fill="x", expand=True, padx=5, pady=2)
        
        # Progress bar
        self.progress_var = tk.DoubleVar(value=0.0)
        self.progress_bar = ttk.Progressbar(
            progress_frame,
            orient="horizontal",
            length=500,  # Increased length
            mode="determinate",
            variable=self.progress_var
        )
        self.progress_bar.pack(fill="x", expand=True, padx=5, pady=5)
        
        # Counters frame
        counters_frame = ttk.Frame(progress_frame)
        counters_frame.pack(fill="x", expand=True, padx=5, pady=2)
        
        # Pages visited counter
        ttk.Label(counters_frame, text="Pages Visited:").pack(side="left", padx=5)
        self.pages_var = tk.StringVar(value="0")
        ttk.Label(counters_frame, textvariable=self.pages_var).pack(side="left", padx=5)
        
        # Images downloaded counter
        ttk.Label(counters_frame, text="Images Downloaded:").pack(side="left", padx=20)
        self.images_var = tk.StringVar(value="0")
        ttk.Label(counters_frame, textvariable=self.images_var).pack(side="left", padx=5)
        
        # Create enhanced progress tracker
        self.progress_tracker = EnhancedProgressTracker(
            self.ui_queue,
            self.progress_var,
            self.status_var,
            self.pages_var,
            self.images_var,
            self.max_pages_var.get(),
            update_interval=0.2,  # Update UI at most 5 times per second
            progress_bar=self.progress_bar  # Pass the progress bar widget
        )
        
        # Store the progress bar widget in the UI queue for access in other methods
        self.ui_queue.progress_bar = self.progress_bar
    
    def create_log_frame(self):
        log_frame = ttk.LabelFrame(self.root, text="Log Output")
        log_frame.pack(fill="both", expand=True, padx=10, pady=5)
        
        # Create a scrolled text widget for log output
        self.log_text = scrolledtext.ScrolledText(log_frame, wrap=tk.WORD, height=10)
        self.log_text.pack(fill="both", expand=True, padx=5, pady=5)
        self.log_text.config(state=tk.DISABLED)  # Make it read-only
        
        # Auto-scroll option
        self.autoscroll_var = tk.BooleanVar(value=True)
        autoscroll_check = ttk.Checkbutton(
            log_frame, 
            text="Auto-scroll", 
            variable=self.autoscroll_var
        )
        autoscroll_check.pack(side="left", padx=5, pady=2)
        
        # Clear log button
        clear_button = ttk.Button(
            log_frame, 
            text="Clear Log", 
            command=self.clear_log
        )
        clear_button.pack(side="right", padx=5, pady=2)
        
        # Create log handler
        self.log_handler = LogHandler(self.log_text, self.autoscroll_var, max_lines=1000)
    
    def clear_log(self):
        """Clear the log text widget."""
        self.log_text.config(state=tk.NORMAL)
        self.log_text.delete(1.0, tk.END)
        self.log_text.config(state=tk.DISABLED)
    
    def browse_output_folder(self):
        folder = filedialog.askdirectory(
            title="Select Output Folder",
            initialdir=os.path.abspath(self.folder_var.get()) if os.path.exists(self.folder_var.get()) else os.getcwd()
        )
        if folder:
            self.folder_var.set(folder)
    
    def toggle_advanced_options(self):
        if self.advanced_visible.get():
            self.advanced_frame.pack(fill="x", expand=False, padx=10, pady=5, after=self.root.nametowidget(self.advanced_frame.master.winfo_children()[0].winfo_name()))
        else:
            self.advanced_frame.pack_forget()
        
        # Resize window to fit content
        self.root.update_idletasks()
        self.root.geometry("")
    
    def redirect_stdout(self):
        self.original_stdout = sys.stdout
        sys.stdout = self.log_handler
        
        # Restore original stdout when the window is closed
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)
    
    def on_closing(self):
        # Restore original stdout
        sys.stdout = self.original_stdout
        self.root.destroy()
    
    def add_progress_tracking(self):
        # Save original print function
        original_print = builtins.print
        
        # Custom print function that also updates progress
        def custom_print(*args, **kwargs):
            message = " ".join(map(str, args))
            
            # Update pages visited counter
            if "Pages visited:" in message:
                try:
                    count = int(message.split("Pages visited:")[1].strip().split()[0])
                    self.visited_pages_count = count
                    self.progress_tracker.update_progress(visited_pages=count)
                except:
                    pass
            
            # Update images saved counter
            if "Images saved:" in message:
                try:
                    count = int(message.split("Images saved:")[1].strip().split()[0])
                    self.saved_images_count = count
                    self.progress_tracker.update_progress(saved_images=count)
                except:
                    pass
            
            # Update status based on certain messages
            if "[ok]" in message and "Saved" in message:
                self.progress_tracker.update_progress(
                    status=f"Downloading images... ({self.saved_images_count} saved)"
                )
            
            if "Crawl finished" in message:
                self.progress_tracker.update_progress(
                    status="Scraping completed",
                    progress=100
                )
            
            # Call original print
            original_print(*args, **kwargs)
        
        # Replace built-in print with our custom version
        builtins.print = custom_print
        
        # Restore original print when done
        def restore_print():
            builtins.print = original_print
        
        # Ensure we restore the original print function when the window is closed
        original_on_closing = self.on_closing
        def new_on_closing():
            restore_print()
            original_on_closing()
        
        self.on_closing = new_on_closing
    
    def setup_garbage_collection(self):
        """Set up periodic garbage collection during idle periods."""
        def idle_gc():
            if not self.scraping_in_progress:
                collected = run_garbage_collection()
                logger.debug(f"Idle garbage collection freed {collected} objects")
            
            # Schedule next garbage collection
            self.root.after(60000, idle_gc)  # Run every minute
        
        # Start the first garbage collection after 1 minute
        self.root.after(60000, idle_gc)
    
    def validate_inputs(self):
        # Validate URL
        url = self.url_var.get().strip()
        if not url:
            messagebox.showerror("Error", "Please enter a target site URL")
            return False
        
        # Basic URL validation
        if not url.startswith(("http://", "https://")):
            response = messagebox.askokcancel(
                "URL Warning", 
                "URL should start with http:// or https://\nDo you want to continue anyway?"
            )
            if not response:
                return False
        
        # Validate output folder
        folder = self.folder_var.get().strip()
        if not folder:
            messagebox.showerror("Error", "Please enter an output folder")
            return False
        
        # Create output folder if it doesn't exist
        try:
            os.makedirs(folder, exist_ok=True)
        except Exception as e:
            messagebox.showerror("Error", f"Could not create output folder: {e}")
            return False
        
        # Validate numeric inputs
        try:
            max_pages = self.max_pages_var.get()
            if max_pages < 1:
                messagebox.showerror("Error", "Max Pages must be at least 1")
                return False
            
            max_depth = self.max_depth_var.get()
            if max_depth < 1:
                messagebox.showerror("Error", "Max Depth must be at least 1")
                return False
            
            workers = self.workers_var.get()
            if workers < 1:
                messagebox.showerror("Error", "Workers must be at least 1")
                return False
        except:
            messagebox.showerror("Error", "Please enter valid numbers for Max Pages, Max Depth, and Workers")
            return False
        
        # Validate page pattern if provided
        pattern = self.page_pattern_var.get().strip()
        if pattern:
            try:
                import re
                re.compile(pattern)
            except re.error:
                messagebox.showerror("Error", "Invalid regex pattern")
                return False
        
        return True
    
    def ui_update_callback(self, visited_pages=None, saved_images=None, status=None):
        """Callback function for UI updates from the scraper."""
        self.progress_tracker.update_progress(
            visited_pages=visited_pages,
            saved_images=saved_images,
            status=status
        )
    
    def cancel_scraping(self):
        """Cancel the current scraping operation."""
        if self.cancellation_token:
            self.cancellation_token.cancel()
            self.progress_tracker.update_progress(status="Cancelling...")
    
    def start_scraping(self):
        # Validate inputs
        if not self.validate_inputs():
            return
        
        # Disable the scrape button and enable cancel button
        self.scrape_button.config(state="disabled")
        self.resume_button.config(state="disabled")
        self.cancel_button.config(state="normal")
        self.scraping_in_progress = True
        self.cancellation_token = CancellationToken()
        
        # Generate a new job ID for this scraping session
        self.current_job_id = generate_job_id("scrape")
        
        # Reset counters
        self.pages_var.set("0")
        self.images_var.set("0")
        self.progress_var.set(0)
        self.status_var.set("Starting...")
        
        # Update progress tracker with new max pages
        self.progress_tracker.max_pages = self.max_pages_var.get()
        
        # Run garbage collection before starting
        run_garbage_collection()
        
        # Start scraping in a separate thread
        threading.Thread(target=self.scrape_thread, daemon=True).start()
    
    def scrape_thread(self):
        try:
            # Get parameters from GUI
            start_url = self.url_var.get().strip()
            out_dir = self.folder_var.get().strip()
            max_pages = self.max_pages_var.get()
            max_depth = self.max_depth_var.get()
            offsite = self.offsite_var.get()
            max_workers = self.workers_var.get()
            stop_at_non_comic = self.stop_non_comic_var.get()
            page_pattern = self.page_pattern_var.get().strip() or None
            comic_mode = self.comic_mode_var.get()
            include_covers = self.include_covers_var.get()
            
            # Update status
            self.ui_update_callback(status=f"Scraping {start_url}...")
            
            # Log the parameters
            logger.info(f"Starting scrape with parameters:")
            logger.info(f"URL: {start_url}")
            logger.info(f"Output folder: {out_dir}")
            logger.info(f"Max pages: {max_pages}")
            logger.info(f"Max depth: {max_depth}")
            logger.info(f"Allow offsite: {offsite}")
            logger.info(f"Workers: {max_workers}")
            logger.info(f"Comic mode: {comic_mode}")
            logger.info(f"Stop at non-comic: {stop_at_non_comic}")
            logger.info(f"Include covers: {include_covers}")
            if page_pattern:
                logger.info(f"Page pattern: {page_pattern}")
            logger.info("---")
            
            # Start indeterminate progress while initializing
            self.progress_tracker.start_indeterminate_progress("Initializing scraper...")
            
            try:
                # Call the optimized crawl_and_download function with cancellation token and job ID
                result = optimized_crawl_and_download(
                    start_url=start_url,
                    out_dir=out_dir,
                    max_pages=max_pages,
                    max_depth=max_depth,
                    offsite=offsite,
                    max_workers=max_workers,
                    stop_at_non_comic=stop_at_non_comic,
                    page_pattern=page_pattern,
                    ui_update_callback=self.ui_update_callback,
                    cancellation_token=self.cancellation_token,
                    job_id=self.current_job_id,
                    resume=False
                )
                
                # Switch back to determinate progress
                self.progress_tracker.stop_indeterminate_progress()
                # Ensure progress bar maintains its size
                if self.progress_bar:
                    self.progress_bar.config(length=500)
            except OperationCancelledError:
                logger.info("Scraping operation was cancelled by user")
                result = {
                    "visited_pages": self.progress_tracker.visited_pages,
                    "saved_images": self.progress_tracker.saved_images,
                    "skipped_images": 0,
                    "stopped_reason": "Cancelled by user"
                }
            
            # Update status when done
            self.ui_update_callback(
                visited_pages=result["visited_pages"],
                saved_images=result["saved_images"],
                status=f"Scraping completed: {result['stopped_reason']}"
            )
            
        except NetworkError as e:
            # Handle network errors
            error_info = self.error_handler.handle_error(e, {
                "url": start_url,
                "out_dir": out_dir,
                "error_type": "network"
            })
            
            self.ui_update_callback(status=f"Network Error: {str(e)}")
            logger.error(f"NETWORK ERROR: {str(e)}")
            
        except ImageDownloadError as e:
            # Handle image download errors
            error_info = self.error_handler.handle_error(e, {
                "url": e.url,
                "out_dir": out_dir,
                "error_type": "image_download",
                "reason": e.reason
            })
            
            self.ui_update_callback(status=f"Image Download Error: {str(e)}")
            logger.error(f"IMAGE ERROR: {str(e)}")
            
        except Exception as e:
            # Handle other exceptions
            error_info = self.error_handler.handle_error(e, {
                "url": start_url,
                "out_dir": out_dir,
                "error_type": "general"
            })
            
            self.ui_update_callback(status=f"Error: {str(e)}")
            logger.error(f"ERROR: {str(e)}")
            
        finally:
            # Re-enable the scrape button and disable cancel button
            def reset_buttons():
                self.scrape_button.config(state="normal")
                self.cancel_button.config(state="disabled")
                
                # Check if we have any checkpoints to enable the resume button
                checkpoints = self.checkpoint_mgr.list_checkpoints()
                if checkpoints:
                    self.resume_button.config(state="normal")
                else:
                    self.resume_button.config(state="disabled")
                
            self.ui_queue.queue_update(reset_buttons)
            self.scraping_in_progress = False
            self.cancellation_token = None
            
            # Run garbage collection after scraping
            run_garbage_collection()

    def resume_scraping(self):
        """Resume scraping from the last checkpoint."""
        # Check if there are any checkpoints
        checkpoints = self.checkpoint_mgr.list_checkpoints()
        if not checkpoints:
            messagebox.showinfo("No Checkpoints", "No checkpoints found to resume from.")
            return
            
        # Get the most recent checkpoint
        latest_checkpoint = checkpoints[-1]
        
        # Load the checkpoint to get the configuration
        checkpoint = self.checkpoint_mgr.load_checkpoint(latest_checkpoint)
        if not checkpoint or "data" not in checkpoint or "config" not in checkpoint["data"]:
            messagebox.showerror("Invalid Checkpoint", "The checkpoint is invalid or corrupted.")
            return
            
        # Get the configuration from the checkpoint
        config = checkpoint["data"]["config"]
        
        # Update the UI with the configuration
        self.url_var.set(config.get("start_url", ""))
        self.folder_var.set(config.get("out_dir", "images"))
        self.max_pages_var.set(config.get("max_pages", 100))
        self.max_depth_var.set(config.get("max_depth", 2))
        self.offsite_var.set(config.get("offsite", False))
        
        # Validate inputs
        if not self.validate_inputs():
            return
            
        # Disable the scrape button and enable cancel button
        self.scrape_button.config(state="disabled")
        self.resume_button.config(state="disabled")
        self.cancel_button.config(state="normal")
        self.scraping_in_progress = True
        self.cancellation_token = CancellationToken()
        
        # Use the checkpoint job ID
        self.current_job_id = latest_checkpoint
        
        # Reset counters
        self.pages_var.set("0")
        self.images_var.set("0")
        self.progress_var.set(0)
        self.status_var.set("Resuming...")
        
        # Update progress tracker with max pages
        self.progress_tracker.max_pages = self.max_pages_var.get()
        
        # Run garbage collection before starting
        run_garbage_collection()
        
        # Start scraping in a separate thread
        threading.Thread(target=self.resume_thread, args=(latest_checkpoint,), daemon=True).start()
    
    def resume_thread(self, job_id):
        """Thread function for resuming scraping."""
        try:
            # Get parameters from GUI
            start_url = self.url_var.get().strip()
            out_dir = self.folder_var.get().strip()
            max_pages = self.max_pages_var.get()
            max_depth = self.max_depth_var.get()
            offsite = self.offsite_var.get()
            max_workers = self.workers_var.get()
            stop_at_non_comic = self.stop_non_comic_var.get()
            page_pattern = self.page_pattern_var.get().strip() or None
            
            # Update status
            self.ui_update_callback(status=f"Resuming scraping from checkpoint...")
            
            # Start indeterminate progress while initializing
            self.progress_tracker.start_indeterminate_progress("Resuming from checkpoint...")
            
            try:
                # Call the optimized crawl_and_download function with resume=True
                result = optimized_crawl_and_download(
                    start_url=start_url,
                    out_dir=out_dir,
                    max_pages=max_pages,
                    max_depth=max_depth,
                    offsite=offsite,
                    max_workers=max_workers,
                    stop_at_non_comic=stop_at_non_comic,
                    page_pattern=page_pattern,
                    ui_update_callback=self.ui_update_callback,
                    cancellation_token=self.cancellation_token,
                    job_id=job_id,
                    resume=True
                )
                
                # Switch back to determinate progress
                self.progress_tracker.stop_indeterminate_progress()
                # Ensure progress bar maintains its size
                if self.progress_bar:
                    self.progress_bar.config(length=500)
            except OperationCancelledError:
                logger.info("Scraping operation was cancelled by user")
                result = {
                    "visited_pages": self.progress_tracker.visited_pages,
                    "saved_images": self.progress_tracker.saved_images,
                    "skipped_images": 0,
                    "stopped_reason": "Cancelled by user"
                }
                
            # Update status when done
            self.ui_update_callback(
                visited_pages=result["visited_pages"],
                saved_images=result["saved_images"],
                status=f"Scraping completed: {result['stopped_reason']}"
            )
            
        except Exception as e:
            # Handle exceptions using the error handler
            self.error_handler.handle_error(e, {
                "job_id": job_id,
                "operation": "resume"
            }, show_message=True)
            
            self.ui_update_callback(status=f"Error resuming: {str(e)}")
            logger.error(f"ERROR RESUMING: {str(e)}")
            
        finally:
            # Re-enable the scrape button and disable cancel button
            def reset_buttons():
                self.scrape_button.config(state="normal")
                self.cancel_button.config(state="disabled")
                
                # Check if we have any checkpoints to enable the resume button
                checkpoints = self.checkpoint_mgr.list_checkpoints()
                if checkpoints:
                    self.resume_button.config(state="normal")
                else:
                    self.resume_button.config(state="disabled")
                
            self.ui_queue.queue_update(reset_buttons)
            self.scraping_in_progress = False
            self.cancellation_token = None
            
            # Run garbage collection after scraping
            run_garbage_collection()
            
    def cleanup_non_comic_files(self):
        """Clean up non-comic files from the output directory."""
        # Get the output directory
        out_dir = self.folder_var.get().strip()
        
        # Validate output directory
        if not out_dir:
            messagebox.showerror("Error", "Please enter an output folder")
            return
            
        if not os.path.exists(out_dir):
            messagebox.showerror("Error", "Output folder does not exist")
            return
            
        # Ask user for cleanup options
        cleanup_dialog = tk.Toplevel(self.root)
        cleanup_dialog.title("Clean Up Options")
        cleanup_dialog.geometry("400x200")
        cleanup_dialog.transient(self.root)
        cleanup_dialog.grab_set()
        
        # Center the dialog
        cleanup_dialog.update_idletasks()
        width = cleanup_dialog.winfo_width()
        height = cleanup_dialog.winfo_height()
        x = (self.root.winfo_width() // 2) - (width // 2) + self.root.winfo_x()
        y = (self.root.winfo_height() // 2) - (height // 2) + self.root.winfo_y()
        cleanup_dialog.geometry(f"{width}x{height}+{x}+{y}")
        
        # Create options frame
        options_frame = ttk.Frame(cleanup_dialog, padding=10)
        options_frame.pack(fill="both", expand=True)
        
        # Add explanation text
        ttk.Label(options_frame, text="This will identify files that don't appear to be comic pages\n"
                                     "based on filename patterns and file types.",
                 wraplength=380, justify="center").pack(pady=10)
        
        # Add options
        action_var = tk.StringVar(value="move")
        ttk.Radiobutton(options_frame, text="Move non-comic files to subfolder",
                       variable=action_var, value="move").pack(anchor="w", pady=2)
        ttk.Radiobutton(options_frame, text="Delete non-comic files",
                       variable=action_var, value="delete").pack(anchor="w", pady=2)
        ttk.Radiobutton(options_frame, text="Only identify non-comic files (no changes)",
                       variable=action_var, value="identify").pack(anchor="w", pady=2)
        
        # Add page pattern option
        pattern_frame = ttk.Frame(options_frame)
        pattern_frame.pack(fill="x", pady=5)
        ttk.Label(pattern_frame, text="Page Pattern:").pack(side="left")
        pattern_var = tk.StringVar(value=self.page_pattern_var.get())
        pattern_entry = ttk.Entry(pattern_frame, textvariable=pattern_var, width=30)
        pattern_entry.pack(side="left", fill="x", expand=True, padx=5)
        
        # Add buttons
        button_frame = ttk.Frame(options_frame)
        button_frame.pack(fill="x", pady=10)
        
        def on_cancel():
            cleanup_dialog.destroy()
            
        def on_proceed():
            action = action_var.get()
            pattern = pattern_var.get().strip() or None
            cleanup_dialog.destroy()
            
            # Start cleanup in a separate thread
            threading.Thread(target=self.cleanup_thread,
                           args=(out_dir, action, pattern),
                           daemon=True).start()
            
        ttk.Button(button_frame, text="Cancel", command=on_cancel).pack(side="right", padx=5)
        ttk.Button(button_frame, text="Proceed", command=on_proceed).pack(side="right", padx=5)
        
    def cleanup_thread(self, out_dir, action, page_pattern):
        """Thread function for cleaning up non-comic files."""
        try:
            # Update UI to show we're working
            self.ui_update_callback(status="Analyzing files for cleanup...")
            
            # Ensure progress bar maintains its size
            if self.progress_bar:
                self.progress_bar.config(length=500)
                
            self.progress_tracker.start_indeterminate_progress("Analyzing files...")
            
            # Disable buttons during cleanup
            self.ui_queue.queue_update(lambda: self.cleanup_button.config(state="disabled"))
            self.ui_queue.queue_update(lambda: self.scrape_button.config(state="disabled"))
            
            # Determine cleanup options based on action
            move_to_subfolder = (action == "move")
            delete = (action == "delete")
            
            # Call the cleanup function
            results = utils.scraper.cleanup_non_comic_files(
                out_dir=out_dir,
                move_to_subfolder=move_to_subfolder,
                delete=delete,
                page_pattern=page_pattern
            )
            
            # Update UI with results
            self.progress_tracker.stop_indeterminate_progress()
            
            # Ensure progress bar maintains its size
            if self.progress_bar:
                self.progress_bar.config(length=500)
            
            # Create a summary message
            if action == "move":
                action_msg = f"Moved {results['moved_files']} files to non_comic_files subfolder"
            elif action == "delete":
                action_msg = f"Deleted {results['deleted_files']} files"
            else:
                action_msg = "No files were moved or deleted (identify-only mode)"
                
            summary = (f"Cleanup complete!\n\n"
                      f"Total files: {results['total_files']}\n"
                      f"Comic files: {results['comic_files']}\n"
                      f"Non-comic files: {results['non_comic_files']}\n\n"
                      f"{action_msg}")
            
            # Show results in a message box
            self.ui_queue.queue_update(lambda: messagebox.showinfo("Cleanup Results", summary))
            
            # Update status
            self.ui_update_callback(status=f"Cleanup complete: {results['non_comic_files']} non-comic files found")
            
        except Exception as e:
            # Handle exceptions
            self.progress_tracker.stop_indeterminate_progress()
            
            # Ensure progress bar maintains its size in case of error
            if self.progress_bar:
                self.progress_bar.config(length=500)
            error_msg = str(e)
            self.ui_update_callback(status=f"Error during cleanup: {error_msg}")
            self.ui_queue.queue_update(lambda: messagebox.showerror("Cleanup Error", f"An error occurred: {error_msg}"))
            logger.error(f"CLEANUP ERROR: {error_msg}")
            
        finally:
            # Re-enable buttons
            self.ui_queue.queue_update(lambda: self.cleanup_button.config(state="normal"))
            self.ui_queue.queue_update(lambda: self.scrape_button.config(state="normal"))


def main():
    root = tk.Tk()
    app = OptimizedImageScraperGUI(root)
    
    # Handle application shutdown
    original_destroy = root.destroy
    def on_destroy():
        # Clean up resources
        if hasattr(app, 'progress_tracker'):
            app.progress_tracker.shutdown()
        original_destroy()
    root.destroy = on_destroy
    
    root.mainloop()

if __name__ == "__main__":
    main()