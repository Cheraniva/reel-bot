from dotenv import load_dotenv
load_dotenv()
import json, os, re, subprocess, sys
from google import genai
from google.genai import types

client = genai.Client()                 # reads GEMINI_API_KEY
MODEL = "gemini-2.5-flash"              # change if Google renames it

# --- recent posts, so we never repeat ---
history = json.load(open("posted.json", encoding="utf-8")) if os.path.exists("posted.json") else []
recent = [h["code"] for h in history[-30:]]

PROMPT = f"""Write one short Python "guess the output" snippet for beginners.

Rules:
- 4 to 6 lines of code in total
- Line 1 must be exactly: # Guess the output
- Line 2 blank
- Exactly one print() call, at the end
- No input(), no imports, no files, no network, no loops that run long
- The output must be interesting or slightly tricky (booleans, string tricks, operator precedence, etc.)
- Do NOT repeat or closely copy any of these recent snippets:
{json.dumps(recent)}

Reply with ONLY a JSON object in this form:
{{"code": "...", "caption": "...", "hashtags": "..."}}
- caption: one short engaging line with 1 emoji, asking viewers to comment their answer
- hashtags: 4 relevant hashtags in one string"""

BANNED = ["import", "open(", "input(", "exec", "eval", "__", "os.", "sys.", "subprocess", "while"]

def ask_gemini():
    resp = client.models.generate_content(
        model=MODEL,
        contents=PROMPT,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",   # forces valid JSON
            temperature=1.0,
        ),
    )
    text = re.sub(r"^```(?:json)?|```$", "", resp.text.strip()).strip()
    data = json.loads(text)
    if isinstance(data, list):                        # sometimes returns [ {...} ]
        data = data[0]
    return data

def validate(d):
    code = d["code"]
    if any(b in code for b in BANNED):
        return None, "contains banned keyword"
    if code.strip() in [r.strip() for r in recent]:
        return None, "duplicate"
    if not code.startswith("# Guess the output"):
        return None, "missing title comment"
    r = subprocess.run([sys.executable, "-c", code],
                       capture_output=True, text=True, timeout=5)
    if r.returncode != 0 or not r.stdout.strip():
        return None, "code crashed or printed nothing"
    return r.stdout.strip(), "ok"

for attempt in range(1, 6):
    try:
        data = ask_gemini()
        output, reason = validate(data)
    except Exception as e:
        print(f"Attempt {attempt}: failed ({e})")
        continue
    if output is None:
        print(f"Attempt {attempt}: rejected ({reason})")
        continue
    data["output"] = output
    json.dump(data, open("today.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"Attempt {attempt}: OK")
    print(data["code"])
    print("Output:", output)
    break
else:
    sys.exit("Could not generate a valid snippet after 5 attempts")