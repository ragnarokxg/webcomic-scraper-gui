#!/usr/bin/env python3
"""
Generate an app icon for the Webcomic Scraper application.
This script creates a simple icon representing a comic page with a download symbol.
"""

from PIL import Image, ImageDraw, ImageFont
import os

def generate_icon(output_path="app_icon.png", size=512):
    """
    Generate an app icon for the Webcomic Scraper.
    
    Args:
        output_path: Path to save the icon
        size: Size of the icon in pixels (square)
    """
    # Create a blank image with transparent background
    icon = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(icon)
    
    # Define colors
    primary_color = (65, 105, 225)  # Royal Blue
    secondary_color = (255, 255, 255)  # White
    accent_color = (255, 69, 0)  # Red-Orange
    
    # Draw a comic page (rounded rectangle)
    page_margin = int(size * 0.1)
    page_width = size - (2 * page_margin)
    page_height = size - (2 * page_margin)
    
    # Draw the comic page background
    draw.rounded_rectangle(
        [page_margin, page_margin, page_margin + page_width, page_margin + page_height],
        radius=int(size * 0.05),
        fill=secondary_color,
        outline=primary_color,
        width=int(size * 0.02)
    )
    
    # Draw comic page lines (representing text/panels)
    line_spacing = int(page_height / 6)
    line_start = page_margin + int(size * 0.1)
    line_end = page_margin + page_width - int(size * 0.1)
    line_y = page_margin + int(size * 0.2)
    
    for i in range(3):
        draw.line(
            [line_start, line_y, line_end, line_y],
            fill=primary_color,
            width=int(size * 0.01)
        )
        line_y += line_spacing
    
    # Draw a download arrow
    arrow_width = int(size * 0.3)
    arrow_height = int(size * 0.3)
    arrow_x = (size - arrow_width) // 2
    arrow_y = (size - arrow_height) // 2 + int(size * 0.1)
    
    # Arrow stem
    stem_width = int(arrow_width * 0.2)
    draw.rectangle(
        [arrow_x + (arrow_width - stem_width) // 2, 
         arrow_y, 
         arrow_x + (arrow_width - stem_width) // 2 + stem_width, 
         arrow_y + arrow_height - int(arrow_height * 0.4)],
        fill=accent_color
    )
    
    # Arrow head
    arrow_head_points = [
        (arrow_x, arrow_y + arrow_height - int(arrow_height * 0.4)),  # Left point
        (arrow_x + arrow_width, arrow_y + arrow_height - int(arrow_height * 0.4)),  # Right point
        (arrow_x + arrow_width // 2, arrow_y + arrow_height)  # Bottom point
    ]
    draw.polygon(arrow_head_points, fill=accent_color)
    
    # Save the icon in PNG format
    os.makedirs(os.path.dirname(output_path) if os.path.dirname(output_path) else '.', exist_ok=True)
    icon.save(output_path, "PNG")
    
    # Create ICO version for Windows
    ico_path = os.path.splitext(output_path)[0] + ".ico"
    icon.save(ico_path, format="ICO", sizes=[(size, size)])
    
    print(f"Icon generated and saved to {output_path} and {ico_path}")
    return output_path, ico_path

def main():
    # Create icons directory if it doesn't exist
    icons_dir = "icons"
    os.makedirs(icons_dir, exist_ok=True)
    
    # Generate icons in different sizes
    sizes = [16, 32, 48, 64, 128, 256, 512]
    icon_paths = []
    
    for size in sizes:
        output_path = os.path.join(icons_dir, f"app_icon_{size}.png")
        icon_paths.append(generate_icon(output_path, size)[0])
    
    # Generate a multi-size ICO file for Windows
    try:
        from PIL import Image
        images = [Image.open(path) for path in icon_paths]
        images[0].save(
            os.path.join(icons_dir, "app_icon.ico"),
            format="ICO",
            sizes=[(size, size) for size in sizes]
        )
        print(f"Multi-size ICO file created at {os.path.join(icons_dir, 'app_icon.ico')}")
    except Exception as e:
        print(f"Error creating multi-size ICO file: {e}")
    
    print("\nIcon generation complete!")
    print("You can use these icons in your application by:")
    print("1. For Windows: Use the .ico file with pyinstaller's --icon option")
    print("2. For cross-platform: Use the PNG files with tkinter's iconphoto method")
    print("\nExample for tkinter:")
    print("    root = tk.Tk()")
    print("    icon = tk.PhotoImage(file='icons/app_icon_64.png')")
    print("    root.iconphoto(True, icon)")

if __name__ == "__main__":
    main()