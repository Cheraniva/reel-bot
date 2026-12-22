import os, sys, shutil, subprocess, datetime, json, random
from PIL import Image

SRC = sys.argv[1] if len(sys.argv) > 1 else "snippet.png"

OUT_DIR = "output"
os.makedirs(OUT_DIR, exist_ok=True)
FRAME = os.path.join(OUT_DIR, "frame.png")
TODAY = datetime.date.today()
OUT_SFX = os.path.join(OUT_DIR, "reel.mp4")            # silent track (Instagram audio goes on top)
OUT_MUSIC = os.path.join(OUT_DIR, "reel_music.mp4")    # local music (fallback)
ARCHIVE_SFX = os.path.join(OUT_DIR, f"reel_{TODAY}.mp4")
ARCHIVE_MUSIC = os.path.join(OUT_DIR, f"reel_{TODAY}_music.mp4")
PICK_FILE = "music_pick.json"                          # tells post_reel.py which local track was used

# ---- layout ----
W, H = 1080, 1920
BG = (0, 0, 0)
DUR = 5
FPS = 30
PANEL_TOP = int(os.environ.get("PANEL_TOP", str(int(H * 0.22))))
PANEL_MAX_H = int(os.environ.get("PANEL_MAX_H", "1050"))   # tall code is scaled down to fit

# ---- mascot (MP4 / GIF) ----
MASCOT_W = int(os.environ.get("MASCOT_WIDTH", "340"))
MASCOT_MARGIN_X = int(os.environ.get("MASCOT_MARGIN_X", "40"))
MASCOT_BOTTOM_GAP = int(os.environ.get("MASCOT_BOTTOM_GAP", "140"))
# share of the mascot's height that overlaps the panel. Keep 0 if its background is black.
MASCOT_OVERLAP = float(os.environ.get("MASCOT_OVERLAP", "0"))
MASCOT_KEY_COLOR = os.environ.get("MASCOT_KEY_COLOR", "")       # e.g. 0x00FF00 for a green screen
MASCOT_KEY_SIM = os.environ.get("MASCOT_KEY_SIM", "0.2")
MASCOT_KEY_BLEND = os.environ.get("MASCOT_KEY_BLEND", "0.1")


def find_mascot():
    env = os.environ.get("MASCOT_FILE")
    if env and os.path.exists(env):
        return env
    for ext in ("mp4", "webm", "mov", "gif"):
        p = os.path.join("assets", f"mascot.{ext}")
        if os.path.exists(p):
            return p
    return None


MASCOT_FILE = find_mascot()

# ---- local music settings (fallback) ----
MUSIC_DIR = os.path.join("assets", "music")   # mp3s here; subfolders = moods
HISTORY_FILE = "music_history.json"
MUSIC_VOL = float(os.environ.get("MUSIC_VOL", "0.85"))
FADE_IN = 0.4
FADE_OUT = 1.0
NORMALIZE = True
NORM_LUFS = -14
AUDIO_EXT = (".mp3", ".m4a", ".wav", ".ogg")

# ---- quality ----
CRF = os.environ.get("VIDEO_CRF", "14")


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


