import os, sys, glob, shutil, subprocess, datetime, wave, math, struct, tempfile, json, random
from PIL import Image, ImageDraw


SRC = sys.argv[1] if len(sys.argv) > 1 else "snippet.png"
ICON = sys.argv[2] if len(sys.argv) > 2 else None   # optional, auto-detected if missing


OUT_DIR = "output"
os.makedirs(OUT_DIR, exist_ok=True)
FRAME = os.path.join(OUT_DIR, "frame.png")
TODAY = datetime.date.today()
OUT_SFX = os.path.join(OUT_DIR, "reel.mp4")            # countdown sounds only (Instagram audio goes on top)
OUT_MUSIC = os.path.join(OUT_DIR, "reel_music.mp4")    # countdown + local music (fallback)
ARCHIVE_SFX = os.path.join(OUT_DIR, f"reel_{TODAY}.mp4")
ARCHIVE_MUSIC = os.path.join(OUT_DIR, f"reel_{TODAY}_music.mp4")
PICK_FILE = "music_pick.json"                          # tells post_reel.py which local track was used


# ---- layout settings ----
W, H = 1080, 1920
BG = (0, 0, 0)
SNIP_W = 940
CARD_RADIUS = 36
ICON_SIZE = 200
ICON_GAP = 300


# ---- border settings ----
BORDER_COLOR = (75, 139, 190)
CARD_BORDER_W = 4
RING_W = 6
RING_GAP = 8


# ---- sound settings ----
DUR = 5
TICK_VOL = 0.55
DING_VOL = 0.6
DING_AT = 4.2


# ---- local music settings (fallback) ----
MUSIC_DIR = os.path.join("assets", "music")   # mp3s here; subfolders = moods
HISTORY_FILE = "music_history.json"
MUSIC_VOL = 0.22
SFX_VOL = 1.0
FADE_IN = 0.4
FADE_OUT = 1.0
NORMALIZE = True
NORM_LUFS = -14
AUDIO_EXT = (".mp3", ".m4a", ".wav", ".ogg")



def find_icon():
    if ICON and os.path.exists(ICON):
        return ICON
    for ext in ("png", "jpg", "jpeg", "webp"):
        found = glob.glob(os.path.join("assets", f"*.{ext}"))
        if found:
            return found[0]
    return None



def circle_icon(path, size):
    im = Image.open(path).convert("RGBA")
    s = min(im.size)
    left, top = (im.width - s) // 2, (im.height - s) // 2
    im = im.crop((left, top, left + s, top + s)).resize((size, size), Image.LANCZOS)
    m = Image.new("L", (size, size), 0)
    ImageDraw.Draw(m).ellipse((0, 0, size - 1, size - 1), fill=255)
    im.putalpha(m)
    return im



def ring_layer(size, gap, width, color, ss=4):
    total = size + 2 * (gap + width)
    t = total * ss
    layer = Image.new("RGBA", (t, t), color + (0,))
    d = ImageDraw.Draw(layer)
    d.ellipse((0, 0, t - 1, t - 1), fill=color + (255,))
    inner = width * ss
    d.ellipse((inner, inner, t - 1 - inner, t - 1 - inner), fill=color + (0,))
    return layer.resize((total, total), Image.LANCZOS)



def card_border_layer(w, h, radius, bw, color, ss=4):
    tw, th = (w + 2 * bw) * ss, (h + 2 * bw) * ss
    layer = Image.new("RGBA", (tw, th), color + (0,))
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle((0, 0, tw - 1, th - 1), radius=(radius + bw) * ss, fill=color + (255,))
    d.rounded_rectangle((bw * ss, bw * ss, (bw + w) * ss - 1, (bw + h) * ss - 1),
                        radius=radius * ss, fill=color + (0,))
    return layer.resize((w + 2 * bw, h + 2 * bw), Image.LANCZOS)



def make_countdown_wav(path, sr=44100):
    total = int(DUR * sr)
    buf = [0.0] * total

    def add(start_s, length_s, fn):
        s0 = int(start_s * sr)
        for n in range(int(length_s * sr)):
            if s0 + n < total:
                buf[s0 + n] += fn(n / sr)

    for i in range(8):
        freq = 1500 if i % 2 == 0 else 1000
        add(i * 0.5, 0.05,
            lambda t, f=freq: TICK_VOL * math.exp(-t / 0.008) * math.sin(2 * math.pi * f * t))

    add(DING_AT, 0.8,
        lambda t: DING_VOL * math.exp(-t / 0.22) *
        (math.sin(2 * math.pi * 1318.5 * t) + 0.5 * math.sin(2 * math.pi * 2637 * t)) / 1.5)

    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(b"".join(
            struct.pack("<h", int(max(-1.0, min(1.0, v)) * 32767)) for v in buf))



