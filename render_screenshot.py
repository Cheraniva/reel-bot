import json
from playwright.sync_api import sync_playwright

# ---------- CONFIG ----------
URL = "https://www.programiz.com/online-compiler/"
HEADLESS = False          # set True once it works
FONT_SIZE = 22
PAD_X, PAD_Y = 60, 50     # space around the code in the final image (CSS px)
SCALE = 3                 # sharpness
# ----------------------------

data = json.load(open("today.json", encoding="utf-8-sig"))

BASE_CSS = f"""
.cm-gutters {{ display:none !important; }}
.cm-editor, .cm-scroller {{ background:#f5f5f5 !important; border:none !important; }}
.cm-content {{ font-size:{FONT_SIZE}px !important; line-height:1.6 !important;
               padding:60px 90px !important; }}
.cm-line {{ padding:0 !important; }}
.cm-activeLine, .cm-activeLineGutter {{ background:transparent !important; }}
.cm-cursor, .cm-dropCursor {{ display:none !important; }}
.cm-selectionBackground {{ background:transparent !important; }}
.cm-matchingBracket, .cm-nonmatchingBracket {{
    background:transparent !important; outline:none !important; }}
.cm-editor.cm-focused {{ outline:none !important; }}
.cm-scroller {{ overflow:hidden !important; }}
"""

DARK_TO_LIGHT_CSS = ".cm-content { filter: invert(1) hue-rotate(180deg) !important; }"

with sync_playwright() as p:
    browser = p.chromium.launch(headless=HEADLESS)
    ctx = browser.new_context(viewport={"width": 1280, "height": 900},
                              device_scale_factor=SCALE, color_scheme="light")
    page = ctx.new_page()
    page.goto(URL, wait_until="domcontentloaded")
    page.wait_for_timeout(5000)

    for text in ["Accept", "Got it", "Close", "No thanks"]:
        try:
            page.get_by_text(text, exact=True).first.click(timeout=1000)
        except Exception:
            pass

    editor = page.locator(".cm-editor").first
    editor.click()
    page.keyboard.press("Control+A")
    page.keyboard.press("Delete")
    page.keyboard.insert_text(data["code"])
    page.wait_for_timeout(500)

    is_dark = page.evaluate("""() => {
        const el = document.querySelector('.cm-content');
        const c = getComputedStyle(el).color.match(/\\d+/g).map(Number);
        return (0.299*c[0] + 0.587*c[1] + 0.114*c[2]) > 128;
    }""")
    print("Dark theme detected, converting to light" if is_dark else "Light theme OK")

    page.add_style_tag(content=BASE_CSS)
    if is_dark:
        page.add_style_tag(content=DARK_TO_LIGHT_CSS)
    page.mouse.move(0, 0)                 # move mouse away (no hover effects)
    page.wait_for_timeout(800)

    # ask the page where the code text actually is
    r = page.evaluate("""() => {
        let l = 1e9, t = 1e9, rt = 0, b = 0;
        for (const ln of document.querySelectorAll('.cm-line')) {
            const range = document.createRange();
            range.selectNodeContents(ln);
            const tr = range.getBoundingClientRect();
            const lr = ln.getBoundingClientRect();
            t = Math.min(t, lr.top);  b = Math.max(b, lr.bottom);
            if (tr.width > 0) { l = Math.min(l, tr.left); rt = Math.max(rt, tr.right); }
        }
        return {l, t, r: rt, b};
    }""")

    clip = {"x": r["l"] - PAD_X, "y": r["t"] - PAD_Y,
            "width": (r["r"] - r["l"]) + 2 * PAD_X,
            "height": (r["b"] - r["t"]) + 2 * PAD_Y}
    page.screenshot(path="snippet.png", clip=clip)
    browser.close()

print("snippet.png created")