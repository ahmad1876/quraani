"""AI-made background images, free: Cloudflare Workers AI's free daily allowance (10,000 "neurons" a
day, no card needed; FLUX.1 schnell uses about 100 a picture, so about 100 pictures a day).

Each picture becomes a moving clip here: a slow camera push and drift, drawn with sub-pixel
precision so it glides instead of stepping. A video uses 2 to 7 pictures in order (a new one about
every 6 s, make.clip_count), so a parable can be told scene by scene (a seed, a shoot, seven ears of
grain).

Rules, the same as for the stock footage: no people, no animals, no faces, no writing, no symbols.
They are written into every prompt, and every picture goes through the same person and animal
detector as the footage (src/detect.py); a picture that fails is made again with another seed.

Videos with AI pictures are marked as AI-made on every platform (Buffer's aiAssisted flag and one
line in the caption): YouTube, TikTok and Meta all require it for realistic AI visuals.

Needs two repo secrets: CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN (a token with the
"Workers AI" permission). Without them this source is simply never picked.
"""
from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import random
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np

from common import CACHE, config

W, H, FPS = 1080, 1920, 30
CLIP_SEC = 14.0
MODEL = "@cf/black-forest-labs/flux-1-schnell"
STYLE = ("cinematic photograph, natural light, rich colour, high detail, vertical composition, "
         "calm and majestic, ")
RULES = (". Empty landscape or still life only: no people, no person, no hands, no faces, no animals, "
         "no birds, no insects, no writing, no letters, no logos, no symbols, no buildings.")

# A general prompt per footage mood / passage theme, for standard videos that draw an AI background
THEME_PROMPTS = {
    "jannah": ["a lush green valley with clear rivers flowing between fruit trees, soft golden light",
               "a river of clear water winding through a garden of flowers at sunrise",
               "shaded gardens under tall trees with a calm stream, light rays through leaves"],
    "akhirah": ["a vast empty desert plain under a dramatic sky at dawn",
                "storm clouds rolling over endless dunes, beams of light breaking through",
                "the sun rising over a still sea, long shadows, solemn mood"],
    "mercy": ["gentle rain falling on green hills, a rainbow in the distance",
              "morning mist lifting from a quiet lake surrounded by forest",
              "soft sunlight breaking through clouds over a wheat field"],
    "hope": ["first light of dawn over mountain peaks above a sea of clouds",
             "a single green shoot growing from cracked dry earth, warm light",
             "a path through a misty forest leading toward bright light"],
    "sabr": ["a lone tree standing firm on a windswept hill under a stormy sky",
             "waves crashing on ancient rocks at sunset",
             "a mountain peak above the clouds at blue hour"],
    "dua": ["a starry night sky over a calm desert, the milky way glowing",
            "the moon rising over quiet dunes, deep blue night",
            "candle-like warm glow of dawn on the horizon over still water"],
    "default": ["sunlight streaming through clouds over green mountains",
                "a calm turquoise lake between snowy peaks, mirror reflections",
                "golden dunes with soft ripples under a clear evening sky",
                "a waterfall in a lush canyon, mist and soft light"],
}


def configured() -> bool:
    return bool(os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip() and os.environ.get("CLOUDFLARE_API_TOKEN", "").strip())


def _cfg() -> dict:
    return config().get("ai_images") or {}


def prompts_for(theme: str, n: int, rng: random.Random) -> list[str]:
    pool = THEME_PROMPTS.get(theme) or THEME_PROMPTS["default"]
    pool = pool[:]
    rng.shuffle(pool)
    while len(pool) < n:
        pool += THEME_PROMPTS["default"]
    return pool[:n]


def image(prompt: str, seed: int, dest: Path) -> Path:
    """One picture from Cloudflare (cached by prompt and seed). The seed only names the cache file unless
    config "ai_images" has "seed": true: FLUX.1 schnell makes a new picture on every call anyway."""
    dest = Path(dest)
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    cfg = _cfg()
    model = cfg.get("model", MODEL)
    acc = os.environ["CLOUDFLARE_ACCOUNT_ID"].strip()
    url = f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/run/{model}"
    body = {"prompt": STYLE + prompt + RULES, "steps": int(cfg.get("steps", 8))}
    if cfg.get("seed"):  # FLUX.1 schnell on Workers AI refuses a seed; other models may take one
        body["seed"] = int(seed)
    if cfg.get("width") and cfg.get("height"):  # only some models take a size; FLUX.1 schnell makes 1024x1024
        body.update(width=int(cfg["width"]), height=int(cfg["height"]))
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST", headers={
        "Authorization": "Bearer " + os.environ["CLOUDFLARE_API_TOKEN"].strip(), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Cloudflare Workers AI: HTTP {e.code}: {e.read()[:300]!r}") from None
    if raw[:1] == b"{":
        data = json.loads(raw)
        img = (data.get("result") or {}).get("image")
        if not img:
            raise RuntimeError(f"Cloudflare Workers AI: no image ({str(data.get('errors'))[:300]})")
        raw = base64.b64decode(img)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(raw)
    return dest


