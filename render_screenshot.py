import json
import os
import time
from playwright.sync_api import sync_playwright


# ---------- CONFIG ----------
URL = "https://www.programiz.com/online-compiler/"
HEADLESS = False          # set True once it works
FONT_SIZE = 22
PAD_X, PAD_Y = 60, 50     # space around the code in the final image (CSS px)
SCALE = 3                 # sharpness
THEME = "onelight"        # onelight | githublight | solarized | dracula | monokai | onedark
# ----------------------------


PALETTES = {
    # ----- light themes -----
    "onelight": dict(bg="#fafafa", fg="#383a42", keyword="#a626a4", string="#50a14f",
                     number="#986801", constant="#986801", func="#4078f2",
                     builtin="#0184bc", cls="#c18401", self="#e45649",
                     comment="#a0a1a7", op="#0184bc", punct="#383a42"),
    "githublight": dict(bg="#ffffff", fg="#24292f", keyword="#cf222e", string="#0a3069",
                        number="#0550ae", constant="#0550ae", func="#8250df",
                        builtin="#0550ae", cls="#953800", self="#953800",
                        comment="#6e7781", op="#cf222e", punct="#24292f"),
    "solarized": dict(bg="#fdf6e3", fg="#586e75", keyword="#859900", string="#2aa198",
                      number="#d33682", constant="#d33682", func="#268bd2",
                      builtin="#b58900", cls="#b58900", self="#cb4b16",
                      comment="#93a1a1", op="#859900", punct="#586e75"),
    # ----- dark themes -----
    "dracula": dict(bg="#282a36", fg="#f8f8f2", keyword="#ff79c6", string="#f1fa8c",
                    number="#bd93f9", constant="#bd93f9", func="#50fa7b",
                    builtin="#8be9fd", cls="#8be9fd", self="#ffb86c",
                    comment="#6272a4", op="#ff79c6", punct="#f8f8f2"),
    "monokai": dict(bg="#272822", fg="#f8f8f2", keyword="#f92672", string="#e6db74",
                    number="#ae81ff", constant="#ae81ff", func="#a6e22e",
                    builtin="#66d9ef", cls="#a6e22e", self="#fd971f",
                    comment="#75715e", op="#f92672", punct="#f8f8f2"),
    "onedark": dict(bg="#282c34", fg="#abb2bf", keyword="#c678dd", string="#98c379",
                    number="#d19a66", constant="#d19a66", func="#61afef",
                    builtin="#56b6c2", cls="#e5c07b", self="#e06c75",
                    comment="#5c6370", op="#56b6c2", punct="#abb2bf"),
}
PAL = PALETTES.get(THEME, PALETTES["onelight"])


data = json.load(open("today.json", encoding="utf-8-sig"))


BASE_CSS = f"""
.cm-gutters {{ display:none !important; }}
.cm-editor, .cm-scroller {{ background:{PAL['bg']} !important; border:none !important; }}
.cm-content {{ font-size:{FONT_SIZE}px !important; line-height:1.6 !important;
               padding:60px 90px !important; filter:none !important;
               color:{PAL['fg']} !important; }}
.cm-line {{ padding:0 !important; }}
.cm-activeLine, .cm-activeLineGutter {{ background:transparent !important; }}
.cm-cursor, .cm-dropCursor {{ display:none !important; }}
.cm-selectionBackground {{ background:transparent !important; }}
.cm-matchingBracket, .cm-nonmatchingBracket {{
    background:transparent !important; outline:none !important; }}
.cm-editor.cm-focused {{ outline:none !important; }}
.cm-scroller {{ overflow:hidden !important; }}
"""


# Applied AFTER recoloring: one solid background everywhere, copy pinned top-left
FINAL_CSS = f"""
html, body {{ background:{PAL['bg']} !important; margin:0 !important; }}
#shot {{
    position:fixed !important; left:0 !important; top:0 !important;
    width:1280px !important; height:auto !important; max-height:none !important;
    z-index:2147483647 !important;
    background:{PAL['bg']} !important; border:none !important;
    outline:none !important; box-shadow:none !important; filter:none !important;
}}
#shot * {{
    background:transparent !important; background-color:transparent !important;
    box-shadow:none !important; border:none !important; outline:none !important;
    text-shadow:none !important;
}}
#shot .cm-scroller {{ height:auto !important; max-height:none !important;
    overflow:hidden !important; background:{PAL['bg']} !important; }}
#shot .cm-content {{ background:{PAL['bg']} !important; min-height:0 !important; }}
"""


