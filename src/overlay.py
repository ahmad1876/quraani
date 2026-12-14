"""Render the text overlays (Arabic phrase + English line) as transparent PNGs with headless Chromium.

Chromium's HarfBuzz shaping gives correct Uthmani script with every mark,
which simpler text renderers often get wrong.
"""
from __future__ import annotations

import html
from pathlib import Path

from common import FONTS

W, H = 1080, 1920
# Text sizes, December 2026: on a phone the old sizes read at about 19 pt (opening line) and 11 pt
# (English), small next to the Quran Shorts that break out, which open with large text. All but a few
# of our Shorts stopped at YouTube's first test (about 1,000 views) while about 11 of every 100
# viewers liked them: the text now reads at a glance in the first second.
TEXT_CENTER_Y = 880      # a little above centre, clear of the app UI at the bottom
TEXT_MAX_H = 780         # Arabic + English together
TEXT_LEFT, TEXT_WIDTH = 80, 880  # right edge at 960 px: clear of the like and share buttons
AR_MAX, AR_MIN = 92, 54  # Arabic size range (px)
EN_MAX, EN_MIN = 50, 38  # English size range (px)
HOOK_MAX, HOOK_MIN = 84, 60  # opening line size range (px): about 30 pt on a phone at the largest
PROMPT_TOP = 1290        # the comment prompt: below the text block, above the handle

