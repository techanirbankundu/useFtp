import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, filedialog
from ftplib import FTP
import json
import os
import sys
import platform
import subprocess
import tempfile
import shutil
import threading
import webbrowser
from pathlib import Path

COLLECTION_FILE = "collections.json"

def resource_path(relative_path):
    """Get absolute path to resource, works for dev and for PyInstaller"""
    try:
        # PyInstaller creates a temp folder and stores path in _MEIPASS
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")
    
    return os.path.join(base_path, relative_path)

def get_exe_directory():
    """Get the directory where the exe is located (for writable files like collections.json)"""
    if getattr(sys, 'frozen', False):
        # Running as compiled exe
        return os.path.dirname(sys.executable)
    else:
        # Running as script
        return os.path.dirname(os.path.abspath(__file__))

class FTPExplorer:
    def __init__(self, root):
        self.root = root
        self.root.title("FTP Explorer - Enhanced Edition")
        self.root.geometry("1400x700")
        self.root.minsize(1000, 500)

        self.ftp = None
        self.current_collection = None  # Store current connection details
        self.collections = []
        self.current_path = "/"
        self.path_history = []
        self.history_index = -1
        self.upload_queue = []
        self.uploading = False
        self.connected_local_dir = None  # Store connected local directory
        
        self.load_collections()
        self.detect_editors()
        self.load_icons()
        self.create_ui()

    def load_icons(self):
        """Load custom icons if available"""
        self.icons = {}
        
        try:
            # Try to load custom icons using resource_path for PyInstaller compatibility
            file_icon_path = resource_path("file.png")
            folder_icon_path = resource_path("folder.png")
            server_icon_path = resource_path("server.png")
            
            if os.path.exists(file_icon_path):
                self.icons['file'] = tk.PhotoImage(file=file_icon_path).subsample(35, 35)
            if os.path.exists(folder_icon_path):
                self.icons['folder'] = tk.PhotoImage(file=folder_icon_path).subsample(35, 35)
            if os.path.exists(server_icon_path):
                self.icons['server'] = tk.PhotoImage(file=server_icon_path).subsample(35, 35)
        except Exception as e:
            print(f"Could not load icons: {e}")

    def detect_editors(self):
        """Detect installed code editors on the system"""
        self.editors = []
        system = platform.system()
        
        if system == "Windows":
            potential_editors = [
                ("Notepad++", r"C:\Program Files\Notepad++\notepad++.exe"),
                ("VS Code", r"C:\Program Files\Microsoft VS Code\Code.exe"),
                ("Sublime Text", r"C:\Program Files\Sublime Text\sublime_text.exe"),
                ("Atom", r"C:\Users\{}\AppData\Local\atom\atom.exe".format(os.getenv('USERNAME'))),
                ("Notepad", "notepad.exe"),
            ]
        elif system == "Darwin":
            potential_editors = [
                ("VS Code", "/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code"),
                ("Sublime Text", "/Applications/Sublime Text.app/Contents/SharedSupport/bin/subl"),
                ("Atom", "/Applications/Atom.app/Contents/Resources/app/atom.sh"),
                ("TextEdit", "open -a TextEdit"),
            ]
        else:
            potential_editors = [
                ("VS Code", "code"),
                ("Sublime Text", "subl"),
                ("Atom", "atom"),
                ("gedit", "gedit"),
                ("nano", "nano"),
                ("vim", "vim"),
            ]
        
        for name, path in potential_editors:
            if system == "Windows":
                if os.path.exists(path):
                    self.editors.append((name, path))
            else:
                try:
                    if shutil.which(path.split()[0]):
                        self.editors.append((name, path))
                except:
                    pass
        
        if system == "Windows":
            self.editors.append(("Notepad", "notepad.exe"))
        elif system == "Darwin":
            self.editors.append(("TextEdit", "open -e"))
        else:
            self.editors.append(("Default Editor", "xdg-open"))

    def create_ui(self):
        # Create menu bar
        menubar = tk.Menu(self.root)
        self.root.config(menu=menubar)
        
        # Help menu
        help_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Help", menu=help_menu)
        help_menu.add_command(label="About", command=self.show_about)
        
        main_frame = ttk.Frame(self.root)
        main_frame.pack(fill="both", expand=True)

        # Left: Collections Panel
        left_frame = ttk.LabelFrame(main_frame, text="📁 Saved FTP Collections", padding=5)
        left_frame.pack(side="left", fill="y", padx=5, pady=5)

        # Use ttk.Treeview as a listbox replacement
        collection_scroll = ttk.Scrollbar(left_frame, orient="vertical")
        self.collection_list = ttk.Treeview(left_frame, height=15, show="tree", yscrollcommand=collection_scroll.set)
        collection_scroll.config(command=self.collection_list.yview)
        collection_scroll.pack(side="right", fill="y")
        self.collection_list.pack(fill="both", expand=True)
        self.collection_list.bind("<Double-1>", self.connect_selected_collection)

        btn_frame = ttk.Frame(left_frame)
        btn_frame.pack(fill="x", pady=5)
        ttk.Button(btn_frame, text="➕ Add", command=self.add_collection).pack(side="left", expand=True, padx=2)
        ttk.Button(btn_frame, text="🗑 Delete", command=self.delete_collection).pack(side="left", expand=True, padx=2)
        ttk.Button(btn_frame, text="🔌 Connect", command=self.connect_selected_collection).pack(side="left", expand=True, padx=2)

        # Upload Queue Panel
        queue_frame = ttk.LabelFrame(left_frame, text="📤 Upload Queue", padding=5)
        queue_frame.pack(fill="both", expand=True, pady=(10, 0))

        # Connected directory label
        self.connected_dir_label = ttk.Label(queue_frame, text="No folder connected", foreground="gray")
        self.connected_dir_label.pack(fill="x", pady=(0, 5))

        # Queue list with scrollbar (using ttk.Treeview)
        queue_scroll = ttk.Scrollbar(queue_frame, orient="vertical")
        self.queue_list = ttk.Treeview(queue_frame, height=10, show="tree", yscrollcommand=queue_scroll.set)
        queue_scroll.config(command=self.queue_list.yview)
        queue_scroll.pack(side="right", fill="y")
        self.queue_list.pack(side="left", fill="both", expand=True)

        queue_btn_frame = ttk.Frame(queue_frame)
        queue_btn_frame.pack(fill="x", pady=5)
        ttk.Button(queue_btn_frame, text="📁 Connect Folder", command=self.connect_local_folder).pack(fill="x", pady=(0, 2))
        ttk.Button(queue_btn_frame, text="🔄 Refresh", command=self.refresh_connected_folder).pack(fill="x", pady=(0, 2))
        ttk.Button(queue_btn_frame, text="➕ Add Files", command=self.add_files_to_queue).pack(side="left", expand=True, padx=2)
        ttk.Button(queue_btn_frame, text="➕ Add Folder", command=self.add_folder_to_queue).pack(side="left", expand=True, padx=2)
        ttk.Button(queue_btn_frame, text="🗑 Remove", command=self.remove_from_queue).pack(side="left", expand=True, padx=2)
        ttk.Button(queue_btn_frame, text="🚀 Upload All", command=self.start_upload_queue).pack(fill="x", pady=(5, 0))

        self.refresh_collection_list()

        # Right: FTP file browser
        right_frame = ttk.Frame(main_frame)
        right_frame.pack(side="left", fill="both", expand=True)

        # Navigation toolbar
        nav_frame = ttk.Frame(right_frame)
        nav_frame.pack(fill="x", padx=10, pady=5)

        ttk.Button(nav_frame, text="⬅ Back", command=self.go_back, width=8).pack(side="left", padx=2)
        ttk.Button(nav_frame, text="➡ Forward", command=self.go_forward, width=10).pack(side="left", padx=2)
        ttk.Button(nav_frame, text="⬆ Up", command=self.go_up, width=8).pack(side="left", padx=2)
        ttk.Button(nav_frame, text="🔄 Refresh", command=self.refresh_view, width=10).pack(side="left", padx=2)
        ttk.Button(nav_frame, text="📁 New Folder", command=self.create_folder, width=12).pack(side="left", padx=2)
        ttk.Button(nav_frame, text="📄 Upload", command=self.upload_file, width=10).pack(side="left", padx=2)
        ttk.Button(nav_frame, text="⬇ Download All", command=self.download_all, width=14).pack(side="left", padx=2)

        # Path bar
        path_frame = ttk.Frame(right_frame)
        path_frame.pack(fill="x", padx=10, pady=5)
        
        ttk.Label(path_frame, text="📍 Path:").pack(side="left", padx=5)
        self.path_entry = ttk.Entry(path_frame)
        self.path_entry.pack(side="left", fill="x", expand=True, padx=5)
        self.path_entry.bind("<Return>", lambda e: self.navigate_to_path())
        ttk.Button(path_frame, text="Go", command=self.navigate_to_path, width=5).pack(side="left")

        # File tree with hierarchical structure
        tree_frame = ttk.Frame(right_frame)
        tree_frame.pack(fill="both", expand=True, padx=10, pady=5)

        tree_scroll_y = ttk.Scrollbar(tree_frame, orient="vertical")
        tree_scroll_x = ttk.Scrollbar(tree_frame, orient="horizontal")
        
        self.tree = ttk.Treeview(
            tree_frame, 
            columns=("Type", "Size", "Modified"), 
            show="tree headings",
            yscrollcommand=tree_scroll_y.set,
            xscrollcommand=tree_scroll_x.set
        )
        
        tree_scroll_y.config(command=self.tree.yview)
        tree_scroll_x.config(command=self.tree.xview)
        
        tree_scroll_y.pack(side="right", fill="y")
        tree_scroll_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)

        self.tree.heading("#0", text="Name")
        self.tree.heading("Type", text="Type")
        self.tree.heading("Size", text="Size")
        self.tree.heading("Modified", text="Modified")
        
        self.tree.column("#0", width=300)
        self.tree.column("Type", width=80)
        self.tree.column("Size", width=100)
        self.tree.column("Modified", width=150)

        self.tree.bind("<Double-1>", self.on_double_click)
        self.tree.bind("<Button-3>", self.show_context_menu)

        # Progress bar
        self.progress = ttk.Progressbar(right_frame, mode='determinate')
        self.progress.pack(fill="x", padx=10, pady=5)

        # Status bar
        self.status_label = ttk.Label(right_frame, text="Not connected", anchor="w")
        self.status_label.pack(fill="x", side="bottom", padx=10, pady=5)

        ttk.Button(right_frame, text="🔌 Disconnect", command=self.disconnect).pack(side="bottom", pady=5)

    # Upload Queue Management
    def add_files_to_queue(self):
        """Add files to upload queue"""
        files = filedialog.askopenfilenames(title="Select files to add to queue")
        if files:
            added = 0
            for file_path in files:
                # Normalize path to handle Windows/Unix differences
                normalized_path = os.path.normpath(os.path.abspath(file_path))
                # For individual files, relative path is just the filename
                relative_path = os.path.basename(normalized_path)
                # Check if already in queue (normalize existing paths too)
                existing_paths = [os.path.normpath(os.path.abspath(p[0])) if isinstance(p, tuple) else os.path.normpath(os.path.abspath(p)) for p in self.upload_queue]
                if normalized_path not in existing_paths:
                    self.upload_queue.append((normalized_path, relative_path))
                    added += 1
            self.refresh_queue_list()
            if added > 0:
                messagebox.showinfo("Success", f"Added {added} file(s) to queue")
            else:
                messagebox.showinfo("Info", "All selected files are already in the queue")

    def add_folder_to_queue(self):
        """Add all files from a folder to upload queue"""
        folder = filedialog.askdirectory(title="Select folder to add to queue")
        if folder:
            count = 0
            normalized_folder = os.path.normpath(os.path.abspath(folder))
            existing_paths = [os.path.normpath(os.path.abspath(p[0])) if isinstance(p, tuple) else os.path.normpath(os.path.abspath(p)) for p in self.upload_queue]
            for root, dirs, files in os.walk(normalized_folder):
                for file in files:
                    file_path = os.path.normpath(os.path.join(root, file))
                    if file_path not in existing_paths:
                        # Calculate relative path from the selected folder root
                        try:
                            relative_path = os.path.relpath(file_path, normalized_folder)
                            # Convert to forward slashes for FTP (Unix-style paths)
                            relative_path = relative_path.replace("\\", "/")
                        except ValueError:
                            # If paths are on different drives (Windows), just use filename
                            relative_path = file
                        self.upload_queue.append((file_path, relative_path))
                        existing_paths.append(file_path)  # Update to avoid duplicates
                        count += 1
            self.refresh_queue_list()
            if count > 0:
                messagebox.showinfo("Success", f"Added {count} file(s) from folder to queue")
            else:
                messagebox.showinfo("Info", "All files from folder are already in the queue")

    def remove_from_queue(self):
        """Remove selected item from queue"""
        selection = self.queue_list.selection()
        if selection:
            # Get the selected item's text
            selected_item = selection[0]
            item_text = self.queue_list.item(selected_item, "text")
            
            # Find and remove from upload_queue
            for queue_item in self.upload_queue[:]:
                if isinstance(queue_item, tuple):
                    file_path, relative_path = queue_item
                    if relative_path == item_text:
                        self.upload_queue.remove(queue_item)
                        break
                else:
                    if os.path.basename(queue_item) == item_text:
                        self.upload_queue.remove(queue_item)
                        break
            
            self.refresh_queue_list()

    def refresh_queue_list(self):
        """Refresh the queue list display"""
        # Clear all items
        for item in self.queue_list.get_children():
            self.queue_list.delete(item)
        # Add queue items
        for queue_item in self.upload_queue:
            if isinstance(queue_item, tuple):
                file_path, relative_path = queue_item
                # Show relative path in the list (folder structure)
                self.queue_list.insert("", "end", text=relative_path)
            else:
                # Backward compatibility with old format
                filename = os.path.basename(queue_item)
                self.queue_list.insert("", "end", text=filename)

    def connect_local_folder(self):
        """Connect a local folder and add all files to queue"""
        folder = filedialog.askdirectory(title="Select folder to connect")
        if folder:
            self.connected_local_dir = os.path.normpath(os.path.abspath(folder))
            self.connected_dir_label.config(text=f"📁 {os.path.basename(self.connected_local_dir)}", foreground="green")
            # Scan and add all files to queue
            self.scan_and_add_folder_files(self.connected_local_dir)
            messagebox.showinfo("Success", f"Connected to folder: {os.path.basename(self.connected_local_dir)}")

    def refresh_connected_folder(self):
        """Refresh the connected folder - re-scan and update queue"""
        if not self.connected_local_dir:
            messagebox.showwarning("No Folder", "Please connect a folder first")
            return
        
        if not os.path.exists(self.connected_local_dir):
            messagebox.showerror("Error", "Connected folder no longer exists")
            self.connected_local_dir = None
            self.connected_dir_label.config(text="No folder connected", foreground="gray")
            return
        
        # Clear existing queue items from this folder
        normalized_dir = os.path.normpath(os.path.abspath(self.connected_local_dir))
        self.upload_queue = [item for item in self.upload_queue 
                            if not isinstance(item, tuple) or 
                            not os.path.normpath(os.path.abspath(item[0])).startswith(normalized_dir)]
        
        # Re-scan and add files
        self.scan_and_add_folder_files(self.connected_local_dir)
        messagebox.showinfo("Refreshed", "Folder refreshed and queue updated")

    def scan_and_add_folder_files(self, folder_path):
        """Scan a folder and add all files to the queue"""
        normalized_folder = os.path.normpath(os.path.abspath(folder_path))
        existing_paths = [os.path.normpath(os.path.abspath(p[0])) if isinstance(p, tuple) else os.path.normpath(os.path.abspath(p)) for p in self.upload_queue]
        
        count = 0
        for root, dirs, files in os.walk(normalized_folder):
            for file in files:
                file_path = os.path.normpath(os.path.join(root, file))
                if file_path not in existing_paths:
                    # Calculate relative path from the folder root
                    try:
                        relative_path = os.path.relpath(file_path, normalized_folder)
                        # Convert to forward slashes for FTP (Unix-style paths)
                        relative_path = relative_path.replace("\\", "/")
                    except ValueError:
                        # If paths are on different drives (Windows), just use filename
                        relative_path = file
                    self.upload_queue.append((file_path, relative_path))
                    existing_paths.append(file_path)
                    count += 1
        
        self.refresh_queue_list()
        return count

    def start_upload_queue(self):
        """Upload all files in queue"""
        if not self.ftp:
            messagebox.showwarning("Not Connected", "Please connect to an FTP server first")
            return
        
        if len(self.upload_queue) == 0:
            messagebox.showinfo("Empty Queue", "No files in upload queue")
            return
        
        if self.uploading:
            messagebox.showwarning("Upload in Progress", "Already uploading files")
            return
        
        # Start upload in thread to prevent UI freezing
        self.uploading = True
        thread = threading.Thread(target=self.process_upload_queue, daemon=True)
        thread.start()

    def process_upload_queue(self):
        """Process all files in upload queue (runs in separate thread)"""
        # Create a new FTP connection for this thread (FTP is not thread-safe)
        upload_ftp = None
        try:
            # Get connection details from stored current collection
            if not self.ftp or not self.current_collection:
                def show_error():
                    messagebox.showerror("Error", "Not connected to FTP server")
                    self.uploading = False
                self.root.after(0, show_error)
                return
            
            # Create new FTP connection for upload thread
            try:
                upload_ftp = FTP(self.current_collection["host"])
                upload_ftp.login(user=self.current_collection["user"], passwd=self.current_collection["password"])
            except Exception as e:
                def show_conn_error():
                    messagebox.showerror("Connection Error", f"Failed to connect to FTP server: {str(e)}")
                    self.uploading = False
                self.root.after(0, show_conn_error)
                return
            
            # Navigate to current path
            try:
                upload_ftp.cwd(self.current_path)
            except Exception as e:
                # Try to create directory if it doesn't exist, or use root
                try:
                    if self.current_path != "/":
                        # Try to create the path
                        parts = self.current_path.strip("/").split("/")
                        upload_ftp.cwd("/")
                        for part in parts:
                            if part:
                                try:
                                    upload_ftp.cwd(part)
                                except:
                                    upload_ftp.mkd(part)
                                    upload_ftp.cwd(part)
                except:
                    upload_ftp.cwd("/")
            
            # Make a copy of the queue to avoid modification during iteration
            queue_copy = list(self.upload_queue)
            total = len(queue_copy)
            
            if total == 0:
                def show_empty():
                    messagebox.showinfo("Empty Queue", "No files in upload queue")
                    self.uploading = False
                self.root.after(0, show_empty)
                if upload_ftp:
                    try:
                        upload_ftp.quit()
                    except:
                        pass
                return
            
            uploaded = 0
            failed = []
            
            # Initialize progress bar
            def init_progress():
                self.progress.config(maximum=total, value=0)
            self.root.after(0, init_progress)
            
            # Helper function to ensure directory structure exists on FTP
            def ensure_ftp_directory(ftp, dir_path):
                """Create directory structure on FTP if it doesn't exist"""
                if not dir_path or dir_path == ".":
                    return
                
                # Split path into parts
                parts = [p for p in dir_path.split("/") if p]
                
                # Navigate/create each directory
                for part in parts:
                    try:
                        # Try to change to directory
                        ftp.cwd(part)
                    except:
                        # Directory doesn't exist, create it
                        try:
                            ftp.mkd(part)
                            ftp.cwd(part)
                        except Exception as e:
                            # Directory might already exist (race condition) or permission issue
                            # Try to navigate to it anyway
                            try:
                                ftp.cwd(part)
                            except:
                                raise e
            
            # Process each file
            for idx, queue_item in enumerate(queue_copy):
                try:
                    # Handle both tuple format (file_path, relative_path) and old format
                    if isinstance(queue_item, tuple):
                        file_path, relative_path = queue_item
                    else:
                        # Backward compatibility
                        file_path = queue_item
                        relative_path = os.path.basename(file_path)
                    
                    # Normalize file path for Windows
                    file_path = os.path.normpath(file_path)
                    
                    if not os.path.exists(file_path):
                        failed.append((relative_path, "File not found"))
                        # Don't remove from queue - keep it listed so user can fix and re-upload
                        continue
                    
                    filename = os.path.basename(relative_path)
                    current_num = idx + 1
                    
                    # Update status
                    def update_status(num=current_num, fname=relative_path):
                        self.status_label.config(text=f"Uploading {num}/{total}: {fname}")
                    self.root.after(0, update_status)
                    
                    # Get directory path from relative_path (everything except filename)
                    if "/" in relative_path:
                        dir_path = "/".join(relative_path.split("/")[:-1])
                    else:
                        dir_path = ""
                    
                    # Save current FTP directory
                    original_ftp_dir = upload_ftp.pwd()
                    
                    # Create directory structure if needed
                    if dir_path:
                        try:
                            ensure_ftp_directory(upload_ftp, dir_path)
                        except Exception as e:
                            print(f"Warning: Could not create directory structure {dir_path}: {e}")
                    
                    # Upload file
                    with open(file_path, 'rb') as file:
                        upload_ftp.storbinary(f'STOR {filename}', file)
                
                    uploaded += 1
                    
                    # Return to original directory
                    try:
                        upload_ftp.cwd(original_ftp_dir)
                    except:
                        # If we can't return, navigate to current path
                        try:
                            upload_ftp.cwd(self.current_path)
                        except:
                            upload_ftp.cwd("/")
                    
                    # Don't remove from queue - keep files listed for re-upload if changed
                    
                    # Update progress bar
                    def update_progress(val=uploaded):
                        self.progress.config(value=val)
                    self.root.after(0, update_progress)
                    
                    # Refresh queue list
                    self.root.after(0, self.refresh_queue_list)
                    
                except Exception as e:
                    relative_path = queue_item[1] if isinstance(queue_item, tuple) else os.path.basename(queue_item) if queue_item else "unknown"
                    error_msg = str(e)
                    failed.append((relative_path, error_msg))
                    print(f"Upload error for {relative_path}: {error_msg}")  # Debug output
            
            # Close FTP connection
            try:
                upload_ftp.quit()
            except:
                try:
                    upload_ftp.close()
                except:
                    pass
            
            # Reset progress bar and update status
            def finish_upload():
                self.progress.config(value=0)
                self.uploading = False
                self.status_label.config(text=f"✅ Connected | Path: {self.current_path}")
                
                # Show results
                if failed:
                    error_msg = f"Uploaded {uploaded}/{total} files\n\nFailed:\n"
                    for fname, error in failed[:10]:  # Show first 10 errors
                        error_msg += f"• {fname}: {error}\n"
                    if len(failed) > 10:
                        error_msg += f"\n... and {len(failed) - 10} more errors"
                    messagebox.showwarning("Upload Complete with Errors", error_msg)
                else:
                    messagebox.showinfo("Success", f"All {uploaded} files uploaded successfully!")
                
                # Refresh the file view
                self.refresh_view()
            
            self.root.after(0, finish_upload)
            
        except Exception as e:
            # Clean up on error
            if upload_ftp:
                try:
                    upload_ftp.quit()
                except:
                    try:
                        upload_ftp.close()
                    except:
                        pass
            
            def show_error():
                self.progress.config(value=0)
                self.uploading = False
                messagebox.showerror("Upload Error", f"Failed to process upload queue: {str(e)}")
                self.status_label.config(text=f"✅ Connected | Path: {self.current_path}")
            
            self.root.after(0, show_error)

    # Context Menu
    def show_context_menu(self, event):
        item = self.tree.identify_row(event.y)
        if not item or not self.ftp:
            return
        
        self.tree.selection_set(item)
        item_data = self.tree.item(item)
        item_type = item_data['values'][0]
        item_name = item_data['text']
        
        menu = tk.Menu(self.root, tearoff=0)
        
        if item_type == "📁 Folder":
            menu.add_command(label="Open Folder", command=lambda: self.open_folder(item))
            menu.add_separator()
            menu.add_command(label="Download Folder", command=lambda: self.download_folder(item))
            menu.add_separator()
            menu.add_command(label="Rename", command=lambda: self.rename_item(item))
            menu.add_command(label="Delete", command=lambda: self.delete_item(item))
        else:
            open_menu = tk.Menu(menu, tearoff=0)
            for editor_name, editor_path in self.editors:
                open_menu.add_command(
                    label=editor_name, 
                    command=lambda e=editor_path, n=item_name: self.open_with_editor(n, e)
                )
            menu.add_cascade(label="Open with...", menu=open_menu)
            menu.add_separator()
            menu.add_command(label="Download", command=lambda: self.download_file(item))
            menu.add_command(label="Rename", command=lambda: self.rename_item(item))
            menu.add_command(label="Delete", command=lambda: self.delete_item(item))
        
        menu.post(event.x_root, event.y_root)

    def open_with_editor(self, filename, editor_path):
        """Download file and open in specified editor"""
        if not self.ftp:
            return
        
        try:
            temp_dir = tempfile.gettempdir()
            local_path = os.path.join(temp_dir, filename)
            
            with open(local_path, 'wb') as local_file:
                self.ftp.retrbinary(f'RETR {filename}', local_file.write)
            
            system = platform.system()
            if system == "Windows":
                subprocess.Popen([editor_path, local_path])
            else:
                subprocess.Popen(editor_path.split() + [local_path])
            
            response = messagebox.askyesno(
                "File Opened",
                f"File opened in editor.\n\nWhen you're done editing, click 'Yes' to upload changes back to server.\nClick 'No' to discard changes.",
                parent=self.root
            )
            
            if response:
                with open(local_path, 'rb') as local_file:
                    self.ftp.storbinary(f'STOR {filename}', local_file)
                messagebox.showinfo("Success", "File updated on server!")
                self.refresh_view()
            
            try:
                os.remove(local_path)
            except:
                pass
                
        except Exception as e:
            messagebox.showerror("Error", f"Failed to open file: {str(e)}")

    def on_double_click(self, event):
        item = self.tree.selection()
        if not item or not self.ftp:
            return
        self.open_folder(item[0])

    def open_folder(self, item):
        item_data = self.tree.item(item)
        item_type = item_data['values'][0]
        item_name = item_data['text']
        
        if item_type == "📁 Folder":
            new_path = os.path.join(self.current_path, item_name).replace("\\", "/")
            self.navigate_to(new_path)

    # Navigation functions
    def navigate_to(self, path):
        try:
            self.ftp.cwd(path)
            
            if self.history_index < len(self.path_history) - 1:
                self.path_history = self.path_history[:self.history_index + 1]
            
            self.path_history.append(path)
            self.history_index = len(self.path_history) - 1
            
            self.current_path = path
            self.path_entry.delete(0, tk.END)
            self.path_entry.insert(0, self.current_path)
            self.list_files()
        except Exception as e:
            messagebox.showerror("Error", f"Cannot navigate to {path}: {str(e)}")

    def navigate_to_path(self):
        path = self.path_entry.get().strip()
        if path:
            self.navigate_to(path)

    def go_back(self):
        if self.history_index > 0:
            self.history_index -= 1
            path = self.path_history[self.history_index]
            try:
                self.ftp.cwd(path)
                self.current_path = path
                self.path_entry.delete(0, tk.END)
                self.path_entry.insert(0, self.current_path)
                self.list_files()
            except Exception as e:
                messagebox.showerror("Error", str(e))

    def go_forward(self):
        if self.history_index < len(self.path_history) - 1:
            self.history_index += 1
            path = self.path_history[self.history_index]
            try:
                self.ftp.cwd(path)
                self.current_path = path
                self.path_entry.delete(0, tk.END)
                self.path_entry.insert(0, self.current_path)
                self.list_files()
            except Exception as e:
                messagebox.showerror("Error", str(e))

    def go_up(self):
        if self.current_path != "/":
            parent = os.path.dirname(self.current_path)
            if not parent:
                parent = "/"
            self.navigate_to(parent)

    def refresh_view(self):
        if self.ftp:
            self.list_files()

    # FTP Operations
    def load_collections(self):
        # Get collections.json path from exe directory (writable location)
        collections_path = os.path.join(get_exe_directory(), COLLECTION_FILE)
        if os.path.exists(collections_path):
            try:
                with open(collections_path, "r") as f:
                    self.collections = json.load(f)
            except:
                self.collections = []
        else:
            self.collections = []

    def save_collections(self):
        # Save collections.json to exe directory (writable location)
        collections_path = os.path.join(get_exe_directory(), COLLECTION_FILE)
        try:
            with open(collections_path, "w") as f:
                json.dump(self.collections, f, indent=4)
        except Exception as e:
            print(f"Error saving collections: {e}")

    def refresh_collection_list(self):
        # Clear all items
        for item in self.collection_list.get_children():
            self.collection_list.delete(item)
        # Add collections
        for col in self.collections:
            self.collection_list.insert("", "end", text=col["name"])

    def add_collection(self):
        """Open a single dialog to enter all FTP collection details"""
        dialog = tk.Toplevel(self.root)
        dialog.title("New FTP Collection")
        dialog.geometry("400x250")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()
        
        # Center the dialog
        dialog.update_idletasks()
        x = (dialog.winfo_screenwidth() // 2) - (dialog.winfo_width() // 2)
        y = (dialog.winfo_screenheight() // 2) - (dialog.winfo_height() // 2)
        dialog.geometry(f"+{x}+{y}")
        
        # Variables to store input
        result = {"cancelled": True}
        
        # Main frame
        main_frame = ttk.Frame(dialog, padding="20")
        main_frame.pack(fill="both", expand=True)
        
        # Connection Name
        ttk.Label(main_frame, text="Connection Name:").grid(row=0, column=0, sticky="w", pady=5)
        name_entry = ttk.Entry(main_frame, width=30)
        name_entry.grid(row=0, column=1, pady=5, padx=10)
        name_entry.focus()
        
        # FTP Host
        ttk.Label(main_frame, text="FTP Host:").grid(row=1, column=0, sticky="w", pady=5)
        host_entry = ttk.Entry(main_frame, width=30)
        host_entry.grid(row=1, column=1, pady=5, padx=10)
        
        # Username
        ttk.Label(main_frame, text="Username:").grid(row=2, column=0, sticky="w", pady=5)
        user_entry = ttk.Entry(main_frame, width=30)
        user_entry.grid(row=2, column=1, pady=5, padx=10)
        
        # Password
        ttk.Label(main_frame, text="Password:").grid(row=3, column=0, sticky="w", pady=5)
        password_entry = ttk.Entry(main_frame, width=30, show='*')
        password_entry.grid(row=3, column=1, pady=5, padx=10)
        
        # Button frame
        button_frame = ttk.Frame(main_frame)
        button_frame.grid(row=4, column=0, columnspan=2, pady=20)
        
        def on_ok():
            name = name_entry.get().strip()
            host = host_entry.get().strip()
            user = user_entry.get().strip()
            password = password_entry.get().strip()
            
            if not name:
                messagebox.showwarning("Validation Error", "Please enter a connection name.", parent=dialog)
                return
            
            if not host:
                messagebox.showwarning("Validation Error", "Please enter FTP host.", parent=dialog)
                return
            
            if not user:
                messagebox.showwarning("Validation Error", "Please enter username.", parent=dialog)
                return
            
            if not password:
                messagebox.showwarning("Validation Error", "Please enter password.", parent=dialog)
                return
            
            result["cancelled"] = False
            result["name"] = name
            result["host"] = host
            result["user"] = user
            result["password"] = password
            dialog.destroy()
        
        def on_cancel():
            dialog.destroy()
        
        # Buttons
        ttk.Button(button_frame, text="OK", command=on_ok, width=12).pack(side="left", padx=5)
        ttk.Button(button_frame, text="Cancel", command=on_cancel, width=12).pack(side="left", padx=5)
        
        # Bind Enter key to OK button
        dialog.bind('<Return>', lambda e: on_ok())
        dialog.bind('<Escape>', lambda e: on_cancel())
        
        # Wait for dialog to close
        dialog.wait_window()
        
        # Process result
        if not result["cancelled"]:
            self.collections.append({
                "name": result["name"],
                "host": result["host"],
                "user": result["user"],
                "password": result["password"]
            })
            self.save_collections()
            self.refresh_collection_list()

    def delete_collection(self):
        sel = self.collection_list.selection()
        if not sel:
            return
        # Get the selected item's text (collection name)
        selected_item = sel[0]
        collection_name = self.collection_list.item(selected_item, "text")
        
        # Find the collection by name
        idx = None
        for i, col in enumerate(self.collections):
            if col["name"] == collection_name:
                idx = i
                break
        
        if idx is not None:
            confirm = messagebox.askyesno("Delete", f"Delete collection '{collection_name}'?")
        if confirm:
            del self.collections[idx]
            self.save_collections()
            self.refresh_collection_list()

    def connect_selected_collection(self, event=None):
        sel = self.collection_list.selection()
        if not sel:
            return
        # Get the selected item's text (collection name)
        selected_item = sel[0]
        collection_name = self.collection_list.item(selected_item, "text")
        
        # Find the collection by name
        col = None
        for collection in self.collections:
            if collection["name"] == collection_name:
                col = collection
                break
        
        if col:
            try:
                self.ftp = FTP(col["host"])
                self.ftp.login(user=col["user"], passwd=col["password"])
                self.current_collection = col  # Store current connection details
                self.status_label.config(text=f"✅ Connected to {col['name']} ({col['host']})")
                self.navigate_to("/")
            except Exception as e:
                messagebox.showerror("Error", str(e))
                self.current_collection = None

    def list_files(self):
        if not self.ftp:
            return
        
        self.tree.delete(*self.tree.get_children())
        
        try:
            lines = []
            self.ftp.retrlines("LIST", lines.append)
            
            for line in lines:
                parts = line.split(maxsplit=8)
                if len(parts) < 9:
                    continue
                
                name = parts[-1]
                is_dir = line.startswith("d")
                ftype = "📁 Folder" if is_dir else "📄 File"
                
                size = parts[4] if len(parts) > 4 else "-"
                if not is_dir and size.isdigit():
                    size_int = int(size)
                    if size_int > 1024*1024:
                        size = f"{size_int/(1024*1024):.2f} MB"
                    elif size_int > 1024:
                        size = f"{size_int/1024:.2f} KB"
                    else:
                        size = f"{size_int} B"
                else:
                    size = "-"
                
                modified = " ".join(parts[5:8]) if len(parts) >= 8 else "-"
                
                # Use custom icons if available
                if is_dir and 'folder' in self.icons:
                    self.tree.insert("", "end", text=name, values=(ftype, size, modified), 
                                   image=self.icons['folder'])
                elif not is_dir and 'file' in self.icons:
                    self.tree.insert("", "end", text=name, values=(ftype, size, modified),
                                   image=self.icons['file'])
                else:
                    self.tree.insert("", "end", text=name, values=(ftype, size, modified))
            
            self.status_label.config(text=f"✅ Connected | Path: {self.current_path} | Items: {len(lines)}")
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to list files: {str(e)}")

    def create_folder(self):
        if not self.ftp:
            messagebox.showwarning("Not Connected", "Please connect to an FTP server first")
            return
        
        folder_name = simpledialog.askstring("New Folder", "Enter folder name:")
        if folder_name:
            try:
                self.ftp.mkd(folder_name)
                messagebox.showinfo("Success", f"Folder '{folder_name}' created!")
                self.refresh_view()
            except Exception as e:
                messagebox.showerror("Error", f"Failed to create folder: {str(e)}")

    def upload_file(self):
        if not self.ftp:
            messagebox.showwarning("Not Connected", "Please connect to an FTP server first")
            return
        
        file_path = filedialog.askopenfilename(title="Select file to upload")
        if file_path:
            try:
                filename = os.path.basename(file_path)
                with open(file_path, 'rb') as file:
                    self.ftp.storbinary(f'STOR {filename}', file)
                messagebox.showinfo("Success", f"File '{filename}' uploaded!")
                self.refresh_view()
            except Exception as e:
                messagebox.showerror("Error", f"Failed to upload file: {str(e)}")

    def download_file(self, item):
        if not self.ftp:
            return
        
        item_data = self.tree.item(item)
        filename = item_data['text']
        
        save_path = filedialog.asksaveasfilename(
            defaultextension="",
            initialfile=filename,
            title="Save file as"
        )
        
        if save_path:
            try:
                with open(save_path, 'wb') as local_file:
                    self.ftp.retrbinary(f'RETR {filename}', local_file.write)
                messagebox.showinfo("Success", f"File downloaded to {save_path}")
            except Exception as e:
                messagebox.showerror("Error", f"Failed to download: {str(e)}")

    def download_all(self):
        """Download all files in the current directory"""
        if not self.ftp:
            messagebox.showwarning("Not Connected", "Please connect to an FTP server first")
            return
        
        # Ask for destination folder
        dest_folder = filedialog.askdirectory(title="Select folder to save downloads")
        if not dest_folder:
            return
        
        # Start download in a thread to prevent UI freezing
        def download_all_thread():
            try:
                # Get list of all files in current directory
                files = []
                self.ftp.retrlines("LIST", files.append)
                
                file_count = 0
                failed = []
                
                for line in files:
                    parts = line.split(maxsplit=8)
                    if len(parts) < 9:
                        continue
                    
                    name = parts[-1]
                    is_dir = line.startswith("d")
                    
                    if not is_dir:  # Only download files, not directories
                        try:
                            local_path = os.path.join(dest_folder, name)
                            with open(local_path, 'wb') as local_file:
                                self.ftp.retrbinary(f'RETR {name}', local_file.write)
                            file_count += 1
                            # Update status
                            self.root.after(0, self.status_label.config, 
                                          {"text": f"Downloading: {name} ({file_count} files)"})
                        except Exception as e:
                            failed.append((name, str(e)))
                
                # Show results
                def show_results():
                    if failed:
                        error_msg = f"Downloaded {file_count} file(s) to {dest_folder}\n\nFailed:\n"
                        for fname, error in failed[:10]:
                            error_msg += f"• {fname}: {error}\n"
                        if len(failed) > 10:
                            error_msg += f"\n... and {len(failed) - 10} more errors"
                        messagebox.showwarning("Download Complete with Errors", error_msg)
                    else:
                        messagebox.showinfo("Success", f"All {file_count} file(s) downloaded to {dest_folder}")
                    self.status_label.config(text=f"✅ Connected | Path: {self.current_path}")
                
                self.root.after(0, show_results)
                
            except Exception as e:
                def show_error():
                    messagebox.showerror("Error", f"Failed to download files: {str(e)}")
                    self.status_label.config(text=f"✅ Connected | Path: {self.current_path}")
                self.root.after(0, show_error)
        
        # Start download thread
        thread = threading.Thread(target=download_all_thread, daemon=True)
        thread.start()
        self.status_label.config(text="Downloading all files...")

    def download_folder(self, item):
        """Download a folder and all its contents recursively"""
        if not self.ftp:
            return
        
        item_data = self.tree.item(item)
        folder_name = item_data['text']
        
        # Ask for destination folder
        dest_folder = filedialog.askdirectory(title="Select folder to save downloads")
        if not dest_folder:
            return
        
        # Create local folder
        local_folder = os.path.join(dest_folder, folder_name)
        try:
            os.makedirs(local_folder, exist_ok=True)
        except Exception as e:
            messagebox.showerror("Error", f"Failed to create folder: {str(e)}")
            return
        
        # Start download in a thread to prevent UI freezing
        def download_folder_thread():
            try:
                downloaded = 0
                failed = []
                
                # Save current path
                original_path = self.ftp.pwd()
                
                # Navigate to the folder
                try:
                    self.ftp.cwd(folder_name)
                except Exception as e:
                    def show_error():
                        messagebox.showerror("Error", f"Cannot access folder: {folder_name}: {str(e)}")
                        self.status_label.config(text=f"✅ Connected | Path: {self.current_path}")
                    self.root.after(0, show_error)
                    return
                
                # Recursively download
                def download_recursive(ftp, local_path, remote_path=""):
                    nonlocal downloaded, failed
                    
                    try:
                        # Get list of items
                        items = []
                        ftp.retrlines("LIST", items.append)
                        
                        for line in items:
                            parts = line.split(maxsplit=8)
                            if len(parts) < 9:
                                continue
                            
                            name = parts[-1]
                            if name in [".", ".."]:
                                continue
                            
                            is_dir = line.startswith("d")
                            current_remote = os.path.join(remote_path, name).replace("\\", "/") if remote_path else name
                            current_local = os.path.join(local_path, name)
                            
                            if is_dir:
                                # Create directory and recurse
                                try:
                                    os.makedirs(current_local, exist_ok=True)
                                    ftp.cwd(name)
                                    download_recursive(ftp, current_local, current_remote)
                                    ftp.cwd("..")
                                except Exception as e:
                                    failed.append((current_remote, f"Folder error: {str(e)}"))
                            else:
                                # Download file
                                try:
                                    with open(current_local, 'wb') as local_file:
                                        ftp.retrbinary(f'RETR {name}', local_file.write)
                                    downloaded += 1
                                    # Update status
                                    self.root.after(0, self.status_label.config, 
                                                  {"text": f"Downloading: {current_remote} ({downloaded} files)"})
                                except Exception as e:
                                    failed.append((current_remote, str(e)))
                    
                    except Exception as e:
                        failed.append((remote_path or "root", f"Error: {str(e)}"))
                
                # Download recursively
                download_recursive(self.ftp, local_folder, folder_name)
                
                # Return to original path
                try:
                    self.ftp.cwd(original_path)
                except:
                    pass
                
                # Show results
                def show_results():
                    if failed:
                        error_msg = f"Downloaded {downloaded} file(s) to {local_folder}\n\nFailed:\n"
                        for fname, error in failed[:10]:
                            error_msg += f"• {fname}: {error}\n"
                        if len(failed) > 10:
                            error_msg += f"\n... and {len(failed) - 10} more errors"
                        messagebox.showwarning("Download Complete with Errors", error_msg)
                    else:
                        messagebox.showinfo("Success", f"Downloaded {downloaded} file(s) to {local_folder}")
                    self.status_label.config(text=f"✅ Connected | Path: {self.current_path}")
                
                self.root.after(0, show_results)
                
            except Exception as e:
                self.root.after(0, messagebox.showerror, "Error", f"Failed to download folder: {str(e)}")
                self.root.after(0, self.status_label.config, 
                               {"text": f"✅ Connected | Path: {self.current_path}"})
        
        # Start download thread
        thread = threading.Thread(target=download_folder_thread, daemon=True)
        thread.start()
        self.status_label.config(text=f"Downloading folder: {folder_name}...")

    def rename_item(self, item):
        if not self.ftp:
            return
        
        item_data = self.tree.item(item)
        old_name = item_data['text']
        
        new_name = simpledialog.askstring("Rename", f"Rename '{old_name}' to:", initialvalue=old_name)
        if new_name and new_name != old_name:
            try:
                self.ftp.rename(old_name, new_name)
                messagebox.showinfo("Success", f"Renamed to '{new_name}'")
                self.refresh_view()
            except Exception as e:
                messagebox.showerror("Error", f"Failed to rename: {str(e)}")

    def delete_item(self, item):
        if not self.ftp:
            return
        
        item_data = self.tree.item(item)
        item_name = item_data['text']
        item_type = item_data['values'][0]
        
        confirm = messagebox.askyesno("Confirm Delete", f"Delete '{item_name}'?")
        if confirm:
            try:
                if item_type == "📁 Folder":
                    self.ftp.rmd(item_name)
                else:
                    self.ftp.delete(item_name)
                messagebox.showinfo("Success", f"'{item_name}' deleted")
                self.refresh_view()
            except Exception as e:
                messagebox.showerror("Error", f"Failed to delete: {str(e)}")

    def disconnect(self):
        if self.ftp:
            try:
                self.ftp.quit()
            except:
                pass
            self.ftp = None
            self.current_collection = None
            self.tree.delete(*self.tree.get_children())
            self.path_entry.delete(0, tk.END)
            self.current_path = "/"
            self.path_history = []
            self.history_index = -1
            self.status_label.config(text="❌ Disconnected")
            messagebox.showinfo("Disconnected", "FTP disconnected successfully")

    def show_about(self):
        """Display About dialog"""
        about_window = tk.Toplevel(self.root)
        about_window.title("About FTP Explorer")
        about_window.geometry("600x800")
        about_window.resizable(False, False)
        about_window.transient(self.root)
        about_window.grab_set()
        
        # Center the window
        about_window.update_idletasks()
        x = (about_window.winfo_screenwidth() // 2) - (about_window.winfo_width() // 2)
        y = (about_window.winfo_screenheight() // 2) - (about_window.winfo_height() // 2)
        about_window.geometry(f"+{x}+{y}")
        
        # Main frame
        main_frame = ttk.Frame(about_window, padding="30")
        main_frame.pack(fill="both", expand=True)
        
        # Title
        title_label = ttk.Label(main_frame, text="FTP Explorer - Enhanced Edition", 
                               font=("Arial", 16, "bold"))
        title_label.pack(pady=(0, 20))
        
        # Description
        desc_text = """A powerful and user-friendly FTP client application 
that allows you to easily manage your FTP server files.

Features:
• Browse FTP servers with an intuitive interface
• Upload and download files and folders
• Manage multiple FTP connections
• Batch upload with queue system
• Edit files directly on the server
• Create, rename, and delete files/folders
• Preserve folder structure when uploading"""
        
        desc_label = ttk.Label(main_frame, text=desc_text, justify="left")
        desc_label.pack(pady=10, padx=20)
        
        # Separator
        separator = ttk.Separator(main_frame, orient="horizontal")
        separator.pack(fill="x", pady=20)
        
        # Developer info
        dev_frame = ttk.Frame(main_frame)
        dev_frame.pack(pady=10)
        
        ttk.Label(dev_frame, text="Developed by:", font=("Arial", 10, "bold")).pack()
        ttk.Label(dev_frame, text="Anirban Kundu (Mr. Pass)", font=("Arial", 11)).pack(pady=5)
        
        # GitHub link
        github_frame = ttk.Frame(main_frame)
        github_frame.pack(pady=10)
        
        ttk.Label(github_frame, text="GitHub:", font=("Arial", 10, "bold")).pack()
        
        # Create a clickable link (using a button styled as a link)
        def open_github():
            webbrowser.open("https://github.com/techanirbankundu")
        
        github_link = ttk.Button(github_frame, text="https://github.com/techanirbankundu", 
                                 command=open_github, cursor="hand2")
        github_link.pack(pady=5)
        
        # Version/Copyright
        version_label = ttk.Label(main_frame, text="Version 1.0", font=("Arial", 9))
        version_label.pack(pady=(20, 5))
        
        copyright_label = ttk.Label(main_frame, text="© 2025 All rights reserved", 
                                    font=("Arial", 8))
        copyright_label.pack()
        
        # Close button
        button_frame = ttk.Frame(main_frame)
        button_frame.pack(pady=20)
        
        ttk.Button(button_frame, text="Close", command=about_window.destroy, width=15).pack()

if __name__ == "__main__":
    root = tk.Tk()
    app = FTPExplorer(root)
    root.mainloop()