"""A small client for Google's Gemini API (free tier, key from aistudio.google.com, no card).

Gemini can watch a public YouTube video straight from its link (up to 8 hours of video a day on the
free tier), and a local video once it is uploaded through the File API. Both are used by
src/research.py. Needs the repo secret GEMINI_API_KEY; without it nothing here is called.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

from common import config

API = "https://generativelanguage.googleapis.com"
DEFAULT_MODEL = "gemini-flash-latest"  # Google's alias for its current Flash model


FALLBACK_MODELS = ["gemini-2.5-flash", "gemini-flash-lite-latest"]  # tried in turn when the first is busy
BUSY = (429, 500, 503, 404)  # over the limit, overloaded, or a model name that no longer exists


class GeminiError(RuntimeError):
    def __init__(self, message: str, code: int = 0):
        super().__init__(message)
        self.code = code


def key() -> str:
    return os.environ.get("GEMINI_API_KEY", "").strip()


def model() -> str:
    return config().get("gemini_model") or DEFAULT_MODEL


def models() -> list[str]:
    """The model to use first, then the fallbacks (no repeats)."""
    return list(dict.fromkeys([model()] + FALLBACK_MODELS))


def _call(url: str, body: bytes | None = None, headers: dict | None = None, method: str = "POST",
          timeout: int = 300) -> tuple[bytes, dict]:
    req = urllib.request.Request(url, data=body, method=method, headers={"x-goog-api-key": key(), **(headers or {})})
    last = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read(), dict(r.headers)
        except urllib.error.HTTPError as e:
            msg = e.read()[:400]
            if e.code in (429, 500, 503) and attempt < 2:  # busy or over the per-minute limit: wait and retry
                last = GeminiError(f"HTTP {e.code}: {msg!r}", e.code)
                time.sleep(10 * (attempt + 1))
                continue
            raise GeminiError(f"HTTP {e.code}: {msg!r}", e.code) from None
        except Exception as e:
            last = e
            time.sleep(5 * (attempt + 1))
    raise GeminiError(str(last))


def ask(parts: list[dict], schema: dict | None = None, temperature: float = 0.2) -> dict | str:
    """One request. With a schema the answer is JSON and comes back as a dict."""
    gen = {"temperature": temperature}
    if schema:
        gen.update(responseMimeType="application/json", responseSchema=schema)
    body = json.dumps({"contents": [{"parts": parts}], "generationConfig": gen}).encode()
    err = None
    for name in models():  # Google's models are sometimes overloaded (503): the next one usually answers
        try:
            raw, _ = _call(f"{API}/v1beta/models/{name}:generateContent", body, {"Content-Type": "application/json"})
            break
        except GeminiError as e:
            if e.code not in BUSY:
                raise
            err = e
    else:
        raise err
    data = json.loads(raw)
    try:
        text = "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
    except (KeyError, IndexError):
        raise GeminiError(f"no answer: {str(data)[:300]}") from None
    return json.loads(text) if schema else text


def youtube_part(video_id: str) -> dict:
    return {"file_data": {"file_uri": f"https://www.youtube.com/watch?v={video_id}"}}


def upload(path: Path, mime: str = "video/mp4", wait: int = 180) -> dict:
    """Upload a local file (File API, kept by Google for 48 hours at most) and wait until it can be used.
    Returns the file record ({'name', 'uri', ...}); delete() it when done."""
    path = Path(path)
    size = path.stat().st_size
    _, hdr = _call(f"{API}/upload/v1beta/files", json.dumps({"file": {"display_name": path.name}}).encode(), {
        "X-Goog-Upload-Protocol": "resumable", "X-Goog-Upload-Command": "start",
        "X-Goog-Upload-Header-Content-Length": str(size), "X-Goog-Upload-Header-Content-Type": mime,
        "Content-Type": "application/json"})
    up = next((v for k, v in hdr.items() if k.lower() == "x-goog-upload-url"), None)
    if not up:
        raise GeminiError("upload did not start")
    raw, _ = _call(up, path.read_bytes(), {"Content-Length": str(size), "X-Goog-Upload-Offset": "0",
                                           "X-Goog-Upload-Command": "upload, finalize"}, timeout=600)
    f = json.loads(raw)["file"]
    t_end = time.time() + wait
    while f.get("state") == "PROCESSING" and time.time() < t_end:
        time.sleep(4)
        raw, _ = _call(f"{API}/v1beta/{f['name']}", method="GET")
        f = json.loads(raw)
    if f.get("state") != "ACTIVE":
        raise GeminiError(f"uploaded file not ready: {f.get('state')}")
    return f


def delete(f: dict) -> None:
    try:
        _call(f"{API}/v1beta/{f['name']}", method="DELETE")
    except Exception:
        pass


def file_part(f: dict, mime: str = "video/mp4") -> dict:
    return {"file_data": {"mime_type": mime, "file_uri": f["uri"]}}
