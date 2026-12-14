"""Render one video locally:  python scripts/make_one.py 39:53-54 yasser-aldosari [out.mp4] [verse|you]
A hadith video (catalog/hadiths.json), with its Instagram caption:
  python scripts/make_one.py hadith:cave-two yasser-aldosari [out.mp4]"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import captions  # noqa: E402
import make  # noqa: E402
import planner  # noqa: E402
import recitation  # noqa: E402
from common import CATALOG, config  # noqa: E402


def main():
    pid, reciter = sys.argv[1], sys.argv[2]
    out = Path(sys.argv[3] if len(sys.argv) > 3 else f"out/{pid.replace(':', '_')}_{reciter}.mp4")
    out.parent.mkdir(parents=True, exist_ok=True)
    passages = {p["id"]: p for p in json.loads((CATALOG / "passages.json").read_text(encoding="utf-8"))}
    hadith = planner.hadith_by_id(pid.split(":", 1)[1]) if pid.startswith("hadith:") else None
    if pid.startswith("hadith:") and not hadith:
        raise SystemExit(f"{pid} is not in catalog/hadiths.json")
    p = planner.hadith_passage(hadith) if hadith else passages.get(pid)
    if not p:
        s, r = pid.split(":")
        a, b = (r.split("-") + [r])[:2]
        p = {"id": pid, "surah": int(s), "start": int(a), "end": int(b), "hook": "", "theme": ""}
    cfg = config()
    meta = make.make_video(p, reciter, out, handle=cfg.get("handle", ""), seed=7,
                           preset=cfg.get("x264_preset", "medium"), hook_style=sys.argv[4] if len(sys.argv) > 4 else "verse",
                           comment_prompt=cfg.get("comment_prompt_on_screen", False), follow_along=cfg.get("follow_along", True),
                           fmt="hadith" if hadith else "standard", hadith=hadith)
    print(json.dumps({k: v for k, v in meta.items() if k != "hadith"}, ensure_ascii=False, indent=1))
    if hadith:
        print(captions.build(meta, "instagram", recitation.reciters()[reciter]["tag"], handle=cfg.get("handle", "")))


if __name__ == "__main__":
    main()