PAGE = """<!doctype html><html><head><meta charset="utf-8"><style>
@font-face{{font-family:'AQ';src:url('{fonts}/AmiriQuran-Regular.ttf')}}
@font-face{{font-family:'AM';src:url('{fonts}/Amiri-Regular.ttf')}}
@font-face{{font-family:'AMB';src:url('{fonts}/Amiri-Bold.ttf')}}
html,body{{margin:0;padding:0;background:transparent}}
body{{width:{W}px;height:{H}px;position:relative;overflow:hidden}}
#ayah{{position:absolute;left:{L}px;width:{TW}px;top:0;text-align:center;padding:60px 34px;box-sizing:border-box;
  background:radial-gradient(closest-side,rgba(0,0,0,{B1}) 0%,rgba(0,0,0,{B2}) 50%,rgba(0,0,0,0) 100%)}}
#ar{{direction:rtl;font-family:'AQ';color:#fff;line-height:1.85;word-spacing:.05em;
  text-shadow:0 0 30px rgba(0,0,0,.65),0 0 12px rgba(0,0,0,.5),0 2px 5px rgba(0,0,0,.85)}}
#en{{direction:ltr;font-family:'AM';color:rgba(255,255,255,.96);line-height:1.3;margin:14px auto 0;max-width:820px;
  letter-spacing:.2px;text-shadow:0 0 14px rgba(0,0,0,.85),0 0 4px rgba(0,0,0,.7),0 1px 3px rgba(0,0,0,.95)}}
#en:empty{{display:none}}
#ar.hl .w,#ar.hl .m{{color:transparent;text-shadow:none}}
#ar.hl .w.on{{color:#FFD978;text-shadow:0 0 22px rgba(255,190,80,.5),0 0 8px rgba(0,0,0,.55),0 2px 5px rgba(0,0,0,.8)}}
#prompt{{position:absolute;left:0;width:{W}px;top:{PT}px;text-align:center;padding:10px 0 14px;display:none}}
#prompt .pe{{font-family:'AMB';font-size:40px;line-height:1.25;color:#F2E2BC;
  text-shadow:0 0 18px rgba(0,0,0,.8),0 0 6px rgba(0,0,0,.6),0 2px 5px rgba(0,0,0,.85)}}
#prompt .pa{{direction:rtl;font-family:'AM';font-size:40px;line-height:1.4;color:#fff;
  text-shadow:0 0 18px rgba(0,0,0,.8),0 0 6px rgba(0,0,0,.6),0 2px 5px rgba(0,0,0,.85)}}
#hdr{{position:absolute;left:190px;width:700px;top:280px;text-align:center;direction:rtl;padding:16px 0 20px}}
#hdr .s{{font-family:'AMB';font-size:60px;line-height:1.35;color:#F2E2BC;
  text-shadow:0 0 20px rgba(0,0,0,.7),0 0 6px rgba(0,0,0,.5),0 2px 6px rgba(0,0,0,.7)}}
#hdr .orn{{display:flex;align-items:center;justify-content:center;gap:14px;margin:4px 0 3px}}
#hdr .orn i{{display:block;height:2px;width:96px;background:linear-gradient(90deg,transparent,#E7CF9A,transparent);opacity:.9}}
#hdr .orn b{{display:block;width:9px;height:9px;transform:rotate(45deg);background:#E7CF9A;box-shadow:0 0 6px rgba(0,0,0,.5)}}
#hdr .r{{font-family:'AM';font-size:44px;line-height:1.35;color:#fff;
  text-shadow:0 0 18px rgba(0,0,0,.85),0 0 6px rgba(0,0,0,.7),0 2px 5px rgba(0,0,0,.85)}}
#hdr .re{{direction:ltr;font-family:'AM';font-size:33px;line-height:1.3;color:rgba(255,255,255,.94);letter-spacing:.3px;
  text-shadow:0 0 16px rgba(0,0,0,.85),0 0 5px rgba(0,0,0,.7),0 1px 4px rgba(0,0,0,.9)}}
#hdr .re:empty{{display:none}}
#handle{{position:absolute;left:0;width:{W}px;top:1440px;text-align:center;font:600 31px 'DejaVu Sans',sans-serif;
  color:rgba(255,255,255,.84);letter-spacing:.6px;text-shadow:0 0 10px rgba(0,0,0,.55),0 1px 4px rgba(0,0,0,.8);padding:8px 0}}
#hook{{position:absolute;left:60px;width:960px;top:0;text-align:center;direction:ltr;padding:10px 0 14px;display:none}}
#hook .t{{display:inline-block;max-width:860px;box-sizing:border-box;font-family:'AMB';color:#fff;line-height:1.18;
  text-wrap:balance;background:rgba(8,10,16,.52);border-radius:34px;padding:12px 38px 20px;
  text-shadow:0 2px 10px rgba(0,0,0,.55)}}
#hook .orn{{display:flex;align-items:center;justify-content:center;gap:14px;margin:14px 0 0}}
#hook .orn i{{display:block;height:2px;width:120px;background:linear-gradient(90deg,transparent,#E7CF9A,transparent);opacity:.9}}
#hook .orn b{{display:block;width:9px;height:9px;transform:rotate(45deg);background:#E7CF9A;box-shadow:0 0 6px rgba(0,0,0,.5)}}
#story{{position:absolute;left:60px;width:960px;top:140px;text-align:center;direction:ltr;display:none}}
#story p{{margin:0 0 16px;font-family:'AMB';color:#fff;line-height:1.18;text-wrap:balance}}
#story p span{{display:inline-block;max-width:880px;box-sizing:border-box;background:rgba(8,10,16,.52);
  border-radius:30px;padding:10px 34px 16px;text-shadow:0 2px 10px rgba(0,0,0,.55)}}
#story p.dim{{visibility:hidden}}
#src{{position:absolute;left:60px;width:960px;top:{ST}px;text-align:center;direction:ltr;padding:4px 0 6px;display:none;
  font-family:'AMB';font-size:36px;line-height:1.3;color:#F2E2BC;letter-spacing:.4px;
  text-shadow:0 0 16px rgba(0,0,0,.85),0 0 6px rgba(0,0,0,.7),0 2px 5px rgba(0,0,0,.9)}}
#beat{{position:absolute;left:60px;width:960px;top:{BT}px;text-align:center;direction:ltr;display:none}}
#beat .t{{display:inline-block;max-width:880px;box-sizing:border-box;font-family:'AMB';color:#fff;line-height:1.2;
  text-wrap:balance;background:rgba(8,10,16,.52);border-radius:30px;padding:10px 34px 16px;
  text-shadow:0 2px 10px rgba(0,0,0,.55)}}
#title{{position:absolute;left:60px;width:960px;top:0;text-align:center;padding:10px 0 14px;display:none}}
#title .t{{display:inline-block;max-width:880px;box-sizing:border-box;font-family:'AMB';color:#fff;line-height:1.2;
  text-wrap:balance;background:rgba(8,10,16,.52);border-radius:30px;padding:10px 34px 16px;
  text-shadow:0 2px 10px rgba(0,0,0,.55)}}
#title .a{{direction:rtl;font-family:'AM';color:#fff;line-height:1.4;margin-top:6px;
  text-shadow:0 0 18px rgba(0,0,0,.85),0 0 6px rgba(0,0,0,.7),0 2px 5px rgba(0,0,0,.85)}}
#title .a:empty{{display:none}}
</style></head><body>
<div id="hdr"><div class="s">{surah}</div><div class="orn"><i></i><b></b><i></i></div><div class="r">{reciter}</div><div class="re">{reciter_en}</div></div>
<div id="hook"><div class="t"></div><div class="orn"><i></i><b></b><i></i></div></div>
<div id="ayah"><div id="ar"></div><div id="en"></div></div><div id="handle">{handle}</div>
<div id="prompt"><div class="pe"></div><div class="pa"></div></div>
<div id="story"></div><div id="title"><div class="t"></div><div class="a"></div></div>
<div id="src"></div><div id="beat"><div class="t"></div></div>
</body></html>"""

