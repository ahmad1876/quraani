"""Daily job: keep the next few days of TikTok / Instagram / YouTube Shorts / Facebook Reels posts scheduled.

Run by GitHub Actions once a day. Safe to re-run: filled slots are skipped.
  python scripts/daily.py             # render, publish to GitHub Pages, schedule on Buffer
  python scripts/daily.py --dry-run   # render only
"""
from __future__ import annotations

import argparse
import datetime as dt
import random
import sys
import traceback
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import buffer_api  # noqa: E402
import captions  # noqa: E402
import facebook_api  # noqa: E402
import footage  # noqa: E402
import make  # noqa: E402
import planner  # noqa: E402
import quran  # noqa: E402
import recitation  # noqa: E402
import research  # noqa: E402
import stats  # noqa: E402
import storage  # noqa: E402
import trends  # noqa: E402
from common import STATE, config, load_json, save_json  # noqa: E402

PLATFORMS = ("tiktok", "instagram", "youtube", "facebook")  # facebook: posted directly, not through Buffer


def platform_on(cfg: dict, platform: str, slot_id: str, day: dt.date) -> bool:
    """config "platform_plan" can pause a platform or limit it to some slots from a date on."""
    rules = sorted(cfg.get("platform_plan", {}).get(platform, []), key=lambda r: r["from"])
    current = None
    for r in rules:
        if r["from"] <= day.isoformat():
            current = r
    return current is None or slot_id in current.get("slots", [])


def active_slot(cfg: dict, slot: dict, day: dt.date) -> dict:
    """The slot with only the platforms that post on that day. A weekly slot with "replaces" (the Friday
    long video) takes the place of that slot's posts on its days, so the posts per day stay the same."""
    out = {k: v for k, v in slot.items() if k not in PLATFORMS or platform_on(cfg, k, slot["id"], day)}
    for other in cfg.get("slots", []):
        if other.get("replaces") == slot["id"] and day.weekday() in other.get("weekdays", []):
            for p in PLATFORMS:
                if other.get(p) and platform_on(cfg, p, other["id"], day):
                    out.pop(p, None)
    return out


def open_slots(cfg: dict, schedule: dict, now: dt.datetime, days_ahead: int) -> list[tuple[dt.date, dict]]:
    tz = now.tzinfo
    out = []
    for d in range(0, days_ahead + 1):
        day = (now + dt.timedelta(days=d)).date()
        for slot in cfg["slots"]:
            if schedule.get(day.isoformat(), {}).get(slot["id"]):
                continue
            if "weekdays" in slot and day.weekday() not in slot["weekdays"]:  # e.g. the weekly long video
                continue
            slot = active_slot(cfg, slot, day)
            times = [slot[p] for p in PLATFORMS if slot.get(p)]
            if not times:  # nothing posts from this slot on that day
                continue
            latest = max(dt.datetime.combine(day, dt.time.fromisoformat(t), tz) for t in times)
            if latest < now + dt.timedelta(minutes=50):  # every post time of this slot is too close or past
                continue
            out.append((day, slot))
    return out



def due_utc(day: dt.date, when: str, tz) -> dt.datetime:
    return dt.datetime.combine(day, dt.time.fromisoformat(when), tz).astimezone(dt.timezone.utc)


def post_one(platform: str, ch: dict, due: dt.datetime, meta: dict, rec: dict, url: str, cfg: dict) -> dict:
    """Schedule one video on one channel (Buffer, or the Facebook Page directly). Returns the history record."""
    if platform == "facebook" and float(meta.get("duration") or 0) > facebook_api.MAX_SEC:
        raise ValueError(f"longer than the {facebook_api.MAX_SEC} s Facebook allows for a Reel")
    text = captions.build(meta, platform, rec["tag"], credit=cfg.get("credit_footage", True),
                          handle=cfg.get("handle", ""), ask=cfg.get("comment_prompt", True),
                          ig_ask=cfg.get("instagram_ask", "share"))
    if platform == "facebook":
        return facebook_api.schedule_reel(ch, text, url, due)
    post = buffer_api.schedule_video(
        ch, text, url, due.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        youtube_title=captions.youtube_title(meta) if platform == "youtube" else "",
        ai=bool(meta.get("ai_visuals")))
    return {"id": post["id"], "due": post.get("dueAt") or due.isoformat()}


