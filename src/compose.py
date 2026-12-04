"""Assemble background clips, text overlays and recitation into a clean 9:16 MP4."""
from __future__ import annotations

import random
from pathlib import Path

import numpy as np
from PIL import Image

from common import CACHE, run

W, H, FPS = 1080, 1920, 30
XF = 0.4  # crossfade between background clips (December 2026: 0.8 s; shots now change about every 5 s)
# The first shot opens a little zoomed in and eases back to full frame, so the first second of the
# video moves: on a feed of Shorts a still first frame reads as a photo and is swiped past.
REVEAL_S, REVEAL_ZOOM = 1.4, 0.12
MIN_SHOT = 2.8  # no background shot is shorter than this (s)
HOOK_END = 3.2   # the hook title is on screen until here (s), then the header takes its place
HOOK_FADE = 0.5
PROMPT_IN, PROMPT_OUT = 0.6, 6.5  # the comment prompt fades in and out at these times (s)
WORD_LEAD = 0.04  # a word turns gold just before the reciter starts it
WORD_HOLD = 0.6   # a pause shorter than this keeps the word gold until the next one starts


def word_windows(unit: dict, first: bool, last: bool) -> list[tuple[dict, float, float]]:
    """(word, start, end) for the follow-along highlight inside one phrase, clear of its fades."""
    words = unit.get("words") or []
    d = unit["end"] - unit["start"]
    lo = unit["start"] + (0.0 if first else min(0.28, d / 4))
    hi = unit["end"] - (0.6 if last else min(0.22, d / 4) + 0.02)
    out = []
    for j, w in enumerate(words):
        nxt = words[j + 1]["start"] - WORD_LEAD if j + 1 < len(words) else None
        end = nxt if nxt is not None and nxt - w["end"] < WORD_HOLD else w["end"] + 0.2
        s, e = max(lo, w["start"] - WORD_LEAD), min(hi, end)
        if e - s >= 0.08:
            out.append((w, s, e))
    return out


def grade_png() -> Path:
    """Soft darkening so white text stays readable on bright skies."""
    p = CACHE / "grade_v4.png"
    if p.exists():
        return p
    y = np.linspace(0, 1, H)[:, None]
    x = np.linspace(-1, 1, W)[None, :]
    # lighter than before: smaller text needs less help, so more of the scenery shows
    top = np.clip(1 - y / 0.30, 0, 1) ** 1.6 * 0.45
    bottom = np.clip((y - 0.72) / 0.28, 0, 1) ** 1.4 * 0.42
    cy = 900 / H
    radial = np.exp(-(((x / 1.1) ** 2) + ((y - cy) / 0.19) ** 2)) * 0.30
    base = 0.10
    a = np.clip(base + top + bottom + radial, 0, 0.8)
    rgba = np.zeros((H, W, 4), dtype=np.uint8)
    rgba[..., 3] = (a * 255).astype(np.uint8)
    p.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgba, "RGBA").save(p)
    return p


def clip_luma(path: str) -> float:
    """Average brightness (0-1) of a clip from a few small frames."""
    import subprocess
    try:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vf", "fps=1,scale=64:114,format=gray",
                              "-frames:v", "8", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
        return float(np.frombuffer(raw, dtype=np.uint8).mean() / 255) if raw else 0.4
    except Exception:
        return 0.4


def clip_texture(path: str) -> tuple[float, float]:
    """(brightness, busyness) of the area behind the text, from a few small frames.
    Busyness is the mean pixel-to-pixel change: leaves and branches score high, sky and sand low."""
    import subprocess
    try:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vf",
                              "fps=1,scale=180:320:force_original_aspect_ratio=increase,crop=180:320,format=gray",
                              "-frames:v", "6", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
        a = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 320, 180).astype(np.float32) / 255
        mid = a[:, 110:210, 20:160]
        busy = (np.abs(np.diff(mid, axis=1)).mean() + np.abs(np.diff(mid, axis=2)).mean()) / 2
        return float(mid.mean()), float(busy)
    except Exception:
        return 0.45, 0.03


def text_shade(clip_paths: list[str]) -> float:
    """How dark the soft shade behind the text should be for these clips."""
    tex = [clip_texture(p) for p in clip_paths] or [(0.45, 0.03)]
    busy = max(t[1] for t in tex)
    bright = max(t[0] for t in tex)
    if busy > 0.06:
        return 0.46
    if busy > 0.025:
        return 0.32
    return 0.28 if bright > 0.55 else 0.18