def _has_living(png: Path) -> bool:
    try:
        import cv2
        import detect
    except Exception:
        return False
    img = cv2.imread(str(png))
    if img is None:
        return True
    return bool(detect.find_living(cv2.resize(img, (576, 1024)), threshold=0.25))


def clean_image(prompt: str, seed: int, tries: int = 3) -> tuple[Path, int]:
    """A picture for the prompt that passes the person/animal check: (path, seed used)."""
    for k in range(tries):
        s = seed + k * 7919
        key = hashlib.sha1(f"{prompt}|{s}|{_cfg().get('model', MODEL)}".encode()).hexdigest()[:16]
        p = CACHE / "ai_images" / f"{key}.png"
        image(prompt, s, p)
        if not _has_living(p):
            return p, s
        p.unlink(missing_ok=True)
    raise RuntimeError(f"no clean picture for: {prompt[:60]}")


def animate(png: Path, dest: Path, seed: int, duration: float = CLIP_SEC) -> Path:
    """A slow camera move over the picture: push in (or out) with a gentle drift."""
    import cv2
    dest = Path(dest)
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    rng = random.Random(seed)
    img = cv2.cvtColor(cv2.imread(str(png)), cv2.COLOR_BGR2RGB)
    ih, iw = img.shape[:2]
    # cover a frame a little bigger than the video, so the move never shows an edge
    scale = max(W * 1.12 / iw, H * 1.12 / ih)
    big = cv2.resize(img, (int(iw * scale), int(ih * scale)), interpolation=cv2.INTER_LANCZOS4)
    blur = cv2.GaussianBlur(big, (0, 0), 1.2)
    big = cv2.addWeighted(big, 1.35, blur, -0.35, 0)  # a little sharpening after the upscale
    bh, bw = big.shape[:2]
    z0, z1 = (1.0, 1.08) if rng.random() < 0.7 else (1.08, 1.0)
    dx, dy = rng.uniform(-0.04, 0.04) * W, rng.uniform(-0.03, 0.03) * H
    n = int(duration * FPS)
    tmp = dest.with_suffix(".part.mp4")
    dest.parent.mkdir(parents=True, exist_ok=True)
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "17",
                            "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(tmp)], stdin=subprocess.PIPE)
    try:
        for k in range(n):
            u = k / max(1, n - 1)
            e = 0.5 - 0.5 * math.cos(math.pi * u)  # ease in and out
            z = z0 + (z1 - z0) * e
            s = z * max(W / bw, H / bh) * 1.0
            cx, cy = bw / 2 + dx * (e - 0.5), bh / 2 + dy * (e - 0.5)
            m = np.array([[s, 0, W / 2 - s * cx], [0, s, H / 2 - s * cy]], np.float32)
            frame = cv2.warpAffine(big, m, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
            enc.stdin.write(frame.tobytes())
        enc.stdin.close()
        if enc.wait() != 0:
            raise RuntimeError("ffmpeg could not encode the AI clip")
    except Exception:
        enc.kill()
        tmp.unlink(missing_ok=True)
        raise
    tmp.replace(dest)
    return dest


def clips(prompts: list[str], seed: int, theme: str = "ai") -> list[dict]:
    """One moving clip per prompt, in order. Raises if Cloudflare is not set up or a picture fails."""
    if not configured():
        raise RuntimeError("AI pictures need CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN")
    out = []
    for i, prompt in enumerate(prompts):
        png, used = clean_image(prompt, seed + i * 101)
        cid = f"ai:{png.stem}"
        dest = CACHE / "footage" / f"ai_{png.stem}.mp4"
        animate(png, dest, used)
        out.append({"path": str(dest), "duration": CLIP_SEC, "source": "ai", "id": cid, "credit": "", "url": "",
                    "theme": theme, "prompt": prompt})
    return out
