"""Choose what to post next: popular passages x popular reciters, without repeats.

Besides the gentle weights from our own stats and from YouTube trends:
  - most videos go to the voices people watch most (config "focus_reciters": the top of the trends
    leaderboard get first try on about 70% of videos)
  - a few favourite surahs come back at least once a week (config "weekly_surahs")
  - once a week at most, a clear winner is remade with another top voice (config "remake")
  - the opening line alternates between the verse's own words and a line that speaks to the viewer,
    leaning toward whichever does better (config "hook_test")
"""
from __future__ import annotations

import datetime as dt
import json
import random

import make
import recitation
import stats
import trends
from common import CATALOG, STATE, config, load_json

PRIORITY_WEIGHT = {1: 3.0, 2: 1.6, 3: 0.8}
TIER_WEIGHT = {1: 3.0, 2: 1.7, 3: 0.8}


def passages() -> list[dict]:
    return json.loads((CATALOG / "passages.json").read_text(encoding="utf-8"))


def long_passages() -> list[dict]:
    """Passages for the weekly long video (up to 3 minutes), each marked "long": true."""
    path = CATALOG / "long_passages.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def _catalog(name: str) -> list[dict]:
    path = CATALOG / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def parables() -> list[dict]:
    """Passages that are parables, each with AI scene prompts in order (catalog/parables.json)."""
    return _catalog("parables.json")


def stories() -> list[dict]:
    """Short lines that lead into a passage (catalog/stories.json)."""
    return _catalog("stories.json")


def hadiths() -> list[dict]:
    """Authentic hadiths told as a story before a passage (catalog/hadiths.json). Each one is in Sahih
    al-Bukhari and Sahih Muslim, or in one of them (its "grade"), with the full text and the sunnah.com links."""
    return _catalog("hadiths.json")


def hadith_by_id(hid: str | None) -> dict | None:
    return next((h for h in hadiths() if h["id"] == hid), None) if hid else None


def _hadith_base(h: dict) -> dict:
    """The passage of a hadith video as a catalog record (for a passage that is not in passages.json)."""
    return {"id": h["passage"], "surah": h["surah"], "start": h["start"], "end": h["end"],
            "hook": h["hook"], "theme": h.get("theme", ""), "priority": h.get("priority", 2)}


def hadith_passage(h: dict) -> dict:
    """The passage a hadith video recites: the catalog record with the hadith's theme, the ayah the
    hadith speaks of ("need") and a recitation long enough for the hadith's lines ("min_sec")."""
    base = by_id().get(h["passage"]) or _hadith_base(h)
    return {**base, "theme": h.get("theme") or base.get("theme", ""), "hook": h["hook"],
            "need": max(int(base.get("need", 0)), int(h.get("need", 0))),
            "min_sec": make.hadith_min_seconds(h)}


def ramadan_plan() -> list[dict]:
    """One passage a day for Ramadan, from juz 1 to juz 30 (catalog/ramadan.json)."""
    return _catalog("ramadan.json")


def reciters_ayat() -> list[dict]:
    """Short ayat for "same ayah, several voices" (catalog/reciters_ayat.json)."""
    return _catalog("reciters_ayat.json")


def by_id() -> dict[str, dict]:
    """Every passage, short and long, by id (long ids are kept distinct by a "long" record)."""
    out = {p["id"]: p for p in reciters_ayat() + ramadan_plan() + parables()}
    out.update({h["passage"]: _hadith_base(h) for h in hadiths() if h["passage"] not in out})
    out.update({p["id"]: p for p in passages()})
    out.update({"long:" + p["id"]: p for p in long_passages()})
    return out


def passage_key(p: dict) -> str:
    """How a passage is named in history.json: long ones carry a 'long:' prefix."""
    return ("long:" if p.get("long") else "") + p["id"]


def _weighted_order(items, weight, rng):
    # Efraimidis-Spirakis: random order biased by weight
    keyed = [(rng.random() ** (1.0 / max(weight(i), 1e-6)), i) for i in items]
    return [i for _, i in sorted(keyed, key=lambda x: -x[0])]