# ---------- local music library (fallback) ----------
def list_tracks():
    found = {}
    for root, _, files in os.walk(MUSIC_DIR):
        for f in files:
            if f.lower().endswith(AUDIO_EXT):
                full = os.path.join(root, f)
                tid = os.path.relpath(full, MUSIC_DIR).replace(os.sep, "/")
                mood = tid.split("/")[0].lower() if "/" in tid else ""
                found[tid] = mood
    return found



def load_history():
    try:
        h = json.load(open(HISTORY_FILE, encoding="utf-8"))
    except Exception:
        h = {}
    h.setdefault("cycle", [])
    h.setdefault("log", [])
    return h



def wanted_mood():
    mood = os.environ.get("MUSIC_MOOD")
    if not mood:
        try:
            mood = json.load(open("today.json", encoding="utf-8-sig")).get("mood")
        except Exception:
            mood = None
    return mood.strip().lower() if mood else None



def pick_music():
    """Returns (track id or None, mood label). Does NOT save history; post_reel.py does that."""
    tracks = list_tracks()
    hist = load_history()
    if not tracks:
        return None, ""

    cycle = [t for t in hist["cycle"] if t in tracks]

    mood = wanted_mood()
    pool = list(tracks)
    if mood:
        pool = [t for t, m in tracks.items() if m in (mood, "")]
        if not pool:
            print(f"No tracks for mood '{mood}', using the whole library.")
            pool = list(tracks)
            mood = None

    eligible = [t for t in pool if t not in cycle]
    if not eligible:
        print("All tracks in this pool were used, starting a new cycle.")
        eligible = list(pool)
        last = next((e["track"] for e in reversed(hist["log"]) if e.get("track")), None)
        if len(eligible) > 1 and last in eligible:
            eligible.remove(last)

    return random.choice(eligible), (mood or "any")



# ---- build the 1080x1920 frame ----
snip = Image.open(SRC).convert("RGB")
scale = SNIP_W / snip.width
snip = snip.resize((SNIP_W, int(snip.height * scale)), Image.LANCZOS)

mask = Image.new("L", snip.size, 0)
ImageDraw.Draw(mask).rounded_rectangle((0, 0, *snip.size), radius=CARD_RADIUS, fill=255)

canvas = Image.new("RGB", (W, H), BG)
x = (W - snip.width) // 2
y = (H - snip.height) // 2 + 60

if CARD_BORDER_W > 0:
    border = card_border_layer(snip.width, snip.height, CARD_RADIUS, CARD_BORDER_W, BORDER_COLOR)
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


# ---- sound ----
sfx = os.path.join(tempfile.gettempdir(), "countdown_sfx.wav")
make_countdown_wav(sfx)

VIDEO_FILTER = "[0:v]scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[v]"
STEREO = "aformat=sample_rates=44100:channel_layouts=stereo"

ENCODE = ["-t", str(DUR), "-r", "30",
          "-c:v", "libx264", "-preset", "slow", "-tune", "stillimage",
          "-crf", "12", "-profile:v", "high", "-level", "4.2",
          "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
          "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
          "-movflags", "+faststart"]



def render(out_path, music=None):
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-framerate", "30", "-i", FRAME]
    if music:
        cmd += ["-stream_loop", "-1", "-i", music, "-i", sfx]
        norm = f"loudnorm=I={NORM_LUFS}:TP=-2:LRA=11,aresample=44100,{STEREO}," if NORMALIZE else ""
        fc = (
            VIDEO_FILTER + ";"
            f"[1:a]{STEREO},{norm}volume={MUSIC_VOL},"
            f"afade=t=in:st=0:d={FADE_IN},afade=t=out:st={DUR - FADE_OUT}:d={FADE_OUT}[m];"
            f"[2:a]{STEREO},volume={SFX_VOL}[s];"
            "[m][s]amix=inputs=2:duration=longest:dropout_transition=0,volume=2,"
            "alimiter=limit=0.95[a]"
        )
    else:
        cmd += ["-i", sfx]
        fc = VIDEO_FILTER + f";[1:a]volume={SFX_VOL}[a]"
    cmd += ["-filter_complex", fc, "-map", "[v]", "-map", "[a]"] + ENCODE + [out_path]
    subprocess.run(cmd, check=True)



# 1) countdown sounds only: used when Instagram trending audio is attached
render(OUT_SFX)
shutil.copyfile(OUT_SFX, ARCHIVE_SFX)
print("Video (sound effects only) ->", ARCHIVE_SFX)

# 2) fallback: countdown + a local library track
track, mood_label = pick_music()
if track:
    music_path = os.path.join(MUSIC_DIR, *track.split("/"))
    print(f"Fallback music: {track}  (mood: {mood_label})")
    render(OUT_MUSIC, music_path)
else:
    print("No local music files. The fallback video will have the countdown sound only.")
    shutil.copyfile(OUT_SFX, OUT_MUSIC)
shutil.copyfile(OUT_MUSIC, ARCHIVE_MUSIC)
print("Video (fallback) ->", ARCHIVE_MUSIC)

json.dump({"track": track, "mood": mood_label}, open(PICK_FILE, "w", encoding="utf-8"))
print("done")