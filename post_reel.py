from dotenv import load_dotenv
load_dotenv()


import os, sys, json, time, random, datetime, requests


DRY = "--dry" in sys.argv          # check everything, but don't post
FORCE = "--force" in sys.argv      # allow a second post on the same day


API = "https://graph.facebook.com/v26.0"
TOKEN = os.environ.get("IG_TOKEN", "").strip()
IG_ID = os.environ.get("IG_USER_ID", "").strip()
REPO = os.environ.get("GITHUB_REPO", "").strip()
BRANCH = os.environ.get("GITHUB_BRANCH", "main")

USE_IG_AUDIO = os.environ.get("USE_IG_AUDIO", "1") != "0"     # set to 0 to skip Instagram audio
AUDIO_VOLUME = int(os.environ.get("IG_AUDIO_VOLUME", "70"))   # 1-100, the Instagram track
VIDEO_VOLUME = int(os.environ.get("IG_VIDEO_VOLUME", "100"))  # 1-100, your countdown sounds
RECENT_LIMIT = 14                                             # don't reuse the last 14 tracks
MUSIC_HISTORY = "music_history.json"


today = datetime.date.today()
BASE = (f"https://raw.githubusercontent.com/{REPO}/{BRANCH}/output" if REPO else None)
VIDEO_URL = os.environ.get("VIDEO_URL") or (f"{BASE}/reel_{today}.mp4" if BASE else None)
FALLBACK_URL = f"{BASE}/reel_{today}_music.mp4" if BASE else None

HEAD = {"Authorization": f"Bearer {TOKEN}"} if TOKEN else {}


data = json.load(open("today.json", encoding="utf-8-sig"))
CAPTION = f"{data['caption']}\n\n{data['hashtags']}"
ANSWER = data.get("output", "")

history = json.load(open("posted.json", encoding="utf-8")) if os.path.exists("posted.json") else []



def fail(msg):
    sys.exit(f"ERROR: {msg}")



def call(method, path, **kw):
    r = requests.request(method, f"{API}/{path}", headers=HEAD, timeout=60, **kw)
    try:
        j = r.json()
    except Exception:
        j = {"raw": r.text}
    if r.status_code >= 400 or "error" in j:
        raise RuntimeError(f"{r.status_code} {j}")
    return j



def load_music_history():
    try:
        h = json.load(open(MUSIC_HISTORY, encoding="utf-8"))
    except Exception:
        h = {}
    h.setdefault("cycle", [])
    h.setdefault("log", [])
    h.setdefault("ig_recent", [])
    h.setdefault("ig_log", [])
    return h



def video_reachable(url, tries=6):
    for _ in range(tries):
        try:
            r = requests.get(url, stream=True, timeout=30)
            if r.status_code == 200:
                print("Video reachable:", r.headers.get("Content-Type"), r.headers.get("Content-Length"), "bytes")
                r.close()
                return True
            print(f"Video not reachable yet (status {r.status_code}), retrying...")
            r.close()
        except Exception as e:
            print("Check failed:", e)
        time.sleep(10)
    return False



def create_and_wait(video_url, audio_cfg=None):
    """Create a Reel container and wait until Instagram finishes processing it."""
    payload = {"media_type": "REELS", "video_url": video_url,
               "caption": CAPTION, "share_to_feed": "true"}
    if audio_cfg:
        payload["audio_configuration"] = json.dumps(audio_cfg)

    container = None
    last_err = None
    for attempt in range(1, 4):
        try:
            container = call("POST", f"{IG_ID}/media", data=payload)["id"]
            break
        except Exception as e:
            last_err = e
            print(f"Create attempt {attempt} failed: {e}")
            time.sleep(10)
    if not container:
        raise RuntimeError(f"could not create container: {last_err}")
    print("Container:", container)

    for _ in range(60):
        time.sleep(5)
        st = call("GET", container, params={"fields": "status_code,status"})
        code = st.get("status_code")
        print("Status:", code)
        if code == "FINISHED":
            return container
        if code in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"processing failed: {st}")
    raise RuntimeError("timed out waiting for processing")



# ---------- basic checks ----------
if not VIDEO_URL:
    fail("Set GITHUB_REPO=username/repo in .env (or VIDEO_URL=...)")
if not TOKEN:
    fail("IG_TOKEN missing in .env")
if not IG_ID.isdigit():
    fail("IG_USER_ID must be the numeric Instagram account ID")