def focus_keys(cfg: dict | None = None) -> set[str]:
    """Reciter keys of the voices people watch most right now: the top of the trends leaderboard."""
    cfg = cfg if cfg is not None else config()
    top = int((cfg.get("focus_reciters") or {}).get("top", 8))
    board = (load_json(STATE / "trends.json", {}) or {}).get("leaderboard") or {}
    ranked = sorted(board.values(), key=lambda b: -b.get("top10", 0))[:top]
    keys = {k for b in ranked for k in b.get("keys", [])}
    recs = recitation.reciters()
    if not keys:  # no leaderboard yet: the first tier
        keys = {k for k, r in recs.items() if r.get("tier") == 1}
    return keys & set(recs)


def due_weekly(history: list[dict], cfg: dict | None = None, today: dt.date | None = None) -> list[int]:
    """Favourite surahs (config "weekly_surahs") not posted as a short in the last 7 days, longest gap first."""
    cfg = cfg if cfg is not None else config()
    today = today or dt.date.today()
    last: dict[int, str] = {}
    for h in history:
        pid = str(h.get("passage", ""))
        if not pid or pid.startswith("long:") or not h.get("date"):
            continue
        su = int(pid.split(":")[0])
        last[su] = max(last.get(su, ""), h["date"])
    # config "surah_gap_days": a surah that does especially well can come back sooner, e.g. {"1": 3}
    gaps = {str(k): max(1, int(v)) for k, v in (cfg.get("surah_gap_days") or {}).items()}

    def cutoff(su: int) -> str:
        return (today - dt.timedelta(days=gaps.get(str(su), 7) - 1)).isoformat()
    due = [su for su in cfg.get("weekly_surahs") or [] if last.get(su, "") < cutoff(su)]
    return sorted(due, key=lambda su: last.get(su, ""))


def live_keys() -> set[str]:
    """Reciters whose recordings were made in the mosque during prayer ("live": true in reciters.json)."""
    return {k for k, r in recitation.reciters().items() if r.get("live")}


def variant(cfg: dict, slot_id: str, day: dt.date) -> str:
    """Which test a slot runs on a day (config "tests"): "live", "arabic" or "" for the standard video.
    Each test has a slot and runs on even or odd days, so the other days stay as the comparison."""
    for name, t in (cfg.get("tests") or {}).items():
        if t.get("off") or t.get("slot") != slot_id:
            continue
        even = day.toordinal() % 2 == 0
        if t.get("days", "all") == "all" or (t["days"] == "even") == even:
            return name
    return ""


def hook_style(rng: random.Random, cfg: dict | None = None) -> str:
    """"you" (a line that speaks to the viewer) or "verse" (the verse's words): half and half at first,
    then leaning toward whichever does better, never below 1 in 4."""
    cfg = cfg if cfg is not None else config()
    if cfg.get("hook_style") in ("you", "verse"):  # the test is over: one style for every video
        return cfg["hook_style"]
    if not cfg.get("hook_test", True):
        return "verse"
    w = stats.weights().get("hook", {})
    wy, wv = float(w.get("you", 1.0)), float(w.get("verse", 1.0))
    p = min(max(wy / (wy + wv), 0.25), 0.75)
    return "you" if rng.random() < p else "verse"