# Hook title: largest size (px) at which the line fits in two lines (three or four for longer lines),
# on a dark rounded backing so it reads on any sky, centred on the header so the crossfade from hook
# to header stays in one place.
HOOK_JS = """([text, maxPx, minPx, minTop]) => {
  const box = document.getElementById('hook'), t = box.querySelector('.t'), hdr = document.getElementById('hdr');
  box.style.display = 'block'; t.textContent = text;
  const lines = () => {
    const cs = getComputedStyle(t);
    const inner = t.clientHeight - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom);
    return Math.round(inner / parseFloat(cs.lineHeight));
  };
  const maxLines = text.length <= 26 ? 2 : (text.length <= 64 ? 3 : 4);
  let s = maxPx;
  for (;;) {
    t.style.fontSize = s + 'px';
    if (lines() <= maxLines || s <= minPx) break;
    s -= 2;
  }
  const hc = hdr.offsetTop + hdr.offsetHeight / 2;
  box.style.top = Math.max(minTop || 140, Math.round(hc - box.offsetHeight / 2)) + 'px';
  return [s, lines(), box.offsetTop, box.offsetHeight];
}"""


def hook_title(text: str) -> str:
    """The passage's hook line as an on-screen title: no closing full stop, single spaces."""
    t = " ".join((text or "").split())
    return t[:-1] if t.endswith(".") and not t.endswith("...") else t

# Largest sizes (Arabic first, English follows at about half) that fit the box; English keeps to 4 lines.
FIT_JS = """([ar, en, arMax, arMin, enMax, enMin]) => {
  const box = document.getElementById('ayah'), a = document.getElementById('ar'), e = document.getElementById('en');
  a.innerHTML = ar; e.textContent = en || '';
  const enLines = () => e.textContent ? Math.round(e.offsetHeight / parseFloat(getComputedStyle(e).lineHeight)) : 0;
  let s = arMax;
  for (;;) {
    a.style.fontSize = s + 'px';
    let es = Math.max(enMin, Math.min(enMax, Math.round(s * 0.56)));
    e.style.fontSize = es + 'px';
    while (es > enMin && enLines() > 4) { es -= 1; e.style.fontSize = es + 'px'; }
    if (box.scrollHeight <= %d || s <= arMin) return [s, es];
    s -= 2;
  }
}""" % TEXT_MAX_H

# Centred on TEXT_CENTER_Y; a tall block whose top would reach the opening line, the story lines or the
# header above it moves down instead (never past maxBottom, the handle), so the large text never overlaps.
PLACE_JS = """([ar, en, s, es, minTop, maxBottom]) => {
  const box = document.getElementById('ayah'), a = document.getElementById('ar'), e = document.getElementById('en');
  a.innerHTML = ar; e.textContent = en || '';
  a.style.fontSize = s + 'px'; e.style.fontSize = es + 'px';
  const h = box.offsetHeight;
  let top = Math.round(%d - h / 2);
  if (top < minTop) top = Math.max(top, Math.min(minTop, maxBottom - h));
  box.style.top = top + 'px';
  return h;
}""" % TEXT_CENTER_Y
AYAH_PAD = 60  # the #ayah box's top and bottom padding (px): its text starts this far inside the box
HANDLE_TOP = 1440


