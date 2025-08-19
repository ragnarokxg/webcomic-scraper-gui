import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext
import threading
import sys
import os
import builtins
import importlib
from pathlib import Path

# Import the img_scraper module
import img_scraper

class ImageScraperGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Webcomic Scraper")
        self.root.geometry("800x600")
        self.root.minsize(600, 500)
        
        # Set application icon
        try:
            icon = tk.PhotoImage(file='icons/app_icon_64.png')
            self.root.iconphoto(True, icon)
        except Exception as e:
            print(f"Could not load application icon: {e}")
        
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
        
        # Clean Up button
        self.cleanup_button = ttk.Button(
            button_frame,
            text="Clean Up",
            command=self.cleanup_non_comic_files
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
            command=lambda: self.log_text.config(state=tk.NORMAL) or self.log_text.delete(1.0, tk.END) or self.log_text.config(state=tk.DISABLED)
        )
        clear_button.pack(side="right", padx=5, pady=2)
    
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
        sys.stdout = StdoutRedirector(self.log_text, self.autoscroll_var)
        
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
                    self.root.after(0, lambda: self.pages_var.set(str(count)))
                    self.visited_pages_count = count
                except:
                    pass
            
            # Update images saved counter
            if "Images saved:" in message:
                try:
                    count = int(message.split("Images saved:")[1].strip().split()[0])
                    self.root.after(0, lambda: self.images_var.set(str(count)))
                    self.saved_images_count = count
                except:
                    pass
            
            # Update progress bar based on max pages
            if self.visited_pages_count > 0 and self.max_pages_var.get() > 0:
                progress = min(100, (self.visited_pages_count / self.max_pages_var.get()) * 100)
                self.root.after(0, lambda: self.progress_var.set(progress))
            
            # Update status based on certain messages
            if "[ok]" in message and "Saved" in message:
                self.root.after(0, lambda: self.status_var.set(f"Downloading images... ({self.saved_images_count} saved)"))
            
            if "Crawl finished" in message:
                self.root.after(0, lambda: self.status_var.set("Scraping completed"))
                self.root.after(0, lambda: self.progress_var.set(100))
            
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
    
    def start_scraping(self):
        # Validate inputs
        if not self.validate_inputs():
            return
        
        # Disable the scrape button while scraping
        self.scrape_button.config(state="disabled")
        self.scraping_in_progress = True
        
        # Reset counters
        self.pages_var.set("0")
        self.images_var.set("0")
        self.progress_var.set(0)
        self.status_var.set("Starting...")
        
        # Set progress bar to determinate mode
        self.progress_bar.config(mode="determinate")
        
        # Clear log if it's too long
        if float(self.log_text.index('end-1c')) > 10000:
            self.log_text.config(state=tk.NORMAL)
            self.log_text.delete(1.0, tk.END)
            self.log_text.config(state=tk.DISABLED)
        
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
            self.root.after(0, lambda: self.status_var.set(f"Scraping {start_url}..."))
            
            # Log the parameters
            print(f"Starting scrape with parameters:")
            print(f"URL: {start_url}")
            print(f"Output folder: {out_dir}")
            print(f"Max pages: {max_pages}")
            print(f"Max depth: {max_depth}")
            print(f"Allow offsite: {offsite}")
            print(f"Workers: {max_workers}")
            print(f"Comic mode: {comic_mode}")
            print(f"Stop at non-comic: {stop_at_non_comic}")
            print(f"Include covers: {include_covers}")
            if page_pattern:
                print(f"Page pattern: {page_pattern}")
            print("---")
            
            # Call the crawl_and_download function
            img_scraper.crawl_and_download(
                start_url=start_url,
                out_dir=out_dir,
                max_pages=max_pages,
                max_depth=max_depth,
                offsite=offsite,
                max_workers=max_workers,
                stop_at_non_comic=stop_at_non_comic,
                page_pattern=page_pattern
            )
            
            # Update status when done
            self.root.after(0, lambda: self.status_var.set("Scraping completed"))
            self.root.after(0, lambda: self.progress_var.set(100))
        except Exception as e:
            # Handle exceptions
            error_msg = str(e)
            self.root.after(0, lambda: self.status_var.set(f"Error: {error_msg}"))
            self.root.after(0, lambda: self.log_text.config(state=tk.NORMAL))
            self.root.after(0, lambda: self.log_text.insert(tk.END, f"\nERROR: {error_msg}\n"))
            self.root.after(0, lambda: self.log_text.config(state=tk.DISABLED))
            self.root.after(0, lambda: self.log_text.see(tk.END))
        finally:
            # Re-enable the scrape button
            self.root.after(0, lambda: self.scrape_button.config(state="normal"))
            self.scraping_in_progress = False
            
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
            self.root.after(0, lambda: self.status_var.set("Analyzing files for cleanup..."))
            self.root.after(0, lambda: self.progress_var.set(0))
            
            # Set progress bar to indeterminate mode
            self.root.after(0, lambda: self.progress_bar.config(mode="indeterminate", length=500))
            self.root.after(0, lambda: self.progress_bar.start(10))  # Start animation
            
            # Disable buttons during cleanup
            self.root.after(0, lambda: self.cleanup_button.config(state="disabled"))
            self.root.after(0, lambda: self.scrape_button.config(state="disabled"))
            
            # Import the cleanup function from utils.scraper
            import importlib
            scraper_module = importlib.import_module("utils.scraper")
            
            # Determine cleanup options based on action
            move_to_subfolder = (action == "move")
            delete = (action == "delete")
            
            # Call the cleanup function
            results = scraper_module.cleanup_non_comic_files(
                out_dir=out_dir,
                move_to_subfolder=move_to_subfolder,
                delete=delete,
                page_pattern=page_pattern
            )
            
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
            self.root.after(0, lambda: messagebox.showinfo("Cleanup Results", summary))
            
            # Update status
            self.root.after(0, lambda: self.status_var.set(f"Cleanup complete: {results['non_comic_files']} non-comic files found"))
            self.root.after(0, lambda: self.progress_var.set(100))
            
            # Set progress bar back to determinate mode
            self.root.after(0, lambda: self.progress_bar.stop())  # Stop animation
            self.root.after(0, lambda: self.progress_bar.config(mode="determinate", length=500))
            
        except Exception as e:
            # Handle exceptions
            error_msg = str(e)
            self.root.after(0, lambda: self.status_var.set(f"Error during cleanup: {error_msg}"))
            self.root.after(0, lambda: messagebox.showerror("Cleanup Error", f"An error occurred: {error_msg}"))
            
            # Set progress bar back to determinate mode in case of error
            self.root.after(0, lambda: self.progress_bar.stop())
            self.root.after(0, lambda: self.progress_bar.config(mode="determinate", length=500))
            
        finally:
            # Re-enable buttons
            self.root.after(0, lambda: self.cleanup_button.config(state="normal"))
            self.root.after(0, lambda: self.scrape_button.config(state="normal"))

class StdoutRedirector:
    def __init__(self, text_widget, autoscroll_var):
        self.text_widget = text_widget
        self.autoscroll_var = autoscroll_var
        self.buffer = ""
        self.root = self.text_widget.winfo_toplevel()
        
    def write(self, string):
        self.buffer += string
        if '\n' in self.buffer:
            lines = self.buffer.split('\n')
            self.buffer = lines[-1]  # Keep the last incomplete line in the buffer
            
            # Process complete lines
            complete_lines = '\n'.join(lines[:-1]) + '\n'
            self.root.after(0, self.update_text_widget, complete_lines)
    
    def update_text_widget(self, text):
        self.text_widget.config(state=tk.NORMAL)
        self.text_widget.insert(tk.END, text)
        self.text_widget.config(state=tk.DISABLED)
        
        # Auto-scroll if enabled
        if self.autoscroll_var.get():
            self.text_widget.see(tk.END)
    
    def flush(self):
        if self.buffer:
            self.root.after(0, self.update_text_widget, self.buffer)
            self.buffer = ""

def main():
    root = tk.Tk()
    app = ImageScraperGUI(root)
    root.mainloop()

if __name__ == "__main__":
    main()