"""NOVA's one app icon is the supplied rose, resources/nova.svg (transparent background, untouched).
The PNG icons are that rose brightened, with a soft red glow, so it stays visible at dock/tray size on dark panels.
No backing tile. Writes resources/icons/*.png and web/public/nova-icon.png.
Run after replacing resources/nova.svg:   python3 tools/make_app_icon.py     (needs: pip install cairosvg, and ImageMagick)"""
import subprocess
import tempfile
from pathlib import Path

import cairosvg

ROOT = Path(__file__).resolve().parent.parent
SRC, OUT = ROOT / "resources" / "nova.svg", ROOT / "resources" / "icons"
OUT.mkdir(exist_ok=True)


def magick(*args):
    subprocess.run(["magick", *map(str, args)], check=True)


with tempfile.TemporaryDirectory() as tmp:
    raw, bright, full = (Path(tmp) / n for n in ("raw.png", "bright.png", "full.png"))
    cairosvg.svg2png(url=str(SRC), write_to=str(raw), output_width=1024, output_height=1024)
    magick(raw, "-modulate", "170,150", "-level", "0%,70%", bright)
    magick(bright, "(", "+clone", "-channel", "A", "-blur", "0x14", "-level", "0,40%", "+channel", "-fill", "#ff5a6e", "-colorize", "100",
           "-channel", "A", "-evaluate", "multiply", "0.9", "+channel", ")", "+swap", "-background", "none", "-layers", "merge", "+repage", full)
    for n in (16, 22, 24, 32, 48, 64, 128, 256, 512):
        magick(full, "-filter", "Lanczos", "-resize", f"{n}x{n}", OUT / f"{n}.png")
    magick(full, "-filter", "Lanczos", "-resize", "256x256", ROOT / "web" / "public" / "nova-icon.png")
print("wrote resources/icons/*.png and web/public/nova-icon.png")
