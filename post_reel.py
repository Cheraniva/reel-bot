from dotenv import load_dotenv
load_dotenv()

import os, sys, json, time, datetime, requests

DRY = "--dry" in sys.argv          # check everything, but don't post
FORCE = "--force" in sys.argv      # allow a second post on the same day

API = "https://graph.facebook.com/v26.0"    # Unified Login host; use the version your dashboard shows
TOKEN = os.environ.get("IG_TOKEN", "").strip()
IG_ID = os.environ.get("IG_USER_ID", "").strip()
REPO = os.environ.get("GITHUB_REPO", "").strip()      # e.g. yourname/reel-bot
BRANCH = os.environ.get("GITHUB_BRANCH", "main")

today = datetime.date.today()
# the dated file name avoids stale cached copies of the video
VIDEO_URL = os.environ.get("VIDEO_URL") or (
    f"https://raw.githubusercontent.com/{REPO}/{BRANCH}/output/reel_{today}.mp4" if REPO else None)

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


# ---------- basic checks ----------
if not VIDEO_URL:
    fail("Set GITHUB_REPO=username/repo in .env (or VIDEO_URL=...)")
if not TOKEN:
    fail("IG_TOKEN missing in .env")
if not FORCE and not DRY and any(h.get("date") == str(today) for h in history):
    fail("Already posted today. Use --force to post again.")

# ---------- make sure we have the numeric Instagram ID ----------
if not IG_ID.isdigit():
    print("IG_USER_ID is not a number, looking it up from the token...")
    try:
        acc = call("GET", "me/assigned_instagram_accounts", params={"fields": "id,username"})
        accounts = acc.get("data", [])
        if not accounts:
            fail("No Instagram account is attached to this token. Regenerate it and pick your account.")
        IG_ID = accounts[0]["id"]
        print(f"Found: {accounts[0].get('username')} -> {IG_ID}")
        print("Tip: put IG_USER_ID=" + IG_ID + " in .env to skip this lookup.")
    except RuntimeError as e:
        fail(f"Could not look up the Instagram ID: {e}")

print("\nVideo URL:", VIDEO_URL)
print("Caption:\n" + CAPTION + "\n")

# ---------- connection check ----------
try:
    me = call("GET", IG_ID, params={"fields": "username"})
    print("Connected as:", me.get("username"))
except RuntimeError as e:
    fail(f"Token or ID problem: {e}")

# ---------- the video must be publicly reachable ----------
ok = False
for i in range(6):
    try:
        r = requests.get(VIDEO_URL, stream=True, timeout=30)
        if r.status_code == 200:
            print("Video reachable:", r.headers.get("Content-Type"), r.headers.get("Content-Length"), "bytes")
            ok = True
            r.close()
            break
        print(f"Video not reachable yet (status {r.status_code}), retrying...")
    except Exception as e:
        print("Check failed:", e)
    time.sleep(10)
if not ok:
    fail("Video URL is not public or not pushed yet. Push output/reel_<date>.mp4 to a PUBLIC repo.")

if DRY:
    print("\nDRY RUN OK, nothing was posted.")
    sys.exit(0)

# ---------- 1. create the media container ----------
container = None
for attempt in range(1, 4):
    try:
        container = call("POST", f"{IG_ID}/media", data={
            "media_type": "REELS",
            "video_url": VIDEO_URL,
            "caption": CAPTION,
            "share_to_feed": "true",
        })["id"]
        break
    except Exception as e:
        print(f"Create attempt {attempt} failed: {e}")
        time.sleep(10)
if not container:
    fail("Could not create the media container.")
print("Container:", container)

# ---------- 2. wait for processing ----------
for _ in range(60):
    time.sleep(5)
    st = call("GET", container, params={"fields": "status_code,status"})
    code = st.get("status_code")
    print("Status:", code)
    if code == "FINISHED":
        break
    if code in ("ERROR", "EXPIRED"):
        fail(f"Processing failed: {st}")
else:
    fail("Timed out waiting for processing.")

# ---------- 3. publish ----------
media_id = call("POST", f"{IG_ID}/media_publish", data={"creation_id": container})["id"]
print("PUBLISHED. Media ID:", media_id)

# ---------- 4. log immediately (so the next snippet is never a repeat) ----------
history.append({
    "date": str(today), "code": data["code"], "caption": data["caption"],
    "output": ANSWER, "media_id": media_id,
})
json.dump(history, open("posted.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)

# ---------- 5. first comment with the answer (optional) ----------
try:
    call("POST", f"{media_id}/comments", data={"message": f"Answer: {ANSWER} ✅"})
    print("Answer comment added.")
except Exception as e:
    print("Could not add the comment (needs instagram_manage_comments):", e)