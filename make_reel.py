import os, sys, glob, shutil, subprocess, datetime, wave, math, struct, tempfile
from PIL import Image, ImageDraw


SRC = sys.argv[1] if len(sys.argv) > 1 else "snippet.png"
ICON = sys.argv[2] if len(sys.argv) > 2 else None   # optional, auto-detected if missing


OUT_DIR = "output"
os.makedirs(OUT_DIR, exist_ok=True)
FRAME = os.path.join(OUT_DIR, "frame.png")
OUT = os.path.join(OUT_DIR, "reel.mp4")                                  # latest reel
ARCHIVE = os.path.join(OUT_DIR, f"reel_{datetime.date.today()}.mp4")     # dated copy


# ---- layout settings ----
W, H = 1080, 1920
BG = (0, 0, 0)
SNIP_W = 940          # width of the code image on the canvas
CARD_RADIUS = 36      # rounded corner size of the code card
ICON_SIZE = 200       # icon diameter
ICON_GAP = 300        # distance from the icon's top to the code box


# ---- border settings ----
BORDER_COLOR = (75, 139, 190)   # blue; try (255, 255, 255) white or (255, 212, 59) yellow
CARD_BORDER_W = 4               # code card outline thickness (0 = no outline)
RING_W = 6                      # logo ring thickness (0 = no ring)
RING_GAP = 8                    # black gap between the logo and its ring


# ---- sound settings (tune these by ear) ----
DUR = 5               # video length in seconds
TICK_VOL = 0.55       # ticking loudness (0 to 1)
DING_VOL = 0.6        # ding loudness
MUSIC_VOL = 0.35      # background music, kept low so the ticks stay clear
DING_AT = 4.2         # when the ding plays (seconds)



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



def ring_layer(size, gap, width, color, ss=4):
    """Smooth circular ring around an icon of `size`, with a transparent gap inside."""
    total = size + 2 * (gap + width)
    t = total * ss
    layer = Image.new("RGBA", (t, t), color + (0,))
    d = ImageDraw.Draw(layer)
    d.ellipse((0, 0, t - 1, t - 1), fill=color + (255,))
    inner = width * ss
    d.ellipse((inner, inner, t - 1 - inner, t - 1 - inner), fill=color + (0,))
    return layer.resize((total, total), Image.LANCZOS)



def card_border_layer(w, h, radius, bw, color, ss=4):
    """Smooth rounded outline that sits just outside a w x h card."""
    tw, th = (w + 2 * bw) * ss, (h + 2 * bw) * ss
    layer = Image.new("RGBA", (tw, th), color + (0,))
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle((0, 0, tw - 1, th - 1), radius=(radius + bw) * ss, fill=color + (255,))
    d.rounded_rectangle((bw * ss, bw * ss, (bw + w) * ss - 1, (bw + h) * ss - 1),
                        radius=radius * ss, fill=color + (0,))
    return layer.resize((w + 2 * bw, h + 2 * bw), Image.LANCZOS)



def make_countdown_wav(path, sr=44100):
    """Tick-tock every 0.5 s, then a bell 'ding' at DING_AT seconds."""
    total = int(DUR * sr)
    buf = [0.0] * total


    def add(start_s, length_s, fn):
        s0 = int(start_s * sr)
        for n in range(int(length_s * sr)):
            if s0 + n < total:
                buf[s0 + n] += fn(n / sr)


    for i in range(8):                          # ticks at 0.0, 0.5 ... 3.5 s
        freq = 1500 if i % 2 == 0 else 1000     # tick, then a lower tock
        add(i * 0.5, 0.05,
            lambda t, f=freq: TICK_VOL * math.exp(-t / 0.008) * math.sin(2 * math.pi * f * t))


    add(DING_AT, 0.8,                           # bell: a note plus an octave above
        lambda t: DING_VOL * math.exp(-t / 0.22) *
        (math.sin(2 * math.pi * 1318.5 * t) + 0.5 * math.sin(2 * math.pi * 2637 * t)) / 1.5)


    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(b"".join(
            struct.pack("<h", int(max(-1.0, min(1.0, v)) * 32767)) for v in buf))



# ---- build the 1080x1920 frame ----
snip = Image.open(SRC).convert("RGB")
scale = SNIP_W / snip.width
snip = snip.resize((SNIP_W, int(snip.height * scale)), Image.LANCZOS)


mask = Image.new("L", snip.size, 0)
ImageDraw.Draw(mask).rounded_rectangle((0, 0, *snip.size), radius=CARD_RADIUS, fill=255)


canvas = Image.new("RGB", (W, H), BG)
x = (W - snip.width) // 2
y = (H - snip.height) // 2 + 60


# card outline first, then the card on top of it
if CARD_BORDER_W > 0:
    border = card_border_layer(snip.width, snip.height, CARD_RADIUS,
                               CARD_BORDER_W, BORDER_COLOR)
    canvas.paste(border, (x - CARD_BORDER_W, y - CARD_BORDER_W), border)
canvas.paste(snip, (x, y), mask)


icon_path = find_icon()
icon_top = y - ICON_GAP
if icon_path:
    print("Using icon:", icon_path)
    icon = circle_icon(icon_path, ICON_SIZE)
    canvas.paste(icon, ((W - ICON_SIZE) // 2, icon_top), icon)
    if RING_W > 0:
        ring = ring_layer(ICON_SIZE, RING_GAP, RING_W, BORDER_COLOR)
        off = RING_GAP + RING_W
        canvas.paste(ring, ((W - ICON_SIZE) // 2 - off, icon_top - off), ring)
else:
    print("No icon found in assets, using placeholder badge")
    d = ImageDraw.Draw(canvas)
    cx, cy = W // 2, icon_top + ICON_SIZE // 2
    d.ellipse((cx - 100, cy - 100, cx + 100, cy + 100), fill=(55, 118, 171))
    d.text((cx - 55, cy - 30), "</>", fill="white", font_size=64)


canvas.save(FRAME)


# ---- sound: countdown + (optional) music ----
sfx = os.path.join(tempfile.gettempdir(), "countdown_sfx.wav")
make_countdown_wav(sfx)


tracks = sorted(glob.glob(os.path.join("assets", "music", "*.mp3")))
music = tracks[datetime.date.today().toordinal() % len(tracks)] if tracks else None
print("Music:", music or "none (countdown sound only)")


VIDEO_FILTER = "[0:v]scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[v]"


cmd = ["ffmpeg", "-y", "-loglevel", "error",
       "-loop", "1", "-framerate", "30", "-i", FRAME]


if music:
    cmd += ["-stream_loop", "-1", "-i", music, "-i", sfx]
    fc = (
        VIDEO_FILTER + ";"
        f"[1:a]volume={MUSIC_VOL},afade=t=in:d=0.3,afade=t=out:st={DING_AT}:d=0.8[m];"
        "[m][2:a]amix=inputs=2:duration=longest:dropout_transition=0,volume=2,"
        "alimiter=limit=0.95[a]"
    )
else:
    cmd += ["-i", sfx]
    fc = VIDEO_FILTER + ";[1:a]anull[a]"


cmd += ["-filter_complex", fc,
        "-map", "[v]", "-map", "[a]",
        "-t", str(DUR), "-r", "30",
        "-c:v", "libx264", "-preset", "slow", "-tune", "stillimage",
        "-crf", "12", "-profile:v", "high", "-level", "4.2",
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
        "-movflags", "+faststart", OUT]


subprocess.run(cmd, check=True)


shutil.copyfile(OUT, ARCHIVE)     # keep a dated copy of each day's reel
print("done ->", OUT)