if not (1 <= AUDIO_VOLUME <= 100 and 1 <= VIDEO_VOLUME <= 100):
    fail("IG_AUDIO_VOLUME and IG_VIDEO_VOLUME must be between 1 and 100")
if not FORCE and not DRY and any(h.get("date") == str(today) for h in history):
    fail("Already posted today. Use --force to post again.")


print("\nVideo URL:", VIDEO_URL)
print("Caption:\n" + CAPTION + "\n")


try:
    me = call("GET", IG_ID, params={"fields": "username"})
    print("Connected as:", me.get("username"))
except RuntimeError as e:
    fail(f"Token or ID problem: {e}")


if not video_reachable(VIDEO_URL):
    fail("Video URL is not public or not pushed yet.")


# ---------- pick a trending track (any failure here just means: use the fallback) ----------
mhist = load_music_history()
selected = None

if USE_IG_AUDIO:
    try:
        res = call("GET", "ig_audio", params={"audio_type": "music", "user_id": IG_ID})
        tracks = [t for t in res.get("audio", [])
                  if t.get("audio_id") and int(t.get("duration_in_ms") or 0) >= 5000]
        print(f"Trending tracks returned: {len(tracks)}")
        fresh = [t for t in tracks if str(t["audio_id"]) not in mhist["ig_recent"]]
        pool = fresh or tracks
        if pool:
            selected = random.choice(pool)
            print(f"Selected: {selected.get('title')} | {selected.get('display_artist')} "
                  f"| id {selected['audio_id']}")
        else:
            print("No usable trending tracks, will use the fallback video.")
    except Exception as e:
        print("Trending audio unavailable, will use the fallback video:", e)
else:
    print("USE_IG_AUDIO=0, using the fallback video.")


if DRY:
    print("\nDRY RUN OK, nothing was posted, no history saved.")
    print("Would use:", "Instagram trending audio" if selected else "fallback local-music video")
    sys.exit(0)


# ---------- create the container: Instagram audio first, fallback second ----------
container = None
used_ig_audio = False

if selected:
    cfg = {"audio_id": str(selected["audio_id"]),
           "audio_volume": AUDIO_VOLUME, "video_volume": VIDEO_VOLUME}
    print("Audio configuration:", cfg)
    try:
        container = create_and_wait(VIDEO_URL, cfg)
        used_ig_audio = True
    except Exception as e:
        print("Instagram audio path failed, switching to the fallback video:", e)

if not container:
    print("\nUsing the fallback video:", FALLBACK_URL)
    if not video_reachable(FALLBACK_URL):
        fail("Fallback video not reachable. Did make_reel.py create reel_<date>_music.mp4 and was it pushed?")
    try:
        container = create_and_wait(FALLBACK_URL)
    except Exception as e:
        fail(f"Fallback also failed: {e}")


# ---------- publish ----------
media_id = call("POST", f"{IG_ID}/media_publish", data={"creation_id": container})["id"]
print("PUBLISHED. Media ID:", media_id)


# ---------- log immediately ----------
entry = {"date": str(today), "code": data["code"], "caption": data["caption"],
         "output": ANSWER, "media_id": media_id,
         "music_source": "instagram" if used_ig_audio else "local"}
if used_ig_audio:
    entry["audio_id"] = str(selected["audio_id"])
    entry["audio_title"] = selected.get("title")
history.append(entry)
json.dump(history, open("posted.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)


# ---------- music history ----------
if used_ig_audio:
    mhist["ig_recent"] = (mhist["ig_recent"] + [str(selected["audio_id"])])[-RECENT_LIMIT:]
    mhist["ig_log"].append({"date": str(today), "audio_id": str(selected["audio_id"]),
                            "title": selected.get("title"), "artist": selected.get("display_artist")})
    mhist["ig_log"] = mhist["ig_log"][-200:]
else:
    try:
        pick = json.load(open("music_pick.json", encoding="utf-8"))
    except Exception:
        pick = {}
    if pick.get("track"):
        mhist["cycle"].append(pick["track"])
        mhist["log"].append({"date": str(today), "track": pick["track"], "mood": pick.get("mood", "")})
        mhist["log"] = mhist["log"][-200:]
json.dump(mhist, open(MUSIC_HISTORY, "w", encoding="utf-8"), indent=2, ensure_ascii=False)

print("Done:", "Instagram trending audio used." if used_ig_audio else "fallback video used.")