def caption_meta(entry: dict) -> dict:
    """Rebuild the caption fields for a video that is already online (from its history entry)."""
    ch, rng = entry["ref"].split(":")
    a, b = (rng.split("-") + [rng])[:2]
    ch, a, b = int(ch), int(a), int(b)
    passage = planner.by_id().get(entry["passage"], {})
    rec = recitation.reciters()[entry["reciter"]]
    return {
        "passage": entry["passage"], "ref": entry["ref"], "surah": ch, "duration": entry.get("duration"),
        "surah_en": quran.chapter(ch)["name_en"], "reciter": entry["reciter"], "reciter_en": rec["name_en"],
        "hook": entry.get("hook") or make.hook_text(passage, entry.get("hook_style", "verse")),
        "theme": passage.get("theme", ""), "format": entry.get("format", "standard"),
        "ai_visuals": bool(entry.get("ai_visuals")), "voice_names": entry.get("voice_names", []),
        "story_lines": next((st["lines"] for st in planner.stories() if st["id"] == entry.get("story")), []),
        "lang": "ar" if entry.get("variant") == "arabic" else "", "surah_ar": quran.chapter(ch)["name_ar"],
        "reciter_ar": rec["name_ar"], "arabic": " ".join(quran.verse(f"{ch}:{k}")["text"] for k in range(a, b + 1)),
        "translation": make.join_translation([quran.verse(f"{ch}:{k}")["translation"] for k in range(a, b + 1)]),
        "sources": sorted({c.split(":")[0] for c in entry.get("clips", []) if c.split(":")[0] in ("pexels", "mixkit")}),
    }


def backfill(cfg: dict, history: list[dict], chans: dict, tz) -> int:
    """Add posts that are missing for videos already online: a channel connected later
    (e.g. YouTube) or a post that failed on an earlier run. Only for times still ahead."""
    slots = {s["id"]: s for s in cfg["slots"]}
    soon = dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=20)
    added = 0
    for entry in history:
        slot = slots.get(entry.get("slot"))
        if not slot or not entry.get("url") or "posts" not in entry:
            continue
        day = dt.date.fromisoformat(entry["date"])
        slot = active_slot(cfg, slot, day)
        todo = [p for p in PLATFORMS if slot.get(p) and chans.get(p) and p not in entry["posts"]
                and due_utc(day, slot[p], tz) > soon]
        if not todo:
            continue
        if not storage.is_live(entry["url"]):
            print(f"   {entry['ref']}: video no longer online, cannot add {todo}", flush=True)
            continue
        meta = caption_meta(entry)
        rec = recitation.reciters()[entry["reciter"]]
        for platform in todo:
            try:
                entry["posts"][platform] = post_one(platform, chans[platform], due_utc(day, slot[platform], tz),
                                                    meta, rec, entry["url"], cfg)
                added += 1
                print(f"   {entry['ref']}: added {platform} for {day} {slot[platform]}", flush=True)
            except buffer_api.QueueFull as e:
                print(f"   {entry['ref']}: {platform} queue is full, will retry next run ({e})", flush=True)
            except Exception as e:
                print(f"   {entry['ref']}: {platform} failed: {e}", flush=True)
    return added

def render(passage: dict, rk: str, out: Path, history: list[dict], cfg: dict, rng: random.Random, kind: str,
           extra: dict) -> dict:
    """Make one video of the format in `extra` (from the planning step, or rebuilt by rerender_extra)."""
    seed = rng.randint(0, 10 ** 6)
    if extra.get("format") == "reciters":
        return make.make_reciters_video(passage, extra["voices"], out, history=history, handle=cfg.get("handle", ""),
                                        seed=seed, preset=cfg.get("x264_preset", "medium"),
                                        english=cfg.get("english", True), visual=extra.get("visual", "stock"),
                                        follow_along=cfg.get("follow_along", True), clip_ids=extra.get("clip_ids"))
    return make.make_video(passage, rk, out, history=history, handle=cfg.get("handle", ""),
                           seed=seed, preset=cfg.get("x264_preset", "medium"),
                           english=cfg.get("english", True), hook_title=cfg.get("hook_title", True),
                           hook_style=extra.get("hook_style") or planner.hook_style(rng, cfg),
                           comment_prompt=cfg.get("comment_prompt_on_screen", False),
                           follow_along=cfg.get("follow_along", True),
                           lang="ar" if kind == "arabic" else "", fmt=extra.get("format", "standard"),
                           visual=extra.get("visual", "stock"), story=extra.get("story"),
                           hook_override=extra.get("hook_override", ""), prompts=extra.get("prompts"),
                           clip_ids=extra.get("clip_ids"))