def reveal_filter(seconds: float = REVEAL_S, zoom: float = REVEAL_ZOOM) -> str:
    """A zoom from (1 + zoom)x to 1x over the first `seconds`, eased out (fast, then slow). The
    perspective filter samples between pixels, so the move is smooth (zoompan steps by whole pixels and
    shakes). After `seconds` the frame is the full picture."""
    z = f"({1 + zoom:.3f}-{zoom:.3f}*(1-pow(1-min(1,on/{FPS}/{seconds:.2f}),3)))"
    lo_x, hi_x = f"W/2-W/(2*{z})", f"W/2+W/(2*{z})"
    lo_y, hi_y = f"H/2-H/(2*{z})", f"H/2+H/(2*{z})"
    return (f"perspective=x0='{lo_x}':y0='{lo_y}':x1='{hi_x}':y1='{lo_y}':x2='{lo_x}':y2='{hi_y}':"
            f"x3='{hi_x}':y3='{hi_y}':interpolation=linear:eval=frame")


def tone(luma: float) -> str:
    """Per-clip tone so dark night/forest clips are lifted and bright skies are calmed."""
    if luma < 0.16:
        return "eq=gamma=1.28:brightness=0.03:saturation=1.05"
    if luma < 0.28:
        return "eq=gamma=1.12:brightness=0.01:saturation=1.0"
    if luma > 0.58:
        return "eq=contrast=1.03:saturation=0.92:brightness=-0.08"
    if luma > 0.44:
        return "eq=contrast=1.03:saturation=0.94:brightness=-0.05"
    return "eq=contrast=1.04:saturation=0.95:brightness=-0.02"


def plan_cuts(duration: float, unit_starts: list[float], n: int) -> list[float]:
    """Visible length of each background clip, switching near phrase changes."""
    if n <= 1:
        return [duration]
    cuts, last = [], 0.0
    for k in range(1, n):
        target = duration * k / n
        cands = [s for s in unit_starts if last + MIN_SHOT < s < duration - MIN_SHOT]
        c = min(cands, key=lambda s: abs(s - target)) if cands else target
        if abs(c - target) > duration / (2 * n):
            c = target
        hi = duration - MIN_SHOT * (n - k)  # room for the shots still to come
        if last + MIN_SHOT <= hi:
            c = min(max(c, last + MIN_SHOT), hi)
        cuts.append(c)
        last = c
    edges = [0.0] + cuts + [duration]
    return [edges[i + 1] - edges[i] for i in range(n)]


