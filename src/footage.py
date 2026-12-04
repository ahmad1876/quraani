"""Real nature footage for backgrounds.

Default source: catalog/footage.json, a library of free stock clips (Pexels and
Mixkit) that were screened for people, animals and symbols. Each video uses one
mood (theme); clips with a higher "score" (3 breathtaking, 2 strong, 1 calm) are
picked more often and the best one opens the video. Clips are streamed from the
original free CDNs on demand; nothing is re-hosted. Optional sources: a local
folder (QURAANI_LOCAL_FOOTAGE) or the Pexels API (PEXELS_API_KEY).

Every clip goes through a small person/animal detector before first use.
"""
from __future__ import annotations

import json
import os
import random
import re
import subprocess
import urllib.parse
from collections import defaultdict
from pathlib import Path

from common import CACHE, CATALOG, download, ffprobe_duration, http_get, load_json, save_json

BLOCK = re.compile(
    r"\b(man|men|woman|women|person|people|girl|boy|child|children|kid|baby|couple|family|friends|"
    r"hiker|hiking|tourist|traveler|traveller|surfer|swimmer|skier|snowboard|climber|runner|cyclist|"
    r"biker|rider|fisherman|farmer|worker|crowd|silhouette|hand|hands|feet|foot|face|portrait|selfie|"
    r"model|dancer|dance|yoga|bikini|swimsuit|wedding|bride|"
    r"dog|cat|bird|birds|horse|cow|cattle|sheep|goat|camel|deer|elk|fish|whale|dolphin|seal|bear|"
    r"duck|swan|eagle|seagull|gull|butterfly|bee|insect|animal|animals|wildlife|pet|lion|elephant|"
    r"church|cross|temple|buddha|statue|idol|pagoda|shrine|christmas|halloween|cemetery|grave|"
    r"wine|beer|alcohol|cocktail|bar|party|club|car|cars|traffic|road|highway|city|street|flag)\b",
    re.I,
)

PEXELS = "https://api.pexels.com/videos/search"
QUERIES = ["clouds timelapse", "sunset clouds", "foggy mountains", "misty forest", "waterfall", "ocean waves aerial",
           "calm lake", "desert dunes", "night sky stars", "snowy mountains", "green hills", "storm clouds"]


class Clip(dict):
    """{'path', 'duration', 'source', 'id', 'credit', 'url', 'theme'}"""


def _history_ids(history: list[dict]) -> set[str]:
    return {c for h in history for c in h.get("clips", [])}


VISUALS = ("stock", "nasa", "pattern", "ai")
VISUAL_PRIOR = {"stock": 1.0, "nasa": 1.2, "pattern": 0.3, "ai": 1.0}
SOURCES = {"stock": ("pexels", "mixkit"), "nasa": ("nasa",)}


def available_visuals(cfg: dict | None = None) -> list[str]:
    """Background sources that can be used right now: AI pictures only once Cloudflare is set up,
    and any source can be switched off with a weight of 0 in config "visuals"."""
    from common import config
    import ai_visuals
    cfg = cfg if cfg is not None else config()
    prior = {**VISUAL_PRIOR, **(cfg.get("visuals") or {})}
    out = [v for v in VISUALS if float(prior.get(v, 0)) > 0]
    if not ai_visuals.configured():
        out = [v for v in out if v != "ai"]
    return out or ["stock"]


def choose_visual(rng: random.Random, cfg: dict | None = None, allowed: list[str] | None = None) -> str:
    """Which background source the next video uses. Starts from config "visuals" (or VISUAL_PRIOR),
    then follows what does well: our own post stats (factor "visual") and the Gemini research priors.
    Every source keeps at least a 10% chance, so the learning never stops."""
    from common import config
    cfg = cfg if cfg is not None else config()
    allowed = allowed or available_visuals(cfg)
    prior = {**VISUAL_PRIOR, **(cfg.get("visuals") or {})}
    try:
        import stats
        learned = stats.weights().get("visual", {})
    except Exception:
        learned = {}
    try:
        import research
        hinted = research.priors().get("visual", {})
    except Exception:
        hinted = {}
    w = {v: float(prior.get(v, 1.0)) * float(learned.get(v, 1.0)) * float(hinted.get(v, 1.0)) for v in allowed}
    total = sum(w.values()) or 1.0
    floor = min(0.10, 1.0 / len(w))
    p = {v: floor + (1 - floor * len(w)) * w[v] / total for v in w}
    r, acc = rng.random(), 0.0
    for v in allowed:
        acc += p[v]
        if r <= acc:
            return v
    return allowed[-1]