def remake_pick(history: list[dict], rng: random.Random, cfg: dict | None = None,
                today: dt.date | None = None) -> tuple[dict, str, str] | None:
    """At most once a week: (passage, reciter, "date_slot" of the original) for a clear winner, remade
    with a different voice (the top voices first) and new footage. None when there is nothing to do."""
    cfg = cfg if cfg is not None else config()
    rc = cfg.get("remake") or {}
    if not rc or rc.get("off"):
        return None
    today = today or dt.date.today()
    every, min_age = int(rc.get("every_days", 7)), int(rc.get("min_age_days", 7))
    min_score = float(rc.get("min_score", 0.7))
    since = (today - dt.timedelta(days=every - 1)).isoformat()
    if any(h.get("remake_of") and h.get("date", "") >= since for h in history):
        return None
    done = {h["remake_of"] for h in history if h.get("remake_of")}
    oldest = (today - dt.timedelta(days=min_age)).isoformat()
    used_pairs = {(h["passage"], h["reciter"]) for h in history}
    recs, focus, catalog = recitation.reciters(), focus_keys(cfg), by_id()
    tier = lambda k: TIER_WEIGHT.get(recs[k]["tier"], 1.0)
    for v in stats.video_scores():
        if v["score"] < min_score:
            break
        key = f"{v['date']}_{v['slot']}"
        p = catalog.get(v["passage"])
        if key in done or v["date"] > oldest or not p or p.get("long") or v["reciter"] not in recs:
            continue
        order = (_weighted_order(sorted(focus), tier, rng) +
                 _weighted_order(sorted(set(recs) - focus), tier, rng))
        for rk in order:
            if recs[rk]["tag"] == recs[v["reciter"]]["tag"] or (v["passage"], rk) in used_pairs:
                continue
            try:
                _, span = make.plan_span(p, rk)
            except Exception:
                continue
            if span:
                return p, rk, key
    return None


def choose(n: int, history: list[dict], rng: random.Random | None = None,
           passage_gap: int = 80, reciter_gap: int = 3, long: bool = False, cfg: dict | None = None,
           exclude: set[str] | frozenset = frozenset(), today: dt.date | None = None,
           only_reciters: set[str] | None = None, pool: list[dict] | None = None) -> list[tuple[dict, str]]:
    """Return n (passage, reciter_key) pairs that fit the length limit (long: from the weekly long list).
    exclude: passage keys already taken (e.g. by a remake in the same run).
    only_reciters: pick the reciter from these keys only (e.g. the live recordings test).
    pool: pick from these passages instead of the daily list (the special formats)."""
    rng = rng or random.Random()
    cfg = cfg if cfg is not None else config()
    recs = recitation.reciters()
    learned = stats.weights()  # from post stats (state/stats_weights.json); empty = neutral
    trending = trends.weights()  # from popular Quran Shorts on YouTube (state/trends.json); empty = neutral
    recent_p = {h["passage"] for h in history[-passage_gap:]}
    recent_r = [h["reciter"] for h in history[-reciter_gap:]]
    used_pairs = {(h["passage"], h["reciter"]) for h in history}
    picks: list[tuple[dict, str]] = []
    special = pool is not None
    pool = pool if special else (long_passages() if long else passages())
    if long:  # long videos come once a week: look back over the last dozen of them
        recent_p = set(list(dict.fromkeys(h["passage"] for h in history if h["passage"].startswith("long:")))[-12:])
    pool = [p for p in pool if passage_key(p) not in exclude]
    ps = [p for p in pool if passage_key(p) not in recent_p] or pool
    p_weight = lambda p: (PRIORITY_WEIGHT.get(p["priority"], 1.0) * stats.weight("theme", p.get("theme", ""), learned)
                          * trends.weight("surah", p["surah"], trending))
    r_weight = lambda k: (TIER_WEIGHT.get(recs[k]["tier"], 1.0) * stats.weight("reciter", k, learned)
                          * trends.weight("reciter", k, trending))
    order = _weighted_order(ps, p_weight, rng)
    if not long and not special:  # one favourite surah that is due this week goes first, even if used recently
        for su in due_weekly(history, cfg, today)[:1]:
            fav = [p for p in pool if p["surah"] == su]
            if fav:
                first = _weighted_order(fav, p_weight, rng)[0]
                order = [first] + [p for p in order if p is not first]
    focus = focus_keys(cfg)
    share = float((cfg.get("focus_reciters") or {}).get("share", 0.7))
    for p in order:
        if len(picks) >= n:
            break
        if any(passage_key(p) == passage_key(q) for q, _ in picks):
            continue
        taken_r = recent_r + [r for _, r in picks]
        ranked = _weighted_order(list(recs), r_weight, rng)
        top_first = rng.random() < share  # the top voices get first try on most videos
        ranked = sorted(ranked, key=lambda k: (k in focus) != top_first)
        if only_reciters is not None:
            ranked = [k for k in ranked if k in only_reciters]
        for rk in ranked:
            if rk in taken_r or (passage_key(p), rk) in used_pairs:
                continue
            # one Abdul Basit style per batch is plenty
            if recs[rk]["tag"] in {recs[r]["tag"] for _, r in picks}:
                continue
            try:
                _, span = make.plan_span(p, rk)
            except Exception:
                continue
            if span:
                picks.append((p, rk))
                break
    return picks


