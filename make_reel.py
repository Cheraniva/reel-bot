import os, sys, glob, shutil, subprocess, datetime
from PIL import Image, ImageDraw

SRC = sys.argv[1] if len(sys.argv) > 1 else "snippet.png"
ICON = sys.argv[2] if len(sys.argv) > 2 else None   # optional, auto-detected if missing

OUT_DIR = "output"
os.makedirs(OUT_DIR, exist_ok=True)
FRAME = os.path.join(OUT_DIR, "frame.png")
OUT = os.path.join(OUT_DIR, "reel.mp4")                                  # latest reel
ARCHIVE = os.path.join(OUT_DIR, f"reel_{datetime.date.today()}.mp4")     # dated copy

W, H = 1080, 1920
BG = (24, 24, 27)
SNIP_W = 940          # width of the code image on the canvas
ICON_SIZE = 200       # icon diameter
ICON_GAP = 300        # distance from the icon's top to the code box


def find_icon():
    """Use the given icon, else the first png/jpg/jpeg/webp in assets/."""
    if ICON and os.path.exists(ICON):
        return ICON
    for ext in ("png", "jpg", "jpeg", "webp"):
        found = glob.glob(os.path.join("assets", f"*.{ext}"))
        if found:
            return found[0]
    return None


def circle_icon(path, size):
    """Center-crop to a square and cut into a circle (works for JPEG too)."""
    im = Image.open(path).convert("RGBA")
    s = min(im.size)
    left, top = (im.width - s) // 2, (im.height - s) // 2
    im = im.crop((left, top, left + s, top + s)).resize((size, size), Image.LANCZOS)
    m = Image.new("L", (size, size), 0)
    ImageDraw.Draw(m).ellipse((0, 0, size - 1, size - 1), fill=255)
    im.putalpha(m)
    return im


# ---- build the 1080x1920 frame ----
snip = Image.open(SRC).convert("RGB")
scale = SNIP_W / snip.width
snip = snip.resize((SNIP_W, int(snip.height * scale)), Image.LANCZOS)

mask = Image.new("L", snip.size, 0)
ImageDraw.Draw(mask).rounded_rectangle((0, 0, *snip.size), radius=36, fill=255)

canvas = Image.new("RGB", (W, H), BG)
y = (H - snip.height) // 2 + 60
canvas.paste(snip, ((W - snip.width) // 2, y), mask)

icon_path = find_icon()
if icon_path:
    print("Using icon:", icon_path)
    icon = circle_icon(icon_path, ICON_SIZE)
    canvas.paste(icon, ((W - ICON_SIZE) // 2, y - ICON_GAP), icon)
else:
    print("No icon found in assets, using placeholder badge")
    d = ImageDraw.Draw(canvas)
    cx, cy = W // 2, y - ICON_GAP + ICON_SIZE // 2
    d.ellipse((cx - 100, cy - 100, cx + 100, cy + 100), fill=(55, 118, 171))
    d.text((cx - 55, cy - 30), "</>", fill="white", font_size=64)

canvas.save(FRAME)

# ---- 5-second still video: no zoom, no transitions ----
vf = "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"
subprocess.run([
    "ffmpeg", "-y", "-loglevel", "error",
    "-loop", "1", "-framerate", "30", "-i", FRAME,
    "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
    "-vf", vf, "-t", "5", "-r", "30",
    "-c:v", "libx264", "-preset", "slow", "-tune", "stillimage",
    "-crf", "12", "-profile:v", "high", "-level", "4.2",
    "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
    "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
    "-movflags", "+faststart", "-shortest", OUT
], check=True)

shutil.copyfile(OUT, ARCHIVE)     # keep a dated copy of each day's reel
print("done ->", OUT)