"""MusicSync's icon (a white note on a rounded teal square), drawn with Pillow.

Used for the system tray icon, and by packaging/make_icon.py to make the
program's .ico file, so both always look the same.
"""
from PIL import Image, ImageDraw

TEAL = (13, 107, 99, 255)
WHITE = (255, 255, 255, 255)


def draw_icon(size: int = 64) -> Image.Image:
    """The icon at size x size pixels. Drawn 4x larger and scaled down, for smooth edges."""
    big = size * 4
    s = big / 64                      # the shapes are laid out on a 64 x 64 grid
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((2 * s, 2 * s, big - 3 * s, big - 3 * s), radius=14 * s, fill=TEAL)
    d.ellipse((14 * s, 37 * s, 32 * s, 53 * s), fill=WHITE)                       # note head
    d.rectangle((28 * s, 12 * s, 32 * s, 46 * s), fill=WHITE)                     # stem
    d.polygon([(32 * s, 12 * s), (48 * s, 17 * s), (48 * s, 25 * s), (32 * s, 20 * s)], fill=WHITE)  # flag
    return img.resize((size, size), Image.LANCZOS)