# ------------------------------------------------------------------ formats --
FORMAT_PRIOR = {"standard": 2.0, "parable": 1.0, "reciters": 0.7, "story": 1.0, "quiz": 0.5, "hadith": 1.0}
FRIDAY = 4  # Monday is 0


def scheduled_format(cfg: dict, slot_id: str, day: dt.date) -> str:
    """Formats tied to the calendar: Ramadan (config "ramadan": start date, days, slot) and the
    Friday Surah Al-Kahf reminder (config "friday_kahf": slot). "" when nothing is scheduled."""
    rc = cfg.get("ramadan") or {}
    if rc.get("start") and not rc.get("off") and slot_id == rc.get("slot", "A"):
        n = (day - dt.date.fromisoformat(rc["start"])).days + 1
        if 1 <= n <= int(rc.get("days", 30)):
            return "ramadan"
    fk = cfg.get("friday_kahf") or {}
    if not fk.get("off") and day.weekday() == FRIDAY and slot_id == fk.get("slot", "C"):
        return "kahf"
    return ""


def ramadan_day(cfg: dict, day: dt.date) -> int:
    return (day - dt.date.fromisoformat((cfg.get("ramadan") or {})["start"])).days + 1


def choose_format(rng: random.Random, cfg: dict | None = None) -> str:
    """The kind of video for a free slot. Starts from config "formats" (or FORMAT_PRIOR), then follows
    what does well: our own post stats (factor "format") and the Gemini research priors. Every format
    keeps at least an 8% chance, so a format that starts badly still gets measured. A weight of 0 in
    config "formats" switches a format off."""
    cfg = cfg if cfg is not None else config()
    prior = {**FORMAT_PRIOR, **(cfg.get("formats") or {})}
    names = [f for f, w in prior.items() if f in FORMAT_PRIOR and float(w) > 0] or ["standard"]
    learned = stats.weights().get("format", {})
    try:
        import research
        hinted = research.priors().get("format", {})
    except Exception:
        hinted = {}
    w = {f: float(prior[f]) * float(learned.get(f, 1.0)) * float(hinted.get(f, 1.0)) for f in names}
    total = sum(w.values()) or 1.0
    floor = min(0.08, 1.0 / len(w))
    r, acc = rng.random(), 0.0
    for f in names:
        acc += floor + (1 - floor * len(w)) * w[f] / total
        if r <= acc:
            return f
    return names[-1]


def _recent_keys(history: list[dict], n: int = 60) -> set[str]:
    return {h.get("passage") for h in history[-n:]}