def pick_clips(n: int, min_len: float, history: list[dict], *, seed: int | None = None,
               local_dir: str | None = None, visual: str = "stock", theme: str = "",
               prompts: list[str] | None = None) -> list[Clip]:
    """n background clips from one source (see VISUALS). prompts: the scenes for AI pictures, in order
    (the parable format); otherwise AI pictures follow the passage theme."""
    rng = random.Random(seed)
    used = _history_ids(history[-60:])
    local_dir = local_dir or os.environ.get("QURAANI_LOCAL_FOOTAGE")
    if local_dir:
        return _local(n, min_len, used, rng, Path(local_dir))
    if visual == "pattern":
        import procedural
        out = []
        for c in procedural.entries(n, rng):
            dest = CACHE / "footage" / (c["id"].replace(":", "_") + ".mp4")
            fetch(c, dest)
            out.append(Clip(path=str(dest), duration=c["duration"], source="pattern", id=c["id"], credit="",
                            url="", theme=c["theme"]))
        return out
    if visual == "ai":
        import ai_visuals
        prompts = prompts or ai_visuals.prompts_for(theme, n, rng)
        return [Clip(**c) for c in ai_visuals.clips(prompts, seed or 0, theme=theme or "ai")]
    if (CATALOG / "footage.json").exists():
        recent_themes = [h.get("footage_theme") for h in history[-3:] if h.get("footage_theme")]
        return _from_manifest(n, min_len, used, rng, recent_themes, SOURCES.get(visual, SOURCES["stock"]))
    key = os.environ.get("PEXELS_API_KEY", "").strip()
    if key:
        return _pexels(n, min_len, used, rng, key)
    raise RuntimeError("No footage source: catalog/footage.json is missing")


# ------------------------------------------------------------------ library --
def clips_by_ids(ids: list[str]) -> list[Clip]:
    """The given library clips, in order (used to re-render a video with the same footage)."""
    lib = {c["id"]: c for c in json.loads((CATALOG / "footage.json").read_text(encoding="utf-8"))}
    out = []
    for cid in ids:
        if cid.startswith("pattern:"):  # made in code: the id says how to make it again
            import procedural
            c = procedural.entry(cid)
            dest = CACHE / "footage" / (cid.replace(":", "_") + ".mp4")
            fetch(c, dest)
            out.append(Clip(path=str(dest), duration=c["duration"], source="pattern", id=cid, credit="", url="",
                            theme=c["theme"]))
            continue
        if cid.startswith("ai:"):  # AI clips can only be reused from the cache
            dest = CACHE / "footage" / f"ai_{cid[3:]}.mp4"
            if not dest.exists():
                raise RuntimeError(f"AI clip {cid} is no longer in the cache")
            out.append(Clip(path=str(dest), duration=ffprobe_duration(dest), source="ai", id=cid, credit="",
                            url="", theme="ai"))
            continue
        c = lib.get(cid)
        if not c:
            raise RuntimeError(f"clip {cid} is not in the footage library")
        dest = CACHE / "footage" / (cid.replace(":", "_") + ".mp4")
        fetch(c, dest)
        out.append(Clip(path=str(dest), duration=float(c.get("duration") or ffprobe_duration(dest)),
                        source=c.get("src", ""), id=cid, credit=c.get("credit", ""), url=c.get("page", ""),
                        theme=c["theme"]))
    return out