# Follow-along: only word i in gold, everything else invisible, same layout; returns its box on the page.
HL_JS = """([i]) => {
  const a = document.getElementById('ar'), ws = a.querySelectorAll('.w');
  a.classList.add('hl');
  document.getElementById('en').style.visibility = 'hidden';
  document.getElementById('ayah').style.background = 'none';
  ws.forEach((w, k) => w.classList.toggle('on', k === i));
  const r = ws[i].getBoundingClientRect();
  return [r.left, r.top, r.width, r.height];
}"""
HL_OFF_JS = """() => {
  const a = document.getElementById('ar');
  a.classList.remove('hl');
  a.querySelectorAll('.w.on').forEach(w => w.classList.remove('on'));
  document.getElementById('en').style.visibility = '';
  document.getElementById('ayah').style.background = '';
}"""
PROMPT_JS = """([en, ar]) => {
  const p = document.getElementById('prompt');
  p.querySelector('.pe').textContent = en; p.querySelector('.pa').textContent = ar;
  p.style.display = 'block';
}"""


# Story lines at the top: the largest size (px) at which all lines fit STORY_MAX_H; returns the size.
STORY_MAX_H = 500
STORY_MAX, STORY_MIN = 72, 48
STORY_JS = """([lines, maxPx, minPx, maxH]) => {
  const box = document.getElementById('story');
  box.innerHTML = ''; box.style.display = 'block';
  for (const l of lines) {
    const p = document.createElement('p'), s = document.createElement('span');
    s.textContent = l; p.appendChild(s); box.appendChild(p);
  }
  let s = maxPx;
  for (;;) {
    box.querySelectorAll('p').forEach(p => p.style.fontSize = s + 'px');
    if (box.offsetHeight <= maxH || s <= minPx) break;
    s -= 2;
  }
  return s;
}"""
STORY_SHOW_JS = """([k]) => {
  document.querySelectorAll('#story p').forEach((p, i) => p.classList.toggle('dim', i >= k));
}"""
# The hadith format: a small gold source line at the top ("Sahih al-Bukhari 3149 · Sahih Muslim 1057a"),
# and under it one line of the hadith at a time, all at the largest size at which every line fits
# BEAT_MAX_H (about 3 lines), so the box ends above the verse text like the surah header does.
SRC_TOP = 140
BEAT_TOP = 202
BEAT_MAX_H = 300
BEAT_MAX, BEAT_MIN = 64, 46
BEATS_JS = """([lines, maxPx, minPx, maxH]) => {
  const box = document.getElementById('beat'), t = box.querySelector('.t');
  box.style.display = 'block';
  let s = maxPx;
  for (;;) {
    t.style.fontSize = s + 'px';
    let fits = true;
    for (const l of lines) { t.textContent = l; if (box.offsetHeight > maxH) { fits = false; break; } }
    if (fits || s <= minPx) break;
    s -= 2;
  }
  return s;
}"""
BEAT_SHOW_JS = """([text]) => { document.querySelector('#beat .t').textContent = text; }"""
SRC_JS = """([text]) => { const b = document.getElementById('src'); b.textContent = text; b.style.display = 'block'; }"""
# A short title (quiz question, reciter label...) at a given place: [english, arabic, px, top]
TITLE_JS = """([en, ar, px, top]) => {
  const box = document.getElementById('title');
  box.querySelector('.t').textContent = en; box.querySelector('.a').textContent = ar || '';
  box.querySelector('.t').style.fontSize = px + 'px'; box.querySelector('.a').style.fontSize = Math.round(px * 0.8) + 'px';
  box.style.display = 'block'; box.style.top = top + 'px';
}"""


def phrase_html(u: dict) -> str:
    """The Arabic phrase as one span per word (the ayah marker after it, outside the span)."""
    toks = u.get("tokens")
    if not toks:
        return html.escape(u["text"])
    parts = []
    for t in toks:
        piece = f'<span class="w">{html.escape(t["text"])}</span>'
        if t.get("mark"):
            piece += f'\u00a0<span class="m">{html.escape(t["mark"])}</span>'
        parts.append(piece)
    return " ".join(parts)


