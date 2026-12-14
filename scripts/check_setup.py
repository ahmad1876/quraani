"""One-off check that everything is connected. Prints what is missing.

Run from GitHub: Actions > "Quraani daily" > Run workflow > mode: check
It also creates the gh-pages branch so GitHub Pages can be switched on.
"""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

ok = True


def report(name: str, good: bool, detail: str = "") -> None:
    global ok
    ok &= good
    print(f"[{'OK' if good else 'MISSING'}] {name}" + (f" - {detail}" if detail else ""), flush=True)


def check_hadiths() -> None:
    """The hadith format: the daily run does the same check before it picks a hadith."""
    try:
        import hadith_check
        items = json.loads((ROOT / "catalog" / "hadiths.json").read_text(encoding="utf-8"))
        good = hadith_check.usable(items)
        report("Hadith texts and links", len(good) == len(items), f"{len(good)} of {len(items)} match the source data"
               + ("" if len(good) == len(items) else "; the daily run leaves out the others (see above)"))
    except Exception as e:
        report("Hadith texts and links", False, f"the source data could not be checked: {str(e)[:200]}")


def main() -> int:
    # Buffer
    try:
        import buffer_api
        ch = buffer_api.pick_channels()
        report("Buffer API key", True)
        for p in ("tiktok", "instagram"):
            report(f"Buffer channel: {p}", p in ch, ch[p]["name"] if p in ch else "connect it in Buffer")
        if "youtube" in ch:
            print(f"[OK] Buffer channel: youtube (optional) - {ch['youtube']['name']}")
    except Exception as e:
        report("Buffer API key", False, str(e)[:200])

    # YouTube Data API (optional: own YouTube stats + what is popular)
    import youtube
    if youtube.key():
        try:
            youtube.get("videos", part="id", id="jNQXAC9IVRw")
            report("YouTube API key", True)
        except Exception as e:
            report("YouTube API key", False, str(e)[:200])
    else:
        print("[--] YouTube API key (optional) - not set: no YouTube stats or trends. See README.")

    # Gemini (optional: watches the top Quran Shorts each week and checks our videos before posting)
    import gemini
    if gemini.key():
        try:
            gemini.ask([{"text": "Reply with the word ok."}])
            report("Gemini API key", True, gemini.model())
        except Exception as e:
            report("Gemini API key", False, str(e)[:200])
    else:
        print("[--] Gemini API key (optional) - GEMINI_API_KEY not set: no research or review. See README.")

    # Cloudflare Workers AI (optional: free AI background pictures)
    import ai_visuals
    if ai_visuals.configured():
        try:
            import random
            p, _ = ai_visuals.clean_image("a calm turquoise lake between snowy peaks", random.randint(1, 10 ** 6))
            report("Cloudflare Workers AI", True, f"test picture made ({p.stat().st_size // 1024} KB)")
        except Exception as e:
            report("Cloudflare Workers AI", False, str(e)[:300])
    else:
        print("[--] Cloudflare Workers AI (optional) - CLOUDFLARE_ACCOUNT_ID / CLOUDFLARE_API_TOKEN not set: "
              "no AI pictures. See README.")

    # NASA footage (cut from NASA's server at render time)
    try:
        nasa = [c for c in json.loads((ROOT / "catalog" / "footage.json").read_text(encoding="utf-8"))
                if c.get("src") == "nasa"]
        if nasa:
            req = urllib.request.Request(nasa[0]["url"], headers={"User-Agent": "Mozilla/5.0", "Range": "bytes=0-1023"})
            with urllib.request.urlopen(req, timeout=60) as r:
                report("NASA footage", r.status in (200, 206), f"{len(nasa)} clips")
    except Exception as e:
        report("NASA footage", False, str(e)[:200])

    # Footage library
    try:
        lib = json.loads((ROOT / "catalog" / "footage.json").read_text(encoding="utf-8"))
        good = [c for c in lib if c.get("ok", True)]
        report("Footage library", len(good) >= 30, f"{len(good)} clips")
        req = urllib.request.Request(good[0]["url"], headers={"User-Agent": "Mozilla/5.0", "Range": "bytes=0-1023"})
        with urllib.request.urlopen(req, timeout=60) as r:
            report("Footage download", r.status in (200, 206), good[0]["url"].split("/")[2])
    except Exception as e:
        report("Footage library", False, str(e)[:200])

    check_hadiths()

    # Hosting
    import storage
    if storage.backend() == "r2":
        report("Hosting", True, "Cloudflare R2")
    else:
        try:
            created = storage.ensure_pages_branch()
            base = storage.pages_base()
            if created:
                print("Created the gh-pages branch.")
            try:
                storage.wait_live(base + "/v/check.txt" if created else base + "/", timeout=240)
                report("GitHub Pages", True, base)
            except Exception:
                report("GitHub Pages", False, "turn it on: repo Settings > Pages > Source: Deploy from a branch > "
                                              "gh-pages / (root) > Save, then run check again")
        except Exception as e:
            report("GitHub Pages", False, str(e)[:300])

    print("\nAll set." if ok else "\nFix the MISSING items above, then run again.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
