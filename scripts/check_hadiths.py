"""Check catalog/hadiths.json against the source data:  python scripts/check_hadiths.py

The daily run does the same check (src/hadith_check.py) before it picks a hadith, and leaves out any
hadith that does not pass. This prints the result for every hadith, and returns 1 if one fails.
The source data is the hadith-api by fawazahmed0 on jsDelivr (about 28 MB, kept in .cache/http for
30 days). It cannot open sunnah.com itself (the site blocks automated requests): open a few links by hand."""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import hadith_check  # noqa: E402


def main() -> int:
    items = json.loads((ROOT / "catalog" / "hadiths.json").read_text(encoding="utf-8"))
    ids = Counter(h.get("id") for h in items)
    errors = 0
    for h in items:
        problems = hadith_check.problems(h) + (["another hadith has the same id"] if ids[h.get("id")] > 1 else [])
        refs = list(h.get("refs") or []) + list(h.get("background_refs") or [])
        label = (h.get("text") or {}).get("label", "")
        print(f"{'OK  ' if not problems else 'FAIL'} {h.get('id', '?'):22} {label:32} {len(refs)} references")
        for p in problems:
            print("       ", p)
        errors += bool(problems)
    print(f"\n{len(items) - errors} of {len(items)} hadiths match the data.")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
