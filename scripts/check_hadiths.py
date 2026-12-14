"""Check catalog/hadiths.json against the source data:  python scripts/check_hadiths.py

The data is the hadith-api by fawazahmed0 on jsDelivr (about 28 MB, kept in a temporary folder). It has the
Arabic and the English of Sahih al-Bukhari (Muhsin Khan) and Sahih Muslim (Abdul Hamid Siddiqui) as
sunnah.com shows them, numbered the same way. For every hadith this checks that:
  - each reference is exactly one narration (Muslim's letter: 800a is the first narration under 800),
  - the English differs from the data in punctuation only, and the Arabic not at all,
  - the grade agrees with the books in its references ("agreed" = both books),
  - each link is the sunnah.com page of its reference.
It cannot open sunnah.com itself (the site blocks automated requests): open a few links by hand."""
from __future__ import annotations

import json
import re
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = "https://cdn.jsdelivr.net/gh/fawazahmed0/hadith-api@1/editions/{}.json"
CACHE = Path(tempfile.gettempdir()) / "quraani-hadith-api"
INVISIBLE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")  # direction marks, zero-width spaces


def edition(name: str) -> dict:
    path = CACHE / f"{name}.json"
    if not path.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        print(f"downloading {name} ...", flush=True)
        with urllib.request.urlopen(DATA.format(name), timeout=120) as r:
            path.write_bytes(r.read())
    return json.loads(path.read_text(encoding="utf-8"))


def find(ref: str) -> tuple[dict, dict]:
    """(Arabic record, English record) of a sunnah.com reference such as bukhari:5055 or muslim:800a."""
    col, num = ref.split(":")
    ar, en = edition(f"ara-{col}")["hadiths"], edition(f"eng-{col}")["hadiths"]
    m = re.fullmatch(r"(\d+)([a-z]?)", num)
    if not m:
        raise ValueError(f"{ref}: not a reference")
    if col == "bukhari":
        hits = [h for h in ar if str(h["hadithnumber"]) == num]
    else:  # the data numbers the narrations under one hadith 800.01, 800.02 ...; sunnah.com 800a, 800b ...
        want = f"{m.group(1)}.{ord(m.group(2)) - 96:02d}" if m.group(2) else m.group(1)
        hits = [h for h in ar if str(h.get("arabicnumber") or "") == want]
    if len(hits) != 1:
        raise ValueError(f"{ref}: {len(hits)} narrations in the data")
    english = next(h for h in en if h["hadithnumber"] == hits[0]["hadithnumber"])
    return hits[0], english


def words(text: str) -> str:
    """The text without its punctuation, for a comparison of the words alone."""
    return re.sub(r"[^\wﷺ]+", " ", text.replace("`", "'").replace("'", "")).lower().split().__str__()


def main() -> int:
    items = json.loads((ROOT / "catalog" / "hadiths.json").read_text(encoding="utf-8"))
    errors = 0
    for h in items:
        problems = []
        refs = h["refs"] + h.get("background_refs", [])
        for r in refs:
            try:
                find(r["ref"])
            except ValueError as e:
                problems.append(str(e))
            if r["url"] != f"https://sunnah.com/{r['ref']}":
                problems.append(f"{r['ref']}: link {r['url']}")
        books = {r["ref"].split(":")[0] for r in h["refs"]}
        if (h["grade"] == "agreed" and books != {"bukhari", "muslim"}) or \
                (h["grade"] != "agreed" and books != {h["grade"]}):
            problems.append(f"grade {h['grade']} but books {sorted(books)}")
        try:
            ar, en = find(h["text"]["ref"])
            if words(en["text"]) != words(h["text"]["en"]):
                problems.append("the English has other words than the data")
            if " ".join(INVISIBLE.sub("", ar["text"]).split()) != h["text"]["ar"]:
                problems.append("the Arabic is not the same as the data")
        except ValueError as e:
            problems.append(str(e))
        print(f"{'OK  ' if not problems else 'FAIL'} {h['id']:22} {h['text']['label']:32} {len(refs)} references")
        for p in problems:
            print("       ", p)
        errors += bool(problems)
    print(f"\n{len(items) - errors} of {len(items)} hadiths match the data.")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
