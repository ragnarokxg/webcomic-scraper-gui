
If you're looking to run the script, the correct command format is:

```
python img_scraper.py URL [options]
```

For example, to scrape a comic site:
```
python img_scraper.py https://dilbert.com --out dilbert --max-pages 200 --max-depth 5 --comic-mode
```

Available options:
- `--out DIRECTORY`: Output folder (default: "images")
- `--max-pages NUMBER`: Maximum pages to fetch (default: 100)
- `--max-depth NUMBER`: Maximum crawl depth (default: 2)
- `--offsite`: Allow leaving the start domain
- `--workers NUMBER`: Concurrent image downloads (default: 8)
- `--comic-mode`: Optimize for comic websites
- `--stop-at-non-comic`: Stop when non-comic images are detected (prevents downloading thumbnails)
- `--page-pattern PATTERN`: Custom regex pattern to identify comic page images
- `--include-covers`: Include cover images in the download (excluded by default for comic sites)

## Special Features

### Automatic Comic Page Detection

The script can now detect when it has reached the end of actual comic pages and stop downloading thumbnails, UI elements, and other non-comic images. This is particularly useful for sites like readcomicsonline.ru where the scraper might otherwise continue downloading non-comic images after the last page.

For comic websites, this feature is enabled by default. You can disable it with `--no-stop-at-non-comic` if needed.

### Site-Specific Optimizations

The script includes special optimizations for certain comic websites:

- **readcomicsonline.ru**:
  - Automatically uses a pattern to identify comic pages
  - Enables the stop-at-non-comic feature by default
  - Detects "last page" pop-ups that appear at the end of comics
  - Recognizes URL patterns specific to this site (like hash fragments)
  - Adjusts crawling parameters for better chapter navigation
  - Excludes cover images by default (use `--include-covers` to include them)

### Example for readcomicsonline.ru

```
python img_scraper.py https://readcomicsonline.ru/comic/captain-planet-2025/1/1 --out captain-planet
```

The script will automatically detect the site, enable the appropriate optimizations, and stop after downloading the actual comic pages.

### End-of-Comic Detection

For sites like readcomicsonline.ru, the script now has multiple ways to detect when it has reached the end of a comic:

1. **Last Page Pop-up Detection**: Identifies pop-up messages that appear when you reach the last page
2. **URL Pattern Analysis**: Recognizes URL patterns that indicate the last page (like empty hash fragments)
3. **Navigation Element Analysis**: Detects when "next" buttons are disabled or missing
4. **Non-Comic Image Detection**: Stops when it encounters several consecutive non-comic images

This multi-layered approach ensures the scraper stops at the appropriate point, preventing it from downloading thumbnails and UI elements after the last comic page.

### Cover Image Filtering

For comic sites like readcomicsonline.ru, the script now excludes cover images by default. These are typically thumbnail images used for navigation or display in comic lists, not actual comic pages.

Cover images are identified by:
- Filename patterns like "cover_250x350_1.jpg"
- URL patterns containing "cover" followed by dimensions

If you want to include cover images in your download, use the `--include-covers` option:
```
python img_scraper.py https://readcomicsonline.ru/comic/example/1/1 --out example --include-covers
```

## Graphical User Interface (GUI)

The project now includes a graphical user interface for easier use. There are two versions of the GUI:

1. **Standard GUI** (`gui.py`): Basic interface with all essential features
2. **Optimized GUI** (`gui_optimized.py`): Enhanced version with additional features like checkpointing, resumable downloads, and memory optimization

### Running the GUI

To run the standard GUI:
```
python gui.py
```

To run the optimized GUI:
```
python gui_optimized.py
```

### GUI Features

- Input field for the target URL
- Output folder selection with browse button
- Progress tracking with status updates
- Advanced options panel (toggle with checkbox)
- Log output with auto-scroll option
- Clean Up tool to organize downloaded files

## App Icon

The application now includes a custom app icon. The icon is generated using the `generate_icon.py` script, which creates icons in various sizes in the `icons` directory.

### Regenerating the Icon

If you want to modify or regenerate the icon, you can run:

```bash
python generate_icon.py
```

This will recreate all icon files in the `icons` directory.

## Building the Application

### Building with PyInstaller

The application can be built into a standalone executable using PyInstaller. The spec files have been updated to include the app icon.

#### Building the Standard Version

```bash
pyinstaller gui.spec
```

This will create a `dist/gui` directory containing the executable.

#### Building the Optimized Version

```bash
pyinstaller gui_optimized.spec
```

This will create a `dist/webcomic_scraper` directory containing the executable.

### Custom Build Options

If you want to build with custom options, you can use:

```bash
pyinstaller --onefile --windowed --icon=icons/app_icon.ico gui.py
```

or

```bash
pyinstaller --onefile --windowed --icon=icons/app_icon.ico gui_optimized.py
```