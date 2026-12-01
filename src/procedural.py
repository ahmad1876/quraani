"""Backgrounds made in code: nothing to license, credit or download, and no people or animals by design.

Two styles, each in a few colour palettes:
  hankin - an Islamic geometric star pattern drawn with Hankin's method on the 4.8.8 (octagon and
           square) tiling. The contact angle moves slowly, so the stars open and close, while the
           pattern turns and drifts. Gold lines with a soft glow, strongest at the top and bottom,
           faint behind the text in the middle.
  stars  - a night sky: twinkling stars drifting slowly, a faint band of light, now and then a
           shooting star.

A clip is named by its id, "pattern:<style>:<palette>:<seed>", so the same id always gives the
same clip (re-renders keep their footage). Each clip is CLIP_SEC long, 1080x1920 at 30 fps.
"""
from __future__ import annotations

import math
import random
import subprocess
from pathlib import Path

import numpy as np

W, H, FPS = 1080, 1920, 30
CLIP_SEC = 16.0
STYLES = ("hankin",)  # "stars" works too, but it looked flat next to the NASA night sky, so it is off by default
# (top colour, bottom colour, line colour) as RGB
PALETTES = {
    "emerald": ((3, 18, 14), (10, 52, 39), (231, 207, 154)),
    "midnight": ((4, 8, 24), (16, 34, 74), (231, 207, 154)),
    "dusk": ((22, 9, 20), (60, 26, 46), (236, 199, 154)),
    "teal": ((3, 22, 28), (12, 60, 68), (238, 220, 170)),
}
TEXT_BAND = (560, 1300)  # where the Arabic and English sit: lines are faint here


def entries(n: int, rng: random.Random, style: str | None = None) -> list[dict]:
    """n clip records of one style and palette (one look per video), each with its own seed."""
    style = style or rng.choice(STYLES)
    palette = rng.choice(sorted(PALETTES))
    out = []
    for _ in range(n):
        seed = rng.randint(1, 10 ** 6)
        out.append(entry(f"pattern:{style}:{palette}:{seed}"))
    return out


def entry(cid: str) -> dict:
    _, style, palette, seed = cid.split(":")
    return {"id": cid, "src": "pattern", "theme": f"{style}-{palette}", "style": style, "palette": palette,
            "seed": int(seed), "duration": CLIP_SEC, "credit": "", "url": "", "screened": True, "score": 2}


# ------------------------------------------------------------------ drawing --
def _gradient(top, bottom) -> np.ndarray:
    y = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    g = (1 - y) * np.array(top, np.float32) + y * np.array(bottom, np.float32)
    return np.broadcast_to(g, (H, W, 3)).copy()


def _band_mask() -> np.ndarray:
    """1 at the top and bottom, about 0.3 behind the text, with soft edges."""
    y = np.arange(H, dtype=np.float32)
    a, b = TEXT_BAND
    edge = 220.0
    inside = np.clip(np.minimum((y - (a - edge)) / edge, ((b + edge) - y) / edge), 0, 1)
    m = 1.0 - 0.7 * inside
    return m[:, None, None]


def _polygons(cell: float, cols: int, rows: int):
    """Octagons on a grid and squares between them (the 4.8.8 tiling), counter-clockwise."""
    side = cell / (1 + math.sqrt(2))
    r_oct = side / (2 * math.sin(math.pi / 8))
    r_sq = side / math.sqrt(2)
    polys = []
    for j in range(-rows, rows + 1):
        for i in range(-cols, cols + 1):
            cx, cy = i * cell, j * cell
            polys.append([(cx + r_oct * math.cos(math.pi / 8 + k * math.pi / 4),
                           cy + r_oct * math.sin(math.pi / 8 + k * math.pi / 4)) for k in range(8)])
            sx, sy = cx + cell / 2, cy + cell / 2
            polys.append([(sx + r_sq * math.cos(k * math.pi / 2), sy + r_sq * math.sin(k * math.pi / 2))
                          for k in range(4)])
    return polys


def edge_pairs(polys) -> tuple[np.ndarray, ...]:
    """For every pair of neighbouring edges in every polygon: the two edge midpoints and directions."""
    m1, d1, m2, d2 = [], [], [], []
    for poly in polys:
        p = np.array(poly, np.float64)
        q = np.roll(p, -1, axis=0)
        mids = (p + q) / 2
        dirs = (q - p) / np.linalg.norm(q - p, axis=1, keepdims=True)
        m1.append(mids); d1.append(dirs)
        m2.append(np.roll(mids, -1, axis=0)); d2.append(np.roll(dirs, -1, axis=0))
    return tuple(np.concatenate(a) for a in (m1, d1, m2, d2))