def fetch(c: dict, dest: Path) -> Path:
    """Put a library clip in the cache, ready for compose.build.
    Most clips are whole files on a free CDN. NASA clips ("ss" set) are short windows of long 4K
    landscape videos: only that window is read from NASA's server (ffmpeg seeks over HTTP), cropped
    to 9:16 at "crop_x" (0 left, 0.5 centre, 1 right) and stored as a 1080x1920 file.
    Generated clips (src "pattern") are made on this machine (src/procedural.py)."""
    dest = Path(dest)
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    if c.get("src") == "pattern":
        import procedural
        return procedural.render(c, dest)
    if c.get("ss") is None:
        return download(c["url"], dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part.mp4")
    x = min(1.0, max(0.0, float(c.get("crop_x", 0.5))))
    last = None
    for attempt in range(3):
        try:
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{float(c['ss']):.3f}", "-t",
                            f"{float(c['duration']):.3f}", "-i", c["url"], "-an", "-vf",
                            f"crop=trunc(ih*9/16/2)*2:ih:trunc((iw-ih*9/16)*{x:.3f}/2)*2:0,"
                            "scale=1080:1920:flags=lanczos,setsar=1",
                            "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p",
                            "-movflags", "+faststart", str(tmp)], capture_output=True, check=True, timeout=600)
            tmp.replace(dest)
            return dest
        except Exception as e:  # a slow or dropped connection to NASA: try again
            last = e
            tmp.unlink(missing_ok=True)
    raise RuntimeError(f"could not cut {c['id']} from {c['url']}: {last}")


def _bad_ids() -> set[str]:
    return set(load_json(CACHE / "footage_rejected.json", []) or [])


def _mark_bad(cid: str) -> None:
    bad = sorted(_bad_ids() | {cid})
    save_json(CACHE / "footage_rejected.json", bad)


def _weight(c: dict) -> float:
    """score 3 = breathtaking, 2 = strong, 1 = calm filler (default)."""
    return {3: 3.0, 2: 1.7}.get(int(c.get("score", 1)), 1.0)


def _weighted_order(items: list, weights: list[float], rng: random.Random) -> list:
    """Random order in which heavier items tend to come first (weighted sampling without replacement)."""
    keyed = sorted(((rng.random() ** (1.0 / max(w, 1e-6)), k) for k, w in enumerate(weights)), reverse=True)
    return [items[k] for _, k in keyed]


def _from_manifest(n, min_len, used, rng, recent_themes, sources=("pexels", "mixkit")) -> list[Clip]:
    lib = [c for c in json.loads((CATALOG / "footage.json").read_text(encoding="utf-8"))
           if c.get("ok", True) and c.get("src", "pexels") in sources]
    bad = _bad_ids()
    by_theme: dict[str, list[dict]] = defaultdict(list)
    for c in lib:
        if c["id"] not in bad:
            by_theme[c["theme"]].append(c)
    themes = [t for t in by_theme if len(by_theme[t]) >= n]
    # moods with better (and more) footage come up more often; calm filler moods (no clip above
    # score 1, e.g. plain sky or rain on leaves) almost never; recent moods go last
    try:
        import stats
        learned = stats.weights()  # moods that did well in past posts come up a little more often
    except Exception:
        learned = {}

    def mood_weight(t: str) -> float:
        w = sum(_weight(c) for c in by_theme[t]) / len(by_theme[t]) ** 0.5
        w *= float(learned.get("mood", {}).get(t, 1.0))
        return w if any(_weight(c) > 1 for c in by_theme[t]) else w * 0.05
    themes = _weighted_order(themes, [mood_weight(t) for t in themes], rng)
    themes.sort(key=lambda t: t in recent_themes)
    for theme in themes:
        pool = _weighted_order(by_theme[theme], [_weight(c) for c in by_theme[theme]], rng)
        pool.sort(key=lambda c: (c["id"] in used, c.get("duration", 0) * 2 < min_len))
        weight = {c["id"]: _weight(c) for c in pool}
        picked: list[Clip] = []
        for c in pool:
            dest = CACHE / "footage" / (c["id"].replace(":", "_") + ".mp4")
            try:
                fetch(c, dest)
            except Exception:
                continue
            if not c.get("screened") and frames_have_living_in_video(str(dest)):
                _mark_bad(c["id"])
                dest.unlink(missing_ok=True)
                continue
            dur = c.get("duration") or ffprobe_duration(dest)
            picked.append(Clip(path=str(dest), duration=float(dur), source=c.get("src", ""), id=c["id"],
                               credit=c.get("credit", ""), url=c.get("page", ""), theme=theme))
            if len(picked) == n:
                picked.sort(key=lambda p: -weight[p["id"]])  # the strongest shot opens the video (cover + hook)
                return picked
    raise RuntimeError("could not assemble clips from the footage library")