# ---------- frame: black background + full-width light panel ----------
def build_frame():
    snip = Image.open(SRC).convert("RGB")
    bg = snip.getpixel((3, 3))                       # panel colour, used to fill side gaps
    nw, nh = W, round(snip.height * W / snip.width)
    if nh > PANEL_MAX_H:                             # very tall code: shrink to fit
        nw, nh = round(snip.width * PANEL_MAX_H / snip.height), PANEL_MAX_H
    snip = snip.resize((nw, nh), Image.LANCZOS)
    panel = Image.new("RGB", (W, nh), bg)
    panel.paste(snip, ((W - nw) // 2, 0))
    canvas = Image.new("RGB", (W, H), BG)
    canvas.paste(panel, (0, PANEL_TOP))
    canvas.save(FRAME)
    return PANEL_TOP + nh


# ---------- encode ----------
def run_encode(out_path, panel_bottom, use_mascot, music=None):
    cmd = ["ffmpeg", "-y", "-loglevel", "error",
           "-loop", "1", "-framerate", str(FPS), "-t", str(DUR), "-i", FRAME]
    idx = 1
    if use_mascot:
        # loop the clip so it fills the whole video, whatever its length
        cmd += ["-stream_loop", "-1", "-t", str(DUR), "-i", MASCOT_FILE]
        idx += 1
    audio_idx = idx
    if music:
        cmd += ["-stream_loop", "-1", "-i", music]
    else:
        cmd += ["-f", "lavfi", "-t", str(DUR), "-i", "anullsrc=r=48000:cl=stereo"]

    tail = "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"
    if use_mascot:
        key = ""
        if MASCOT_KEY_COLOR:
            key = f",colorkey={MASCOT_KEY_COLOR}:{MASCOT_KEY_SIM}:{MASCOT_KEY_BLEND}"
        # w/h = the mascot's own size, so the position is worked out inside ffmpeg
        pos_x = f"W-w-{MASCOT_MARGIN_X}"
        pos_y = f"min({panel_bottom}-{MASCOT_OVERLAP}*h\\,H-h-{MASCOT_BOTTOM_GAP})"
        fc = (f"[1:v]fps={FPS},scale={MASCOT_W}:-2:flags=lanczos{key},format=rgba[m];"
              f"[0:v][m]overlay=x={pos_x}:y={pos_y}:shortest=1:format=auto,{tail}[v]")
    else:
        fc = f"[0:v]{tail}[v]"

    if music:
        norm = f",loudnorm=I={NORM_LUFS}:TP=-2:LRA=11" if NORMALIZE else ""
        fc += (f";[{audio_idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
               f"atrim=0:{DUR},asetpts=PTS-STARTPTS{norm},aresample=48000,"
               f"volume={MUSIC_VOL},afade=t=in:st=0:d={FADE_IN},"
               f"afade=t=out:st={DUR - FADE_OUT}:d={FADE_OUT},alimiter=limit=0.95[a]")
        amap = "[a]"
    else:
        amap = f"{audio_idx}:a"

    cmd += ["-filter_complex", fc, "-map", "[v]", "-map", amap,
            "-t", str(DUR), "-r", str(FPS),
            "-c:v", "libx264", "-preset", "slow", "-crf", CRF,
            "-profile:v", "high", "-level", "4.2", "-pix_fmt", "yuv420p",
            "-maxrate", "16M", "-bufsize", "32M", "-g", "60", "-bf", "2",
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
            "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2",
            "-movflags", "+faststart", out_path]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print((r.stderr or "")[-800:])
        return False
    return True


def render(out_path, panel_bottom, music=None):
    use_mascot = bool(MASCOT_FILE)
    if run_encode(out_path, panel_bottom, use_mascot, music):
        return
    if use_mascot:
        print("Encode with the mascot failed, retrying without it.")
        if run_encode(out_path, panel_bottom, False, music):
            return
    raise SystemExit(f"ffmpeg failed for {out_path}")


# ---------- build ----------
panel_bottom = build_frame()
print("Mascot file:", MASCOT_FILE or "none (building without it)")

# 1) main video: silent track, Instagram trending audio goes on top
render(OUT_SFX, panel_bottom)
shutil.copyfile(OUT_SFX, ARCHIVE_SFX)
print("Video (no sound, for Instagram audio) ->", ARCHIVE_SFX)

# 2) fallback: a local library track
track, mood_label = pick_music()
if track:
    music_path = os.path.join(MUSIC_DIR, *track.split("/"))
    print(f"Fallback music: {track}  (mood: {mood_label})")
    render(OUT_MUSIC, panel_bottom, music_path)
else:
    print("No local music files. The fallback video will be silent.")
    shutil.copyfile(OUT_SFX, OUT_MUSIC)
shutil.copyfile(OUT_MUSIC, ARCHIVE_MUSIC)
print("Video (fallback) ->", ARCHIVE_MUSIC)

json.dump({"track": track, "mood": mood_label}, open(PICK_FILE, "w", encoding="utf-8"))
print("done")