def build(clips: list[dict], audio_wav: Path, ov: dict, out_mp4: Path, duration: float,
          seed: int = 0, preset: str = "medium", small: bool = False) -> Path:
    """small: a lighter encode for the 3-minute videos, so the file stays under GitHub's 100 MB limit."""
    rng = random.Random(seed)
    unit_starts = [u["start"] for u in ov["units"]]
    segs = plan_cuts(duration, unit_starts, len(clips))
    args = ["ffmpeg", "-v", "error", "-y"]
    fl = []
    # background inputs
    for i, (c, s) in enumerate(zip(clips, segs)):
        need = s + (XF if i < len(clips) - 1 else 0) + 0.1
        src = float(c["duration"])
        speed = max(1.0, need / max(src - 0.3, 0.5))
        loop = speed > 2.0
        if loop:
            speed = 1.6
            args += ["-stream_loop", "-1"]
        span = need / speed
        start = 0.0 if loop or src - span <= 0.3 else rng.uniform(0, max(0.0, src - span - 0.2))
        args += ["-i", c["path"]]
        reveal = f"{reveal_filter()}," if i == 0 and s > REVEAL_S + 0.5 else ""
        fl.append(
            f"[{i}:v]trim=start={start:.3f}:duration={span:.3f},setpts=(PTS-STARTPTS)*{speed:.4f},"
            f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},fps={FPS},setsar=1,"
            f"{reveal}{tone(clip_luma(c['path']))},format=yuv420p[b{i}]"
        )
    n = len(clips)
    last = "b0"
    acc = segs[0]
    for i in range(1, n):
        fl.append(f"[{last}][b{i}]xfade=transition=fade:duration={XF}:offset={acc:.3f}[x{i}]")
        last = f"x{i}"
        acc += segs[i]
    idx = n
    args += ["-i", str(grade_png())]
    fl.append(f"[{last}][{idx}:v]overlay=0:0:format=auto,format=yuv420p[g]")
    idx += 1
    cur = "g"
    hdr = ov["header"]
    hook = ov.get("hook")
    # extra overlays that show for a set time: story lines, the quiz question, reciter labels, end prompts
    for k, tm in enumerate(ov.get("timed") or []):
        s, e = max(0.0, tm["start"]), min(duration, tm["end"])
        if e - s < 0.3:
            continue
        fin, fout = tm.get("fade_in", 0.35), tm.get("fade_out", 0.35)
        args += ["-loop", "1", "-framerate", str(FPS), "-t", f"{e - s:.3f}", "-i", tm["png"]]
        chain = f"[{idx}:v]format=rgba"
        if fin and s > 0:
            chain += f",fade=t=in:st=0:d={fin:.2f}:alpha=1"
        if fout and e < duration - 0.05:
            chain += f",fade=t=out:st={max(0.0, e - s - fout):.3f}:d={fout:.2f}:alpha=1"
        chain += f",setpts=PTS-STARTPTS+{s:.3f}/TB[t{k}]"
        fl.append(chain)
        fl.append(f"[{cur}][t{k}]overlay={tm['x']}:{tm['y']}:eof_action=pass[tt{k}]")
        cur = f"tt{k}"
        idx += 1
    if ov.get("header_from") is not None and hdr:
        # the header comes in late (the story format, or the answer of the surah quiz)
        h0 = float(ov["header_from"])
        if hook and duration > HOOK_END + 2:
            args += ["-loop", "1", "-framerate", str(FPS), "-t", f"{HOOK_END:.2f}", "-i", hook["png"]]
            fl.append(f"[{idx}:v]format=rgba,fade=t=out:st={HOOK_END - HOOK_FADE:.2f}:d={HOOK_FADE:.2f}:alpha=1[hk]")
            fl.append(f"[{cur}][hk]overlay={hook['x']}:{hook['y']}:eof_action=pass[k0]")
            cur = "k0"
            idx += 1
        args += ["-loop", "1", "-framerate", str(FPS), "-t", f"{max(0.5, duration - h0 + 0.5):.3f}", "-i", hdr["png"]]
        fl.append(f"[{idx}:v]format=rgba,fade=t=in:st=0:d={HOOK_FADE:.2f}:alpha=1,setpts=PTS-STARTPTS+{h0:.3f}/TB[hd]")
        fl.append(f"[{cur}][hd]overlay={hdr['x']}:{hdr['y']}:eof_action=pass[h0]")
    elif not hdr:  # no fixed header (the quiz, several reciters): the hook alone, the rest is timed
        if hook and duration > HOOK_END + 2:
            args += ["-loop", "1", "-framerate", str(FPS), "-t", f"{HOOK_END:.2f}", "-i", hook["png"]]
            fl.append(f"[{idx}:v]format=rgba,fade=t=out:st={HOOK_END - HOOK_FADE:.2f}:d={HOOK_FADE:.2f}:alpha=1[hk]")
            fl.append(f"[{cur}][hk]overlay={hook['x']}:{hook['y']}:eof_action=pass[k0]")
            cur = "k0"
            idx += 1
        fl.append(f"[{cur}]null[h0]")
        idx -= 1  # no input was added for the header
    elif hook and duration > HOOK_END + 2:
        # hook title first (on the cover and the first seconds), then the surah/reciter header fades in
        args += ["-loop", "1", "-framerate", str(FPS), "-t", f"{HOOK_END:.2f}", "-i", hook["png"]]
        fl.append(f"[{idx}:v]format=rgba,fade=t=out:st={HOOK_END - HOOK_FADE:.2f}:d={HOOK_FADE:.2f}:alpha=1[hk]")
        fl.append(f"[{cur}][hk]overlay={hook['x']}:{hook['y']}:eof_action=pass[k0]")
        cur = "k0"
        idx += 1
        args += ["-loop", "1", "-framerate", str(FPS), "-t", f"{duration + 0.5:.3f}", "-i", hdr["png"]]
        fl.append(f"[{idx}:v]format=rgba,fade=t=in:st={HOOK_END - HOOK_FADE * 0.6:.2f}:d={HOOK_FADE:.2f}:alpha=1[hd]")
        fl.append(f"[{cur}][hd]overlay={hdr['x']}:{hdr['y']}:eof_action=pass[h0]")
    else:
        args += ["-i", hdr["png"]]
        # a single still frame; overlay repeats it for the whole video (visible from frame 0 for the cover)
        fl.append(f"[{cur}][{idx}:v]overlay={hdr['x']}:{hdr['y']}:eof_action=repeat[h0]")
    cur = "h0"
    idx += 1
    pr = ov.get("prompt")
    p_out = min(PROMPT_OUT, duration - 0.8)
    if pr and p_out - PROMPT_IN > 2.0:
        args += ["-loop", "1", "-framerate", str(FPS), "-t", f"{p_out:.3f}", "-i", pr["png"]]
        fl.append(f"[{idx}:v]format=rgba,fade=t=in:st={PROMPT_IN:.2f}:d=0.35:alpha=1,"
                  f"fade=t=out:st={p_out - 0.4:.3f}:d=0.4:alpha=1[pm]")
        fl.append(f"[{cur}][pm]overlay={pr['x']}:{pr['y']}:eof_action=pass[p0]")
        cur = "p0"
        idx += 1
    if ov.get("handle"):
        hl = ov["handle"]
        args += ["-i", hl["png"]]
        fl.append(f"[{cur}][{idx}:v]overlay={hl['x']}:{hl['y']}:eof_action=repeat[hh]")
        cur = "hh"
        idx += 1
    for k, u in enumerate(ov["units"]):
        d = max(0.3, u["end"] - u["start"])
        fin = min(0.28, d / 4)
        fout = min(0.22, d / 4)
        is_last = k == len(ov["units"]) - 1
        args += ["-loop", "1", "-framerate", str(FPS), "-t", f"{d:.3f}", "-i", u["png"]]
        chain = f"[{idx}:v]format=rgba"
        if k > 0:  # first phrase is fully visible on frame 0 (cover + hook)
            chain += f",fade=t=in:st=0:d={fin:.2f}:alpha=1"
        if not is_last:
            chain += f",fade=t=out:st={d - fout:.3f}:d={fout:.2f}:alpha=1"
        else:
            chain += f",fade=t=out:st={max(0.0, d - 0.6):.3f}:d=0.6:alpha=1"
        chain += f",setpts=PTS-STARTPTS+{u['start']:.3f}/TB[u{k}]"
        fl.append(chain)
        fl.append(f"[{cur}][u{k}]overlay={u['x']}:{u['y']}:eof_action=pass[o{k}]")
        cur = f"o{k}"
        idx += 1
        # follow-along: each word in gold while it is recited
        for j, (w, ws, we) in enumerate(word_windows(u, k == 0, is_last)):
            args += ["-loop", "1", "-framerate", str(FPS), "-t", f"{we - ws:.3f}", "-i", w["png"]]
            fl.append(f"[{idx}:v]format=rgba,setpts=PTS-STARTPTS+{ws:.3f}/TB[w{k}_{j}]")
            fl.append(f"[{cur}][w{k}_{j}]overlay={w['x']}:{w['y']}:eof_action=pass[ow{k}_{j}]")
            cur = f"ow{k}_{j}"
            idx += 1
    fl.append(f"[{cur}]trim=duration={duration:.3f},setpts=PTS-STARTPTS,format=yuv420p[vout]")
    args += ["-i", str(audio_wav)]
    aidx = idx
    filter_path = out_mp4.with_suffix(".filter.txt")
    filter_path.write_text(";\n".join(fl), encoding="utf-8")
    args += [
        "-filter_complex_script", str(filter_path),
        "-map", "[vout]", "-map", f"{aidx}:a",
        "-c:v", "libx264", "-preset", preset, "-crf", "21" if small else "18", "-profile:v", "high", "-level:v", "4.2",
        "-pix_fmt", "yuv420p", "-r", str(FPS), "-g", "60", "-maxrate", "3.6M" if small else "8M",
        "-bufsize", "7M" if small else "16M",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-t", f"{duration:.3f}", "-movflags", "+faststart",
        # clean file: no tool tags, no encoder banners, no metadata of any kind
        "-map_metadata", "-1", "-map_chapters", "-1", "-fflags", "+bitexact",
        "-flags:v", "+bitexact", "-flags:a", "+bitexact", "-bsf:v", "filter_units=remove_types=6",
        "-metadata:s:v", "handler_name=", "-metadata:s:a", "handler_name=", "-metadata:s:v", "encoder=",
        "-metadata:s:v", "language=und", "-metadata:s:a", "language=und",
        str(out_mp4),
    ]
    run(args)
    filter_path.unlink(missing_ok=True)
    return out_mp4
