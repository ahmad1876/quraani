"""Checks each hadith in catalog/hadiths.json against the source data before the routine uses it.

The data is the hadith-api by fawazahmed0 on jsDelivr: the Arabic and the English of Sahih al-Bukhari
(Muhsin Khan) and Sahih Muslim (Abdul Hamid Siddiqui), numbered as on sunnah.com. The four files (about
28 MB) are kept in .cache/http for 30 days (common.get_json). The daily workflow keeps that folder
between runs, so a normal run downloads nothing.

problems(h) lists what is wrong with one hadith record:
  - a missing field, an empty line, or a line too long for the box on screen,
  - a reference that is not exactly one narration in the data (Muslim's letter: 800a is the first
    narration under 800), or a link that is not the sunnah.com page of its reference,
  - a grade that does not agree with the books in its references ("agreed" = both books),
  - English that differs from the data in more than punctuation, or Arabic that differs at all.
usable(items) keeps the hadiths with no problem. The planner picks only from those
(planner.pick_format), so a hadith that someone adds or changes with a mistake never goes out.
The check cannot open sunnah.com itself (the site blocks automated requests)."""
from __future__ import annotations

import re
from collections import Counter
from functools import lru_cache

from common import get_json

DATA = "https://cdn.jsdelivr.net/gh/fawazahmed0/hadith-api@1/editions/{}.json"
CACHE_DAYS = 30
GRADES = ("agreed", "bukhari", "muslim")
LINE_MAX = 90  # characters: a longer line of a hadith may not fit the box on screen (README)
FIELDS = ("id", "passage", "surah", "start", "end", "hook", "lines", "grade", "text", "refs")
TEXT_FIELDS = ("ref", "label", "translator", "en", "ar")
REF = re.compile(r"(bukhari|muslim):(\d+)([a-z]?)")
INVISIBLE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")  # direction marks, zero-width spaces


@lru_cache(maxsize=None)
def _index(book: str) -> tuple[dict[str, list[dict]], dict]:
    """One book of the data: ({number as on sunnah.com: [Arabic records]}, {data number: English record})."""
    ar = get_json(DATA.format(f"ara-{book}"), cache_days=CACHE_DAYS)["hadiths"]
    en = get_json(DATA.format(f"eng-{book}"), cache_days=CACHE_DAYS)["hadiths"]
    by_ref: dict[str, list[dict]] = {}
    for h in ar:
        # al-Bukhari: the plain number. Muslim: the data numbers the narrations under one hadith
        # 800.01, 800.02 ...; sunnah.com calls them 800a, 800b ...
        key = str(h["hadithnumber"]) if book == "bukhari" else str(h.get("arabicnumber") or "")
        by_ref.setdefault(key, []).append(h)
    return by_ref, {h["hadithnumber"]: h for h in en}


def find(ref: str) -> tuple[dict, dict]:
    """(Arabic record, English record) of a sunnah.com reference such as bukhari:5055 or muslim:800a.
    Raises ValueError when the reference is not exactly one narration in the data."""
    m = REF.fullmatch(ref or "")
    if not m:
        raise ValueError(f"{ref}: not a reference")
    book, num, letter = m.groups()
    if book == "bukhari" and letter:
        raise ValueError(f"{ref}: al-Bukhari numbers have no letter")
    by_ref, english = _index(book)
    hits = by_ref.get(f"{num}.{ord(letter) - 96:02d}" if letter else num, [])
    if len(hits) != 1:
        raise ValueError(f"{ref}: {len(hits)} narrations in the data")
    en = english.get(hits[0]["hadithnumber"])
    if not en:
        raise ValueError(f"{ref}: no English in the data")
    return hits[0], en


def words(text: str) -> list[str]:
    """The words of a text without its punctuation, to compare the words alone."""
    return re.sub(r"[^\w\ufdfa]+", " ", text.replace("`", "'").replace("'", "")).lower().split()


def arabic(text: str) -> str:
    """Arabic as the catalog keeps it: no direction marks or zero-width spaces, single spaces."""
    return " ".join(INVISIBLE.sub("", text).split())


def problems(h: dict) -> list[str]:
    """What is wrong with one hadith record (an empty list: nothing)."""
    out = [f"no {k}" for k in FIELDS if h.get(k) in (None, "", [], {})]
    out += [f"no text {k}" for k in TEXT_FIELDS if not (h.get("text") or {}).get(k)]
    if out:
        return out
    lines = h["lines"]
    if not isinstance(lines, list) or not all(isinstance(x, str) and x.strip() for x in lines):
        out.append("a line is empty")
    else:
        out += [f"line {i} has {len(x)} characters (at most {LINE_MAX})"
                for i, x in enumerate(lines, 1) if len(x) > LINE_MAX]
    for r in list(h["refs"]) + list(h.get("background_refs") or []):
        try:
            find(r.get("ref", ""))
        except ValueError as e:
            out.append(str(e))
        if r.get("url") != f"https://sunnah.com/{r.get('ref', '')}":
            out.append(f"{r.get('ref')}: link {r.get('url')}")
    books = {r.get("ref", "").split(":")[0] for r in h["refs"]}
    if h["grade"] not in GRADES or books != ({"bukhari", "muslim"} if h["grade"] == "agreed" else {h["grade"]}):
        out.append(f"grade {h['grade']} but books {sorted(books)}")
    t = h["text"]
    if t["ref"] not in {r.get("ref") for r in h["refs"]}:
        out.append(f"the text {t['ref']} is not one of its references")
    try:
        ar, en = find(t["ref"])
        if words(en["text"]) != words(t["en"]):
            out.append("the English has other words than the data")
        if arabic(ar["text"]) != t["ar"]:
            out.append("the Arabic is not the same as the data")
    except ValueError as e:
        out.append(str(e))
    return out


_SHOWN: set[str] = set()  # results already printed in this run


def usable(items: list[dict]) -> list[dict]:
    """The hadiths of `items` that pass every check, in their order. Prints the result (one line for
    each hadith left out, and why), once a run for the same result.
    Raises (and so no hadith is used) when the source data cannot be had."""
    ids = Counter(h.get("id") for h in items)
    good, out = [], []
    for h in items:
        found = problems(h) + (["another hadith has the same id"] if ids[h.get("id")] > 1 else [])
        if found:
            out.append(f"   left out {h.get('id')}: " + "; ".join(found))
        else:
            good.append(h)
    text = "\n".join([f"hadith check: {len(good)} of {len(items)} hadiths match the source data"] + out)
    if text not in _SHOWN:
        _SHOWN.add(text)
        print(text, flush=True)
    return good