def rerender_extra(entry: dict, cfg: dict) -> dict:
    """The planning details of a video already in history, so it can be made again the same way."""
    fmt = entry.get("format", "standard")
    passage = planner.by_id().get(entry["passage"], {})
    extra = {"format": fmt, "visual": entry.get("visual", "stock"),
             "hook_style": entry.get("hook_style", "verse")}  # the same opening line as its captions
    if fmt in ("kahf", "ramadan", "quiz"):
        extra["hook_override"] = entry.get("hook", "")
    if fmt == "story":
        extra["story"] = next((st["lines"] for st in planner.stories() if st["id"] == entry.get("story")), None)
        extra["story_id"] = entry.get("story", "")
    if fmt == "parable":
        extra["prompts"] = passage.get("scenes")
    if fmt == "reciters":
        keys = entry.get("voices") or [entry["reciter"]]
        extra["voices"] = make.reciters_fit(passage, keys, want=len(keys))
        if len(extra["voices"]) != len(keys):
            raise ValueError("the same voices no longer fit")
    return extra


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--days", type=int)
    ap.add_argument("--max", type=int, default=0, help="render at most this many videos this run")
    ap.add_argument("--out", default=str(ROOT / "out"))
    args = ap.parse_args()

    cfg = config()
    tz = ZoneInfo(cfg.get("timezone", "Africa/Johannesburg"))
    now = dt.datetime.now(tz)
    history = load_json(STATE / "history.json", []) or []
    schedule = load_json(STATE / "schedule.json", {}) or {}
    days_ahead = args.days if args.days is not None else int(cfg.get("days_ahead", 2))

    chans = {}
    if not args.dry_run:
        chans = buffer_api.pick_channels()
        print("Buffer channels:", {k: v["name"] for k, v in chans.items()})
        missing = [p for p in ("tiktok", "instagram") if p not in chans]
        if missing:
            print(f"WARNING: connect {missing} in Buffer - those posts are skipped")
        if not chans:
            print("No Buffer channels connected - nothing to schedule.")
            return 1
        if facebook_api.token():  # the Facebook Page is posted to directly (Buffer Free has 3 channels)
            try:
                chans["facebook"] = facebook_api.page()
                print("Facebook Page:", chans["facebook"]["name"], flush=True)
            except Exception as e:
                print(f"WARNING: Facebook skipped this run ({e})", flush=True)
                # shown on the run's summary page on GitHub, so a broken token does not go unnoticed
                print(f"::warning title=Facebook is not posting::{' '.join(str(e).split())[:300]}", flush=True)
        added = backfill(cfg, history, chans, tz)
        if added:
            save_json(STATE / "history.json", history[-2000:])
            print(f"Added {added} missing post(s) for videos already online.", flush=True)
        if cfg.get("learn_from_stats", True):
            try:  # best effort: never let stats stop the posting
                print(stats.update(history, chans), "(see state/stats.md)", flush=True)
            except Exception as e:
                if "insights:read" in str(e):
                    print("stats: skipped - the Buffer API key needs the insights:read permission. Make a new key in "
                          "Buffer (Settings > API) with account:read, posts:read, posts:write and insights:read, and "
                          "paste it over the BUFFER_API_KEY secret.", flush=True)
                else:
                    print(f"stats: skipped this run ({type(e).__name__}: {str(e)[:300]})", flush=True)
        if cfg.get("learn_from_trends", True):
            try:  # best effort, like the stats step
                print(trends.update(), flush=True)
            except Exception as e:
                print(f"trends: skipped this run ({type(e).__name__}: {str(e)[:300]})", flush=True)
        if cfg.get("research", True):
            try:  # best effort too: Gemini watches the week's most viewed Quran Shorts
                print(research.update(), flush=True)
            except Exception as e:
                print(f"research: skipped this run ({type(e).__name__}: {str(e)[:300]})", flush=True)

    slots = open_slots(cfg, schedule, now, days_ahead)
    if args.max:
        slots = slots[: args.max]
    if not slots:
        print("Nothing to do: the next", days_ahead, "days are already scheduled.")
        return 0
    rng = random.Random()
    # the weekly long slot picks from the long list; the rest from the daily shorts
    longs = [x for x in slots if x[1].get("long")]
    slots = [x for x in slots if not x[1].get("long")] + longs
    n_short = len(slots) - len(longs)
    # each short slot is picked on its own, so a test slot (config "tests") can have its own rules:
    # "live" takes a reciter recorded in the mosque, "arabic" makes the Arabic-only version
    variants = [planner.variant(cfg, s["id"], d) for d, s in slots[:n_short]]
    # at most once a week, the first standard slot remakes a clear winner with another top voice
    remake = planner.remake_pick(history, rng, cfg) if "" in variants else None
    remake_at = variants.index("") if remake else -1
    if remake:
        print(f"Remaking the winner of {remake[2]} ({remake[0]['id']}) with {remake[1]}", flush=True)
    picks, remakes, kinds, taken, extras = [], [], [], [], []
    for i, (day, slot) in enumerate(slots[:n_short]):
        extra = {"format": "standard"}
        # the kind of video: Ramadan or the Friday Al-Kahf reminder when the calendar says so, the
        # tests and remakes as before, otherwise a format chosen by what does best (planner.choose_format)
        fmt = planner.scheduled_format(cfg, slot["id"], day)
        if not fmt and i != remake_at and not variants[i]:
            fmt = planner.choose_format(rng, cfg)
        if fmt and fmt != "standard":
            try:
                got_fmt = planner.pick_format(fmt, history + taken, rng, cfg, day, {t["passage"] for t in taken})
            except Exception as e:
                print(f"   {fmt}: nothing picked ({type(e).__name__}: {str(e)[:200]})", flush=True)
                got_fmt = None
            if got_fmt:
                extra = {**got_fmt, "format": fmt}
        if extra["format"] != "standard":
            pick = (extra.pop("passage"), extra.pop("reciter"))
        elif i == remake_at:
            pick = (remake[0], remake[1])
        else:
            got = planner.choose(1, history + taken, rng, cfg=cfg, exclude={t["passage"] for t in taken}, today=day,
                                 only_reciters=planner.live_keys() if variants[i] == "live" else None)
            if not got:
                break
            pick = got[0]
        # the background source: AI scenes for a parable when Cloudflare is set up, otherwise learned
        allowed = footage.available_visuals(cfg)
        if extra["format"] == "parable" and "ai" in allowed and cfg.get("parable_ai", True):
            extra["visual"] = "ai"
        else:
            extra["visual"] = footage.choose_visual(rng, cfg, allowed)
        picks.append(pick)
        extras.append(extra)
        remakes.append(remake[2] if i == remake_at and extra["format"] == "standard" else None)
        kinds.append(variants[i] if extra["format"] == "standard" else "")
        # counts as already taken: its passage, reciter and surah are not picked again in this run
        taken.append({"passage": planner.passage_key(pick[0]), "reciter": pick[1], "date": day.isoformat()})
    if longs:
        long_picks = planner.choose(len(longs), history, rng, long=True, cfg=cfg)
        if len(picks) < n_short:  # keep each pick next to its own kind of slot
            slots = slots[:len(picks)] + longs
        picks += long_picks
        remakes += [None] * len(long_picks)
        kinds += [""] * len(long_picks)
        extras += [{"format": "standard", "visual": footage.choose_visual(rng, cfg)} for _ in long_picks]
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    errors = 0

    # 1) render everything first
    made = []
    for (day, slot), (passage, rk), again, kind, extra in zip(slots, picks, remakes, kinds, extras):
        rec = recitation.reciters()[rk]
        fmt = extra.get("format", "standard")
        name = f"{day.isoformat()}_{slot['id']}_{passage['id'].replace(':', '-')}_{rk}.mp4"
        out = out_dir / name
        print(f"\n== {day} slot {slot['id']}: {passage['id']} / {rec['name_en']} ({fmt}, {extra.get('visual')})",
              flush=True)
        try:
            meta = render(passage, rk, out, history, cfg, rng, kind, extra)
            meta["variant"] = kind or "standard"
            meta["story_lines"] = extra.get("story") or []
            meta["story_id"] = extra.get("story_id", "")
        except Exception:
            traceback.print_exc()
            errors += 1
            continue
        verdict = research.review(out, meta)  # Gemini watches it first (when GEMINI_API_KEY is set)
        if verdict and verdict.get("reject"):
            print(f"   Gemini review: {verdict.get('why', 'rejected')} - making it again with other footage",
                  flush=True)
            try:
                meta = render(passage, rk, out, history + [{"clips": meta["clips"]}], cfg, rng, kind,
                              {**extra, "visual": "stock" if extra.get("visual") == "ai" else extra.get("visual")})
                meta["variant"] = kind or "standard"
                meta["story_lines"] = extra.get("story") or []
                meta["story_id"] = extra.get("story_id", "")
                verdict = research.review(out, meta)
            except Exception:
                traceback.print_exc()
                errors += 1
                continue
            if verdict and verdict.get("reject"):
                print(f"   Gemini review rejected it again ({verdict.get('why', '')}): skipped", flush=True)
                errors += 1
                continue
        if verdict:
            meta["review"] = {k: verdict[k] for k in ("score", "why") if k in verdict}
        print(f"   rendered {meta['ref']} ({meta['duration']}s, {Path(out).stat().st_size / 1e6:.1f} MB, "
              f"opening line: {meta['hook_style']}, follow-along: {meta['follow_along']}, "
              f"kind: {meta['variant']})", flush=True)
        made.append((day, slot, rec, meta, out, again))
        # rotation memory so the next video in this run avoids the same clips/themes
        history.append({"passage": meta["passage"], "reciter": rk, "clips": meta["clips"],
                        "footage_theme": meta.get("footage_theme", ""), "_tmp": True})
    history = [h for h in history if not h.get("_tmp")]
    if not made:
        return 1
    if args.dry_run:
        return 1 if errors else 0

    # 2) one publish for the whole batch (keeps files that still have posts waiting)
    keep = storage.pending_names(history, dt.datetime.now(dt.timezone.utc))
    urls = storage.publish([str(m[4]) for m in made], keep)
    print("\nPublished:", *urls.values(), sep="\n  ", flush=True)

    # 3) schedule on Buffer
    for day, slot, rec, meta, out, again in made:
        url = urls[out.name]
        entry = {"date": day.isoformat(), "slot": slot["id"], "made": now.isoformat(timespec="seconds"),
                 **{k: meta[k] for k in ("passage", "ref", "reciter", "duration", "clips", "hook_style",
                                         "follow_along", "variant")},
                 "format": meta.get("format", "standard"), "visual": meta.get("visual", "stock"),
                 "hook": meta.get("hook", ""),
                 **({"ai_visuals": True} if meta.get("ai_visuals") else {}),
                 **({"story": meta["story_id"]} if meta.get("story_id") else {}),
                 **({"voices": meta["voices"], "voice_names": meta["voice_names"]} if meta.get("voices") else {}),
                 **({"review": meta["review"]} if meta.get("review") else {}),
                 "footage_theme": meta.get("footage_theme", ""), "url": url, "posts": {}}
        if again:
            entry["remake_of"] = again
        for platform in PLATFORMS:
            when, ch = slot.get(platform), chans.get(platform)
            if not when or not ch:
                continue
            due = due_utc(day, when, tz)
            if due < dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=15):
                print(f"   {meta['ref']}: {platform} time {day} {when} has passed, skipped", flush=True)
                continue
            try:
                entry["posts"][platform] = post_one(platform, ch, due, meta, rec, url, cfg)
                print(f"   {meta['ref']}: scheduled on {platform} for {day} {when} ({ch['name']})", flush=True)
            except buffer_api.QueueFull as e:
                print(f"   {meta['ref']}: {platform} queue is full, will retry next run ({e})", flush=True)
            except Exception as e:
                print(f"   {meta['ref']}: {platform} failed: {e}", flush=True)
                errors += 1
        history.append(entry)
        schedule.setdefault(day.isoformat(), {})[slot["id"]] = f"{meta['ref']}|{meta['reciter']}"
        save_json(STATE / "history.json", history[-2000:])
        cutoff = (now - dt.timedelta(days=30)).date().isoformat()
        save_json(STATE / "schedule.json", {d: v for d, v in schedule.items() if d >= cutoff})
        out.unlink(missing_ok=True)

    if len(picks) < len(slots):
        print(f"WARNING: only planned {len(picks)} of {len(slots)} slots")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