# ------------------------------------------------------------------- local --
def _local(n, min_len, used, rng, folder: Path) -> list[Clip]:
    files = sorted(p for p in folder.glob("*.mp4"))
    rng.shuffle(files)
    fresh = [p for p in files if f"local:{p.name}" not in used]
    fresh += [p for p in files if p not in fresh]  # top up with already-used clips if needed
    out = []
    for p in fresh:
        if frames_have_living_in_video(str(p)):
            continue
        d = ffprobe_duration(p)
        if d >= min(min_len, 6):
            out.append(Clip(path=str(p), duration=d, source="local", id=f"local:{p.name}", credit="", url="",
                            theme="local"))
        if len(out) == n:
            break
    if len(out) < n:
        raise RuntimeError("not enough local clips")
    return out


# --------------------------------------------------------- Pexels API (opt) --
def _pexels(n, min_len, used, rng, key) -> list[Clip]:
    out: list[Clip] = []
    queries = QUERIES[:]
    rng.shuffle(queries)
    for q in queries:
        if len(out) >= n:
            break
        url = f"{PEXELS}?{urllib.parse.urlencode({'query': q, 'orientation': 'portrait', 'per_page': 40})}"
        try:
            data = json.loads(http_get(url, headers={"Authorization": key}))
        except Exception:
            continue
        for v in data.get("videos", []):
            if len(out) >= n:
                break
            vid = f"pexels:{v['id']}"
            slug = v.get("url", "").rstrip("/").split("/")[-1].replace("-", " ")
            if vid in used or BLOCK.search(slug) or v.get("duration", 0) < 6:
                continue
            f = _best_file(v.get("video_files", []))
            if not f:
                continue
            dest = CACHE / "footage" / f"pexels_{v['id']}.mp4"
            try:
                download(f["link"], dest)
            except Exception:
                continue
            if frames_have_living_in_video(str(dest)):
                dest.unlink(missing_ok=True)
                continue
            out.append(Clip(path=str(dest), duration=float(v["duration"]), source="pexels", id=vid,
                            credit=v.get("user", {}).get("name", ""), url=v.get("url", ""), theme=q))
    if len(out) < n:
        raise RuntimeError(f"only found {len(out)} clean clips on Pexels")
    return out


def _best_file(files: list[dict]):
    portrait = [f for f in files if (f.get("height") or 0) > (f.get("width") or 0)
                and f.get("file_type") == "video/mp4" and f.get("link")]
    good = sorted([f for f in portrait if f["height"] >= 1920], key=lambda f: f["height"])
    if good:
        return good[0]
    ok = sorted([f for f in portrait if f["height"] >= 1280], key=lambda f: -f["height"])
    return ok[0] if ok else None


# ---------------------------------------------------------------- detector --
def frames_have_living_in_video(path: str, fps: float = 2.0) -> bool:
    """Full check of a clip: ~2 frames per second through the detector."""
    try:
        import numpy as np
        import detect
    except Exception:
        return False
    w, h = 360, 640
    try:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vf",
                              f"fps={fps},scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}",
                              "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True, check=True).stdout
    except Exception:
        return False
    frame = w * h * 3
    for k in range(len(raw) // frame):
        img = np.frombuffer(raw[k * frame:(k + 1) * frame], dtype=np.uint8).reshape(h, w, 3)
        if detect.find_living(img, threshold=0.25):
            return True
    return False