def render(units: list[dict], surah_ar: str, reciter_ar: str, out_dir: Path, handle: str = "",
           english: bool = True, backdrop: float = 0.34, hook: str = "", reciter_en: str = "",
           prompt: tuple[str, str] | None = None, follow_along: bool = False,
           story: list[str] | None = None, titles: dict | None = None, beats: list[str] | None = None,
           source: str = "") -> dict:
    """Writes header.png (+handle.png, +hook.png) and unit_XX.png. Returns positions for compositing.

    backdrop: darkness of the soft shade behind the text (higher on bright, busy footage).
    hook: short title shown in place of the header for the first seconds (empty = no title).
    reciter_en: the reciter's name in English under the Arabic one (people search for reciters by name).
    prompt: (English, Arabic) request for a comment, shown at the start (None = no prompt).
    follow_along: also render each word in gold, for units that know when each word is recited.
    story: short lines shown one after another at the top (the story format): one PNG per step,
           step k showing the first k+1 lines.
    titles: {name: (english, arabic, size_px, top_px)}: extra one-off lines (quiz question, reciter labels,
           end prompts), each its own PNG, timed by the caller.
    beats: the lines of a hadith (the hadith format): one PNG per line, shown one at a time, timed by
           the caller; source: the hadith's source line above them (its own PNG)."""
    from playwright.sync_api import sync_playwright

    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    page_html = PAGE.format(fonts=FONTS.as_uri(), W=W, H=H, L=TEXT_LEFT, TW=TEXT_WIDTH,
                            surah=html.escape(surah_ar), reciter=html.escape(reciter_ar), reciter_en=html.escape(reciter_en),
                            handle=html.escape(handle), B1=f"{backdrop:.2f}", B2=f"{backdrop * 0.65:.2f}",
                            PT=PROMPT_TOP, ST=SRC_TOP, BT=BEAT_TOP)
    page_file = out_dir / "overlay.html"
    page_file.write_text(page_html, encoding="utf-8")
    result = {"units": [], "header": None, "handle": None, "hook": None, "prompt": None, "story": [], "titles": {},
              "beats": [], "source": None}
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--font-render-hinting=none"])
        page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
        page.goto(page_file.as_uri())
        page.evaluate("document.fonts.ready.then(() => true)")
        page.wait_for_timeout(250)
        # header
        hdr = page.locator("#hdr")
        bb = hdr.bounding_box()
        hdr.screenshot(path=str(out_dir / "header.png"), omit_background=True)
        result["header"] = {"png": str(out_dir / "header.png"), "x": int(bb["x"]), "y": int(bb["y"])}
        above = [bb["y"] + bb["height"]]  # bottoms of what sits above the verse text (header, hook, story)
        if handle:
            hl = page.locator("#handle")
            bb = hl.bounding_box()
            hl.screenshot(path=str(out_dir / "handle.png"), omit_background=True)
            result["handle"] = {"png": str(out_dir / "handle.png"), "x": int(bb["x"]), "y": int(bb["y"])}
        if prompt:
            page.evaluate(PROMPT_JS, list(prompt))
            pr = page.locator("#prompt")
            bb = pr.bounding_box()
            pr.screenshot(path=str(out_dir / "prompt.png"), omit_background=True)
            result["prompt"] = {"png": str(out_dir / "prompt.png"), "x": int(bb["x"]), "y": int(bb["y"])}
            page.evaluate("document.getElementById('prompt').style.display='none'")
        title = hook_title(hook)
        if title:
            # measures against the header, so before hiding it; under the source line when there is one
            page.evaluate(HOOK_JS, [title, HOOK_MAX, HOOK_MIN, BEAT_TOP if beats and source else 140])
            page.evaluate("document.getElementById('hdr').style.visibility='hidden';"
                          "document.getElementById('handle').style.visibility='hidden'")
            hk = page.locator("#hook")
            bb = hk.bounding_box()
            hk.screenshot(path=str(out_dir / "hook.png"), omit_background=True)
            result["hook"] = {"png": str(out_dir / "hook.png"), "x": int(bb["x"]), "y": int(bb["y"])}
            above.append(bb["y"] + bb["height"])
            page.evaluate("document.getElementById('hook').style.display='none'")
        page.evaluate("document.getElementById('hdr').style.visibility='hidden';"
                      "document.getElementById('handle').style.visibility='hidden'")
        if story:
            page.evaluate(STORY_JS, [list(story), STORY_MAX, STORY_MIN, STORY_MAX_H])
            st = page.locator("#story")
            for k in range(len(story)):
                page.evaluate(STORY_SHOW_JS, [k + 1])
                bb = st.bounding_box()
                png = out_dir / f"story_{k}.png"
                st.screenshot(path=str(png), omit_background=True)
                result["story"].append({"png": str(png), "x": int(bb["x"]), "y": int(bb["y"])})
                above.append(bb["y"] + bb["height"])
            page.evaluate("document.getElementById('story').style.display='none'")
        if beats:
            if source:
                page.evaluate(SRC_JS, [source])
                sr = page.locator("#src")
                bb = sr.bounding_box()
                sr.screenshot(path=str(out_dir / "source.png"), omit_background=True)
                result["source"] = {"png": str(out_dir / "source.png"), "x": int(bb["x"]), "y": int(bb["y"])}
                above.append(bb["y"] + bb["height"])
                page.evaluate("document.getElementById('src').style.display='none'")
            page.evaluate(BEATS_JS, [list(beats), BEAT_MAX, BEAT_MIN, BEAT_MAX_H])
            bt = page.locator("#beat")
            for k, line in enumerate(beats):
                page.evaluate(BEAT_SHOW_JS, [line])
                bb = bt.bounding_box()
                png = out_dir / f"beat_{k}.png"
                bt.screenshot(path=str(png), omit_background=True)
                result["beats"].append({"png": str(png), "x": int(bb["x"]), "y": int(bb["y"])})
                above.append(bb["y"] + bb["height"])
            page.evaluate("document.getElementById('beat').style.display='none'")
        for name, (en, ar, px, top) in (titles or {}).items():
            page.evaluate(TITLE_JS, [en, ar, px, top])
            tl = page.locator("#title")
            bb = tl.bounding_box()
            png = out_dir / f"title_{name}.png"
            tl.screenshot(path=str(png), omit_background=True)
            result["titles"][name] = {"png": str(png), "x": int(bb["x"]), "y": int(bb["y"])}
            if top < TEXT_CENTER_Y:  # a title at the top (the quiz), not one at the bottom (the reciters ask)
                above.append(bb["y"] + bb["height"])
            page.evaluate("document.getElementById('title').style.display='none'")
        page.evaluate("document.getElementById('hdr').style.display='none';document.getElementById('handle').style.display='none'")
        texts = [(phrase_html(u), u.get("en", "") if english else "") for u in units]
        # each phrase fits on its own, but sizes stay within a narrow band per video
        fits = [page.evaluate(FIT_JS, [ar, en, AR_MAX, AR_MIN, EN_MAX, EN_MIN]) for ar, en in texts]
        floor_ar = min(f[0] for f in fits)
        floor_en = min((f[1] for f, t in zip(fits, texts) if t[1]), default=EN_MIN)
        for i, u in enumerate(units):
            ar, en = texts[i]
            s = min(fits[i][0], floor_ar + 10)
            es = min(fits[i][1], floor_en + 3)
            page.evaluate(PLACE_JS, [ar, en, s, es, round(max(above)) + 6 - AYAH_PAD, HANDLE_TOP + AYAH_PAD - 20])
            el = page.locator("#ayah")
            bb = el.bounding_box()
            png = out_dir / f"unit_{i:02d}.png"
            el.screenshot(path=str(png), omit_background=True)
            entry = {"png": str(png), "x": int(bb["x"]), "y": int(bb["y"]),
                     "start": u["start"], "end": u["end"], "size": s, "words": []}
            times = u.get("times")
            if follow_along and times and len(times) == len(u.get("tokens") or []):
                for j, (w0, w1) in enumerate(times):
                    x, y, w, h = page.evaluate(HL_JS, [j])
                    # room for the marks above and below the letters and for the glow
                    x0, y0 = max(0, int(x - 0.25 * s)), max(0, int(y - 0.45 * s))
                    x1, y1 = min(W, int(x + w + 0.25 * s) + 1), min(H, int(y + h + 0.45 * s) + 1)
                    wpng = out_dir / f"unit_{i:02d}_w{j:02d}.png"
                    page.screenshot(path=str(wpng), omit_background=True,
                                    clip={"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0})
                    entry["words"].append({"png": str(wpng), "x": x0, "y": y0, "start": w0, "end": w1})
                page.evaluate(HL_OFF_JS)
            result["units"].append(entry)
        browser.close()
    return result