# Runs inside the page: copies the editor, re-colors the copy with our own tokenizer
RECOLOR_JS = r"""
(pal) => {
  const orig = document.querySelector('.cm-editor');
  const text = [...orig.querySelectorAll('.cm-line')]
      .map(l => l.textContent).join("\n").replace(/\u200b/g, "");

  const KW = new Set(["def","class","if","elif","else","for","while","return","import",
    "from","as","in","not","and","or","is","lambda","try","except","finally","raise",
    "with","pass","break","continue","yield","global","nonlocal","del","assert",
    "async","await","match","case"]);
  const CONST = new Set(["True","False","None"]);
  const BUILTIN = new Set(["print","len","range","int","str","list","dict","set","tuple",
    "float","bool","sum","min","max","sorted","enumerate","zip","map","filter","type",
    "id","abs","round","any","all","reversed","input","open","isinstance","iter","next",
    "repr","hash","chr","ord","bin","hex","pow","divmod","format","slice","bytes",
    "frozenset","getattr","setattr","hasattr","super","object"]);

  const re = /(#[^\n]*)|([rRbBuUfF]{0,2}(?:\x22{3}[\s\S]*?(?:\x22{3}|$)|\x27{3}[\s\S]*?(?:\x27{3}|$)))|([rRbBuUfF]{0,2}(?:"(?:\\.|[^"\\\n])*"?|'(?:\\.|[^'\\\n])*'?))|(\d[\d_]*\.?\d*(?:[eE][+-]?\d+)?|\.\d+)|([A-Za-z_]\w*)|(\s+)|([+\-*\/%=<>!&|^~@]+)|([\s\S])/g;

  const esc = s => s.replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;");
  const lines = [""];
  function push(t, color, style) {
    t.split("\n").forEach((part, i) => {
      if (i > 0) lines.push("");
      if (part) lines[lines.length-1] +=
        '<span style="color:' + color + ';' + (style||"") + '">' + esc(part) + '</span>';
    });
  }

  let m, prevTok = "", prevWord = "";
  while ((m = re.exec(text)) !== null) {
    const s = m[0];
    let color = pal.fg, style = "";
    if (m[1]) { color = pal.comment; style = "font-style:italic;"; }
    else if (m[2] || m[3]) { color = pal.string; }
    else if (m[4]) { color = pal.number; }
    else if (m[5]) {
      const next = text[re.lastIndex];
      if (KW.has(s)) color = pal.keyword;
      else if (CONST.has(s)) color = pal.constant;
      else if (prevWord === "def") color = pal.func;
      else if (prevWord === "class") color = pal.cls;
      else if (s === "self" || s === "cls") { color = pal.self; style = "font-style:italic;"; }
      else if (prevTok === ".") color = (next === "(") ? pal.func : pal.fg;
      else if (BUILTIN.has(s) && next === "(") color = pal.builtin;
      else if (next === "(") color = /^[A-Z]/.test(s) ? pal.cls : pal.func;
    }
    else if (m[7]) { color = pal.op; }
    else if (m[6]) { color = pal.fg; }
    else { color = pal.punct; }

    push(s, color, style);
    if (!m[6]) { prevTok = s; prevWord = m[5] ? s : ""; }
  }

  const clone = orig.cloneNode(true);
  clone.id = "shot";
  const cl = clone.querySelectorAll('.cm-line');
  for (let i = 1; i < cl.length; i++) cl[i].remove();
  const first = cl[0];
  const parent = first.parentNode;
  parent.innerHTML = "";
  lines.forEach(h => {
    const d = document.createElement("div");
    d.className = "cm-line";
    d.innerHTML = h || "<br>";
    parent.appendChild(d);
  });
  orig.replaceWith(clone);
  return lines.length;
}
"""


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


    page.add_style_tag(content=BASE_CSS)
    page.mouse.move(0, 0)                 # move mouse away (no hover effects)
    page.wait_for_timeout(800)


    n = page.evaluate(RECOLOR_JS, PAL)
    print(f"Recolored {n} lines with theme '{THEME}'")
    page.add_style_tag(content=FINAL_CSS)
    page.evaluate("window.scrollTo(0, 0)")
    page.mouse.move(0, 0)
    page.wait_for_timeout(800)


    # ask the page where the code text actually is
    r = page.evaluate("""() => {
        let l = 1e9, t = 1e9, rt = 0, b = 0;
        for (const ln of document.querySelectorAll('#shot .cm-line')) {
            const range = document.createRange();
            range.selectNodeContents(ln);
            const tr = range.getBoundingClientRect();
            const lr = ln.getBoundingClientRect();
            t = Math.min(t, lr.top);  b = Math.max(b, lr.bottom);
            if (tr.width > 0) { l = Math.min(l, tr.left); rt = Math.max(rt, tr.right); }
        }
        return {l, t, r: rt, b};
    }""")


    clip = {"x": max(0, r["l"] - PAD_X), "y": max(0, r["t"] - PAD_Y),
            "width": (r["r"] - r["l"]) + 2 * PAD_X,
            "height": (r["b"] - r["t"]) + 2 * PAD_Y}
    png = page.screenshot(clip=clip)      # returns bytes, no file path
    browser.close()


TMP = "snippet_tmp.png"
with open(TMP, "wb") as f:
    f.write(png)

for _ in range(5):
    try:
        os.replace(TMP, "snippet.png")
        break
    except OSError:
        time.sleep(1)
else:
    raise SystemExit("Cannot overwrite snippet.png. Close it in any viewer or VS Code tab and run again.")

print("snippet.png created")