def hankin_segments(pairs, theta: float) -> np.ndarray:
    """Hankin's method: from the middle of every edge two rays leave at the contact angle theta,
    one leaning toward each end; each ray stops where it meets the ray of the next edge.
    Returns an (n, 2, 2) array of line segments."""
    m1, d1, m2, d2 = pairs
    c, s = math.cos(theta), math.sin(theta)
    r1 = np.stack([d1[:, 0] * c - d1[:, 1] * s, d1[:, 0] * s + d1[:, 1] * c], axis=1)      # toward the end
    e = -d2
    r2 = np.stack([e[:, 0] * c + e[:, 1] * s, -e[:, 0] * s + e[:, 1] * c], axis=1)          # toward the start
    den = r1[:, 0] * r2[:, 1] - r1[:, 1] * r2[:, 0]
    ok = np.abs(den) > 1e-9
    t = ((m2[:, 0] - m1[:, 0]) * r2[:, 1] - (m2[:, 1] - m1[:, 1]) * r2[:, 0]) / np.where(ok, den, 1)
    p = m1 + r1 * t[:, None]
    segs = np.concatenate([np.stack([m1, p], axis=1), np.stack([m2, p], axis=1)])
    return segs[np.concatenate([ok, ok])]


class _Hankin:
    """Draws frames of the moving star pattern. Colours are mixed with OpenCV in 8-bit, which is
    several times faster than float maths on full frames."""

    def __init__(self, rng: random.Random, palette: str):
        import cv2
        top, bottom, line_rgb = PALETTES[palette]
        cell = rng.uniform(210, 300)
        self.pairs = edge_pairs(_polygons(cell, int(W / cell) + 4, int(H / cell) + 4))
        self.theta0, self.theta_amp = rng.uniform(58, 68), rng.uniform(6, 11)
        self.period = rng.uniform(14, 22)
        self.spin = rng.choice((-1, 1)) * rng.uniform(0.006, 0.014)
        self.zoom0 = rng.uniform(0.95, 1.15)
        self.drift = (rng.uniform(-5, 5), rng.uniform(-8, 8))
        self.phase = rng.uniform(0, 6.28)
        self.strength = rng.uniform(0.75, 0.95)
        self.base = _gradient(top, bottom)[:, 0, :]  # one colour per row
        self.mask8 = cv2.repeat((_band_mask()[:, 0, 0] * 255).astype(np.uint8)[:, None], 1, W)
        self.lines = [cv2.repeat(np.clip(line_rgb[c] - 0.6 * self.base[:, c], 0, 255).astype(np.uint8)[:, None], 1, W)
                      for c in range(3)]
        self.layer = np.zeros((H, W), np.uint8)
        self.rows = np.arange(H, dtype=np.float32)

    def frame(self, t: float) -> np.ndarray:
        import cv2
        theta = math.radians(self.theta0 + self.theta_amp * math.sin(2 * math.pi * t / self.period))
        segs = hankin_segments(self.pairs, theta)
        ang = self.spin * t
        zoom = self.zoom0 * (1 + 0.035 * math.sin(2 * math.pi * t / (self.period * 1.3)))
        cx, cy = W / 2 + self.drift[0] * t, H / 2 + self.drift[1] * t
        c, s = math.cos(ang), math.sin(ang)
        pts = segs.reshape(-1, 2)
        x = (pts[:, 0] * c - pts[:, 1] * s) * zoom + cx
        y = (pts[:, 0] * s + pts[:, 1] * c) * zoom + cy
        lines = np.stack([x, y], axis=1).reshape(-1, 2, 2)
        keep = ((lines[:, :, 0] > -60) & (lines[:, :, 0] < W + 60) &
                (lines[:, :, 1] > -60) & (lines[:, :, 1] < H + 60)).any(axis=1)
        lines = np.round(lines[keep] * 4).astype(np.int32)  # 2 fractional bits for smooth motion
        self.layer[:] = 0
        cv2.polylines(self.layer, list(lines), False, 255, thickness=2, lineType=cv2.LINE_AA, shift=2)
        small = cv2.resize(self.layer, (W // 4, H // 4), interpolation=cv2.INTER_AREA)
        glow = cv2.resize(cv2.GaussianBlur(small, (0, 0), 5), (W, H), interpolation=cv2.INTER_LINEAR)
        a8 = cv2.addWeighted(self.layer, 0.85 * self.strength, glow, 1.4 * self.strength, 0)
        a8 = cv2.multiply(a8, self.mask8, scale=1 / 255)
        # a slow light that moves up and down the frame
        ly = H * (0.5 + 0.35 * math.sin(2 * math.pi * t / 23.0 + self.phase))
        light = 1 + 0.18 * np.exp(-(((self.rows - ly) / 520.0) ** 2))
        out = []
        for ch in range(3):
            b = cv2.repeat(np.clip(self.base[:, ch] * light, 0, 255).astype(np.uint8)[:, None], 1, W)
            out.append(cv2.add(b, cv2.multiply(a8, self.lines[ch], scale=1 / 255)))
        return cv2.merge(out)


def _stars_setup(rng: random.Random) -> dict:
    n = 900
    return {
        "x": np.array([rng.uniform(0, W) for _ in range(n)], np.float32),
        "y": np.array([rng.uniform(0, H) for _ in range(n)], np.float32),
        "size": np.array([rng.choice((1, 1, 1, 2, 2, 3)) for _ in range(n)], np.float32),
        "bright": np.array([rng.uniform(0.25, 1.0) for _ in range(n)], np.float32),
        "tw": np.array([rng.uniform(0.6, 2.4) for _ in range(n)], np.float32),
        "ph": np.array([rng.uniform(0, 6.28) for _ in range(n)], np.float32),
        "drift": (rng.uniform(-6, 6), rng.uniform(4, 12)),
        "band_angle": rng.uniform(-0.5, 0.5),
        "shoot": [(rng.uniform(1.5, CLIP_SEC - 2), rng.uniform(150, W - 150), rng.uniform(150, 700),
                   rng.choice((-1, 1))) for _ in range(rng.choice((0, 1, 1, 2)))],
    }


class _Stars:
    """Draws frames of the night sky."""

    def __init__(self, rng: random.Random, palette: str):
        import cv2
        top, bottom, _ = PALETTES[palette]
        self.st = _stars_setup(rng)
        sky = _gradient(tuple(int(v * 0.7) for v in top), bottom)
        yy, xx = np.mgrid[0:H:8, 0:W:8].astype(np.float32)
        ang = self.st["band_angle"]
        dist = (yy - H * 0.45) * math.cos(ang) - (xx - W / 2) * math.sin(ang)
        band = cv2.resize(np.exp(-(dist / 300.0) ** 2).astype(np.float32) * 0.16, (W, H),
                          interpolation=cv2.INTER_LINEAR)[:, :, None]
        self.bg = np.clip(sky * (1 + band * 1.5) + band * 40, 0, 255).astype(np.uint8)
        self.room = [np.ascontiguousarray(255 - self.bg[:, :, c]) for c in range(3)]
        self.bgc = [np.ascontiguousarray(self.bg[:, :, c]) for c in range(3)]
        self.mask8 = cv2.repeat(((0.55 + 0.45 * _band_mask()[:, 0, 0]) * 255).astype(np.uint8)[:, None], 1, W)
        self.layer = np.zeros((H, W), np.uint8)

    def frame(self, t: float) -> np.ndarray:
        import cv2
        st = self.st
        self.layer[:] = 0
        x = (st["x"] + st["drift"][0] * t) % W
        y = (st["y"] + st["drift"][1] * t) % H
        b = st["bright"] * (0.65 + 0.35 * np.sin(st["tw"] * t * 2 + st["ph"]))
        for xi, yi, bi, si in zip((x * 4).astype(int), (y * 4).astype(int), (b * 255).astype(int), st["size"]):
            cv2.circle(self.layer, (int(xi), int(yi)), int(si * 2.4) + 1, int(bi), -1, lineType=cv2.LINE_AA, shift=2)
        for (t0, sx, sy, d) in st["shoot"]:
            k = (t - t0) / 0.9
            if 0 <= k <= 1:
                hx, hy = sx + d * 520 * k, sy + 260 * k
                cv2.line(self.layer, (int(hx), int(hy)), (int(hx - d * 160), int(hy - 80)), int(255 * (1 - k)), 2,
                         lineType=cv2.LINE_AA)
        glow = cv2.GaussianBlur(self.layer, (0, 0), 3)
        a8 = cv2.multiply(cv2.addWeighted(self.layer, 1.0, glow, 0.8, 0), self.mask8, scale=1 / 255)
        return cv2.merge([cv2.add(self.bgc[c], cv2.multiply(a8, self.room[c], scale=1 / 255)) for c in range(3)])


def render(c: dict, dest: Path) -> Path:
    """Make the clip for a record from entry() and write it to dest (H.264, no audio)."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    rng = random.Random(c["seed"])
    n_frames = int(CLIP_SEC * FPS)
    tmp = dest.with_suffix(".part.mp4")
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "17",
                            "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(tmp)], stdin=subprocess.PIPE)
    try:
        painter = (_Hankin if c["style"] == "hankin" else _Stars)(rng, c["palette"])
        for k in range(n_frames):
            enc.stdin.write(painter.frame(k / FPS).tobytes())
        enc.stdin.close()
        if enc.wait() != 0:
            raise RuntimeError("ffmpeg could not encode the pattern clip")
    except Exception:
        enc.kill()
        tmp.unlink(missing_ok=True)
        raise
    tmp.replace(dest)
    return dest