def pick_format(fmt: str, history: list[dict], rng: random.Random, cfg: dict, day: dt.date,
                exclude: set[str]) -> dict | None:
    """What to make for a slot of a given format: {"passage", "reciter", ...extra}. None if nothing fits
    (the caller then falls back to a standard video)."""
    recent = _recent_keys(history) | set(exclude)
    if fmt == "ramadan":
        plan = {p["day"]: p for p in ramadan_plan()}
        p = plan.get(ramadan_day(cfg, day))
        got = choose(1, history, rng, cfg=cfg, pool=[p], passage_gap=0) if p else []
        if not got:
            return None
        last_ten = ramadan_day(cfg, day) > 20
        hook = f"Ramadan day {p['day']}" + (" | the last ten nights" if last_ten else "") + f": {p['hook']}"
        return {"passage": got[0][0], "reciter": got[0][1], "hook_override": hook}
    if fmt == "kahf":
        pool = [p for p in passages() if p["surah"] == 18] + [p for p in parables() if p["surah"] == 18]
        fresh = [p for p in pool if p["id"] not in recent] or pool
        got = choose(1, history, rng, cfg=cfg, pool=fresh, passage_gap=0)
        if not got:
            return None
        return {"passage": got[0][0], "reciter": got[0][1],
                "hook_override": "It's Friday. Have you read Surah Al-Kahf today?"}
    if fmt == "parable":
        pool = [p for p in parables() if p["id"] not in recent] or parables()
        got = choose(1, history, rng, cfg=cfg, pool=pool, passage_gap=0)
        return {"passage": got[0][0], "reciter": got[0][1], "prompts": got[0][0].get("scenes")} if got else None
    if fmt == "story":
        used = {h.get("story") for h in history[-40:]}
        by = {p["id"]: p for p in passages()}
        options = [st for st in stories() if st["id"] not in used and st["passage"] in by
                   and st["passage"] not in recent] or [st for st in stories() if st["passage"] in by]
        rng.shuffle(options)
        for st in options:
            got = choose(1, history, rng, cfg=cfg, pool=[by[st["passage"]]], passage_gap=0)
            if got:
                return {"passage": got[0][0], "reciter": got[0][1], "story": st["lines"], "story_id": st["id"]}
        return None
    if fmt == "hadith":
        import hadith_check  # only hadiths that match the source data (it raises when it cannot check)
        items = hadith_check.usable(hadiths())
        # every hadith once before any comes back: the ones never posted first, then the longest ago
        last = {h["hadith"]: i for i, h in enumerate(history) if h.get("hadith")}
        weight = lambda h: PRIORITY_WEIGHT.get(h.get("priority", 2), 1.0)
        order = _weighted_order([h for h in items if h["id"] not in last], weight, rng) + \
            sorted([h for h in items if h["id"] in last], key=lambda h: last[h["id"]])
        # a passage recited in the last videos waits, if another hadith can go first
        order = [h for h in order if h["passage"] not in recent] + [h for h in order if h["passage"] in recent]
        for h in order:
            got = choose(1, history, rng, cfg=cfg, pool=[hadith_passage(h)], passage_gap=0)
            if got:
                return {"passage": got[0][0], "reciter": got[0][1], "hadith": h}
        return None
    if fmt == "quiz":
        ids = set(cfg.get("quiz_passages") or QUIZ_PASSAGES)
        pool = [p for p in passages() if p["id"] in ids and p["id"] not in recent] or \
               [p for p in passages() if p["id"] in ids]
        got = choose(1, history, rng, cfg=cfg, pool=pool, passage_gap=0)
        return {"passage": got[0][0], "reciter": got[0][1]} if got else None
    if fmt == "reciters":
        pool = [p for p in reciters_ayat() if p["id"] not in recent] or reciters_ayat()
        recs = recitation.reciters()
        focus = focus_keys(cfg)
        tier = lambda k: TIER_WEIGHT.get(recs[k]["tier"], 1.0) * trends.weight("reciter", k, trends.weights())
        for p in _weighted_order(pool, lambda p: PRIORITY_WEIGHT.get(p.get("priority", 2), 1.0), rng):
            order = _weighted_order(sorted(focus), tier, rng) + _weighted_order(sorted(set(recs) - focus), tier, rng)
            voices = make.reciters_fit(p, order, want=int(cfg.get("reciters_count", 4)))
            if voices:
                return {"passage": p, "reciter": voices[0][0], "voices": voices}
        return None
    return None


# well-known openings people can recognise (the surah's name is only shown at the end)
QUIZ_PASSAGES = ["67:1-5", "55:1-13", "36:1-12", "18:1-5", "112:1-4", "113:1-5", "114:1-6", "103:1-3",
                 "108:1-3", "97:1-5", "94:1-8", "93:1-11", "101:1-11", "102:1-8", "109:1-6", "110:1-3",
                 "87:1-9", "95:1-8", "81:1-14", "56:1-12", "20:1-8", "73:1-9"]
