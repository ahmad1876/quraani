"""Add NASA space footage to the footage library (catalog/footage.json).

NASA's own footage is public domain: free to use, no credit needed (do not use the NASA logo or
suggest NASA endorses us). The 4K Space Station compilations are long (about 50 minutes), so we
never download them whole: each clip is a short window cut straight from NASA's server at render
time (src/footage.py, "ss" and "crop_x" in the library entry).

For each start time given, this script:
  1. finds the longest stretch near it with no scene cut (ffmpeg scene detection),
  2. checks the vertical crop 2 frames per second for people and animals (src/detect.py),
  3. writes a library entry, skipping clips that are already in the library.

  python scripts/nasa_footage.py exp65 earth-from-space 465 495 1155
  python scripts/nasa_footage.py exp65 aurora 135 2445 --crop 0.6
  python scripts/nasa_footage.py --sheet exp65 135 465   # contact sheet of the vertical crops, to look at
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import footage  # noqa: E402
from common import CACHE, CATALOG, save_json  # noqa: E402

BASE = "https://images-assets.nasa.gov/video"
# 4K (4096x2160) Space Station compilations: short name -> NASA id
SOURCES = {
    "exp65": "jsc2022m000172_Earth_in_4K_Expedition_65_Edition",
    "exp67": "jsc2023m000111_Earth_in_4K_Space_Station_Expedition_67_68_Edition",
    "earthday21": "jsc2021m000138_4K_Earth_Views_Extended_Cut_for_Earth_Day_ 2021_210422-4KMP4",
}
WINDOW = 24.0     # look this far around each start time for a clean stretch
MIN_LEN = 8.0
MAX_LEN = 16.0


def source_url(name: str) -> str:
    nid = SOURCES[name]
    return f"{BASE}/{nid}/{nid}~orig.mp4".replace(" ", "%20")


def page_url(name: str) -> str:
    return "https://images.nasa.gov/details/" + SOURCES[name].replace(" ", "%20")


FPS = 4  # frames per second looked at when finding shot changes


def frames(url: str, t0: float, dur: float):
    """Small grey frames, FPS a second, from t0 for dur seconds."""
    import numpy as np
    w, h = 96, 54
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t0:.2f}", "-t", f"{dur:.2f}", "-i", url, "-an",
                          "-vf", f"fps={FPS},scale={w}:{h},format=gray", "-f", "rawvideo", "-"],
                         capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.uint8).reshape(-1, h, w).astype(np.float32)


def boundaries(f) -> list[bool]:
    """For each frame: True where it belongs to a change of shot. The station moves all the time, so
    a change is measured against the window's own usual motion: a jump much bigger than usual (a cut),
    a frame much darker than usual (a dip to black between shots), or brightness moving fast (a fade)."""
    import numpy as np
    n = len(f)
    bright = f.reshape(n, -1).mean(axis=1)
    step = np.array([0.0] + [float(np.abs(f[k] - f[k - 1]).mean()) for k in range(1, n)])
    usual_step = float(np.median(step[1:])) if n > 1 else 0.0
    usual_bright = float(np.median(bright))
    out = []
    for k in range(n):
        jump = k > 0 and step[k] > max(8.0, 3.0 * usual_step)
        dark = bright[k] < 0.45 * usual_bright
        fade = k >= FPS and abs(bright[k] - bright[k - FPS]) / max(10.0, bright[k - FPS]) > 0.3
        out.append(bool(jump or dark or fade))
    return out


def clean_window(url: str, start: float) -> tuple[float, float] | None:
    """(start, length) of a stretch of one shot around `start`, at most MAX_LEN long: the longest
    run with no shot change, and inside it the brightest MAX_LEN seconds."""
    import numpy as np
    t0 = max(0.0, start - WINDOW / 2)
    f = frames(url, t0, WINDOW)
    if not len(f):
        return None
    bad = boundaries(f)
    margin = FPS  # keep a second clear of any change
    ok = [not any(bad[max(0, k - margin):k + margin + 1]) for k in range(len(f))]
    runs, a = [], None
    for k, good in enumerate(ok + [False]):
        if good and a is None:
            a = k
        elif not good and a is not None:
            runs.append((a, k))
            a = None
    if not runs:
        return None
    a, b = max(runs, key=lambda r: r[1] - r[0])
    if (b - a) / FPS < MIN_LEN:
        return None
    span = min(b - a, int(MAX_LEN * FPS))
    bright = f.reshape(len(f), -1).mean(axis=1)
    best = max(range(a, b - span + 1), key=lambda s: float(np.mean(bright[s:s + span])))
    return round(t0 + best / FPS, 2), round(span / FPS, 2)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("source", choices=sorted(SOURCES))
    ap.add_argument("theme", nargs="?", default="earth-from-space")
    ap.add_argument("times", nargs="*", type=float)
    ap.add_argument("--crop", type=float, default=0.5, help="where the vertical crop sits: 0 left, 0.5 centre, 1 right")
    ap.add_argument("--score", type=int, default=3)
    ap.add_argument("--sheet", action="store_true", help="only make a contact sheet of the crops")
    args = ap.parse_args()
    url = source_url(args.source)
    lib_path = CATALOG / "footage.json"
    lib = json.loads(lib_path.read_text(encoding="utf-8"))
    have = {c["id"] for c in lib}
    added = 0
    for t in args.times:
        win = clean_window(url, t)
        if not win:
            print(f"{t:>7.0f}: no clean stretch of {MIN_LEN:.0f} s", flush=True)
            continue
        ss, length = win
        cid = f"nasa:{args.source}:{int(ss)}"
        entry = {"id": cid, "src": "nasa", "theme": args.theme, "url": url, "page": page_url(args.source),
                 "credit": "", "ss": ss, "duration": length, "crop_x": args.crop, "w": 4096, "h": 2160,
                 "score": args.score, "ok": True}
        dest = CACHE / "footage" / (cid.replace(":", "_") + ".mp4")
        footage.fetch(entry, dest)
        if args.sheet:
            out = ROOT / "out" / f"{cid.replace(':', '_')}.jpg"
            out.parent.mkdir(exist_ok=True)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(dest), "-vf",
                            f"fps=3/{length:.2f},scale=270:480,tile=3x1", "-frames:v", "1", str(out)], check=True)
            print(f"{t:>7.0f}: {cid} {length:.1f} s -> {out}", flush=True)
            continue
        if footage.frames_have_living_in_video(str(dest)):
            print(f"{t:>7.0f}: {cid} has a person or animal, skipped", flush=True)
            continue
        entry["screened"] = True
        if cid in have:
            print(f"{t:>7.0f}: {cid} already in the library", flush=True)
            continue
        lib.append(entry)
        have.add(cid)
        added += 1
        print(f"{t:>7.0f}: added {cid} ({length:.1f} s, {args.theme})", flush=True)
    if added:
        save_json(lib_path, lib)
    print(f"{added} clip(s) added")
    return 0


if __name__ == "__main__":
    sys.exit(main())
