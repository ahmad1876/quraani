"""Learn from what performs: post stats -> gentle weights for the next picks.

Each daily run (scripts/daily.py) calls update():
  1. fetch the stats of posts sent in the last few weeks into state/metrics.json: from Buffer when the
     key has insights:read (paid plans), and for YouTube straight from YouTube when YOUTUBE_API_KEY is set
     (free; Buffer still gives each post's link with posts:read). Instagram reels with no numbers take
     likes read by hand from state/instagram_seed.json
  2. score every video against a typical post of the same age on the same platform
     (0 = typical, +0.7 = about twice the views, -0.7 = about half)
  3. turn the scores into weights per passage theme, reciter and footage mood, pulled
     toward neutral while there are only a few posts, and kept between 0.6 and 1.8 so
     nothing is ever dropped: state/stats_weights.json (read by planner.py and footage.py)
  4. write a short readable summary to state/stats.md

Everything here is best effort: if Buffer or YouTube is unreachable the old weights stay in place.
"""
from __future__ import annotations

import datetime as dt
import json
import math
from collections import defaultdict
from statistics import median

import youtube
from common import CATALOG, STATE, config, load_json, save_json

METRICS = STATE / "metrics.json"
WEIGHTS = STATE / "stats_weights.json"
REPORT = STATE / "stats.md"
IG_SEED = STATE / "instagram_seed.json"  # likes read once by hand from Meta, for reels with no numbers yet
CHANNEL = STATE / "channel.json"  # the YouTube channel's subscribers and views, one row a day

WINDOW_DAYS = 21      # fetch posts sent in this window
REFRESH_HOURS = 20    # re-fetch a post's stats at most this often
FINAL_DAYS = 14       # after this the numbers barely move: stop refreshing
MIN_AGE_H = 44        # posts younger than this don't count toward the weights yet
PRIOR = 3.0           # shrinkage: a factor needs a few posts before it moves far from 1.0
STRENGTH = 0.8        # weight = exp(STRENGTH * score)
W_MIN, W_MAX = 0.6, 1.8
PLATFORM_NAMES = {"youtube": "YouTube", "instagram": "Instagram", "tiktok": "TikTok"}
BUFFER_PLATFORMS = ("youtube", "instagram", "tiktok")

POSTS_QUERY = """query($first: Int, $after: String, $input: PostsInput!) {
  posts(first: $first, after: $after, input: $input) {
    edges { node { id dueAt sentAt status externalLink metricsUpdatedAt metrics { type value } } }
    pageInfo { hasNextPage endCursor }
  }
}"""
# Without insights:read (Buffer Free) asking for metrics fails, so ask only for the link
POSTS_QUERY_LITE = POSTS_QUERY.replace(" metricsUpdatedAt metrics { type value }", "")
MATCH_HOURS = 3       # a YouTube upload this close to a post's send time is that post
BREAKOUT_VIEWS = 1500  # a Short with more views than this got past YouTube's first test audience
CHECK_HOURS = 12      # a post this old that Buffer has not sent, or YouTube does not show, is reported


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _when(s: str | None) -> dt.datetime | None:
    if not s:
        return None
    try:
        return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


# ------------------------------------------------------------------ fetch --
def fetch_sent(chans: dict, since: dt.datetime, gql=None) -> dict[str, dict]:
    """{post_id: node} for posts sent on our Buffer channels since `since`."""
    if gql is None:
        import buffer_api
        gql = buffer_api.gql
    by_org: dict[str, list[str]] = defaultdict(list)
    for ch in chans.values():
        if ch.get("organization"):
            by_org[ch["organization"]].append(ch["id"])
    out: dict[str, dict] = {}
    query = POSTS_QUERY
    for org, ids in by_org.items():
        after = None
        for _ in range(20):  # 20 pages x 50 posts is far more than a few weeks of posts
            variables = {"first": 50, "after": after, "input": {
                "organizationId": org,
                "filter": {"channelIds": ids, "status": ["sent"],
                           "dueAt": {"start": since.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
                                     "end": _now().strftime("%Y-%m-%dT%H:%M:%S.000Z")}},
                "sort": [{"field": "dueAt", "direction": "desc"}]}}
            try:
                data = gql(query, variables)["posts"]
            except Exception:
                if query is POSTS_QUERY_LITE:
                    raise
                query = POSTS_QUERY_LITE  # no insights:read: links only
                data = gql(query, variables)["posts"]
            for e in data.get("edges") or []:
                n = e["node"]
                out[n["id"]] = n
            page = data.get("pageInfo") or {}
            if not page.get("hasNextPage") or not page.get("endCursor"):
                break
            after = page["endCursor"]
    return out


def _passage_theme() -> dict[str, str]:
    ps = load_json(CATALOG / "passages.json", []) or []
    out = {p["id"]: p.get("theme", "") for p in ps}
    out.update({"long:" + p["id"]: p.get("theme", "") for p in load_json(CATALOG / "long_passages.json", []) or []})
    return out


def _visual(h: dict) -> str:
    first = (h.get("clips") or [""])[0].split(":")[0]
    return {"pattern": "pattern", "ai": "ai", "nasa": "nasa"}.get(first, "stock")


def collect(history: list[dict], chans: dict, gql=None) -> dict:
    """Refresh state/metrics.json from Buffer. Returns the metrics store."""
    store = load_json(METRICS, {}) or {}
    now = _now()
    themes = _passage_theme()
    wanted = {}
    for h in history:
        for platform, p in (h.get("posts") or {}).items():
            due = _when(p.get("due"))
            if platform not in BUFFER_PLATFORMS:
                continue
            if not p.get("id") or not due or due > now or due < now - dt.timedelta(days=WINDOW_DAYS):
                continue
            old = store.get(p["id"], {})
            fetched = _when(old.get("fetched"))
            if old.get("missing", 0) >= 3:  # deleted in Buffer (e.g. the paused TikTok posts): stop asking
                continue
            if fetched and (fetched > now - dt.timedelta(hours=REFRESH_HOURS)
                            or fetched > due + dt.timedelta(days=FINAL_DAYS)):
                continue
            wanted[p["id"]] = (platform, due, h)
    if wanted:
        nodes = fetch_sent(chans, min(w[1] for w in wanted.values()) - dt.timedelta(hours=1), gql=gql)
        for pid, (platform, due, h) in wanted.items():
            n = nodes.get(pid)
            if not n:
                old = store.get(pid, {})
                store[pid] = {**old, "platform": platform, "due": due.isoformat(), "date": h.get("date"),
                              "slot": h.get("slot"), "passage": h.get("passage"), "reciter": h.get("reciter"),
                              "fetched": now.isoformat(timespec="seconds"), "missing": old.get("missing", 0) + 1}
                continue
            m = {x["type"]: x["value"] for x in (n.get("metrics") or []) if x.get("type") is not None}
            old = store.get(pid, {})
            keep = {}
            if not m and old.get("m"):  # Buffer Free gives no numbers: keep the ones read elsewhere
                m, keep = old["m"], ({"source": old["source"]} if old.get("source") else {})
            store[pid] = {**keep, 
                "platform": platform, "due": due.isoformat(), "date": h.get("date"), "slot": h.get("slot"),
                "passage": h.get("passage"), "theme": themes.get(h.get("passage"), ""), "reciter": h.get("reciter"),
                "mood": h.get("footage_theme", ""), "duration": h.get("duration"), "link": n.get("externalLink"),
                "video": store.get(pid, {}).get("video"),
                # opening line test and follow-along text (only videos made since they exist record them)
                "hook_style": h.get("hook_style"), "follow_along": h.get("follow_along"),
                "remake_of": h.get("remake_of"), "variant": h.get("variant"),
                # the kind of video and its background source (videos from before they existed: standard/stock)
                "format": h.get("format", "standard"), "visual": h.get("visual") or _visual(h),
                "review_score": (h.get("review") or {}).get("score"),
                "fetched": now.isoformat(timespec="seconds"), "m": m,
            }
    if youtube.key():
        try:
            _youtube_numbers(store, [pid for pid, (platform, _, _) in wanted.items() if platform == "youtube"])
        except youtube.YouTubeError as e:
            print(f"stats: YouTube numbers skipped this run ({e})", flush=True)
    _instagram_seed(store)
    # forget posts that dropped out of the window long ago
    cutoff = now - dt.timedelta(days=60)
    store = {k: v for k, v in store.items() if (_when(v.get("due")) or now) > cutoff}
    save_json(METRICS, store)
    return store


def _youtube_numbers(store: dict, pids: list[str]) -> None:
    """Views, likes and comments of our YouTube posts, straight from YouTube (free API key)."""
    rows = {pid: store[pid] for pid in pids if pid in store and not store[pid].get("missing")}
    if not rows:
        return
    vid = {pid: r.get("video") or youtube.video_id(r.get("link")) for pid, r in rows.items()}
    unmatched = [pid for pid, v in vid.items() if not v]
    channel = (config().get("youtube_channel") or "").strip()
    if unmatched and channel:
        # Buffer gave no link: find the upload published closest to the post's send time
        try:
            ups = youtube.uploads(channel)
        except Exception as e:
            print(f"stats: could not list the YouTube channel's uploads ({str(e)[:200]})", flush=True)
            ups = []
        taken = {v for v in vid.values() if v}
        for pid in sorted(unmatched, key=lambda p: rows[p]["due"]):
            due = _when(rows[pid]["due"])
            near = [(abs((when - due).total_seconds()), v) for v, when in ups if v not in taken]
            near = [x for x in near if x[0] <= MATCH_HOURS * 3600]
            if near:
                vid[pid] = min(near)[1]
                taken.add(vid[pid])
    nums = youtube.stats([v for v in vid.values() if v])
    checked = _now().isoformat(timespec="seconds")
    for pid, v in vid.items():
        n = nums.get(v or "")
        if not n:
            if v:  # YouTube does not show it to the public: private, deleted, removed or still processing
                store[pid] = {**store[pid], "video": v, "link": f"https://youtube.com/shorts/{v}",
                              "yt": {"public": False, "checked": checked}}
            continue
        m = {"views": n["views"]}
        if n["likes"] is not None:
            m["likes"] = n["likes"]
        if n["comments"] is not None:
            m["comments"] = n["comments"]
        # what limits who sees the Short (only the ones that are set are kept)
        yt = {"public": n.get("privacy", "public") in ("public", ""), "checked": checked}
        for k in ("privacy", "upload", "kids", "age_limit", "blocked", "allowed_only"):
            if n.get(k) not in (None, False, 0, "", "public", "processed"):
                yt[k] = n[k]
        store[pid] = {**store[pid], "video": v, "link": f"https://youtube.com/shorts/{v}", "m": m, "source": "youtube",
                      "yt": yt}
    _channel_numbers(next((n.get("channel_id") for n in nums.values() if n.get("channel_id")), ""))
    missing = [pid for pid, v in vid.items() if not v]
    if missing:
        print(f"stats: {len(missing)} YouTube post(s) without a link from Buffer"
              + ("" if channel else ' - set "youtube_channel" in config.json (e.g. "@yourhandle") to find them'),
              flush=True)


def _channel_numbers(channel_id: str) -> None:
    """One row a day in state/channel.json: subscribers, channel views and videos (to see growth)."""
    if not channel_id:
        return
    try:
        c = youtube.channel_stats(channel_id)
    except Exception as e:
        print(f"stats: channel numbers skipped ({str(e)[:200]})", flush=True)
        return
    if not c:
        return
    rows = [r for r in (load_json(CHANNEL, []) or []) if r.get("date") != f"{_now():%Y-%m-%d}"]
    rows.append({"date": f"{_now():%Y-%m-%d}", **c})
    save_json(CHANNEL, rows[-400:])


def _instagram_seed(store: dict) -> None:
    """Reels with no numbers take their likes from state/instagram_seed.json (if it is there)."""
    seed = (load_json(IG_SEED, {}) or {}).get("likes") or {}
    for r in store.values():
        if r.get("platform") != "instagram" or (r.get("m") or {}) or not r.get("link"):
            continue
        code = r["link"].rstrip("/").rsplit("/", 1)[-1]
        if code in seed:
            r["m"], r["source"] = {"likes": seed[code]}, "instagram"


# ------------------------------------------------------------------ score --
def _views(m: dict) -> float | None:
    for k in ("views", "impressions", "reach", "viewers"):
        if m.get(k) is not None:
            return float(m[k])
    return None


def _value(r: dict, likes_only: bool = False) -> float | None:
    """The number a post is judged on: its views, or its likes for Instagram reels read without
    instagram_manage_insights (likes track reach closely there: a reel either reaches non-followers or not)."""
    m = r.get("m") or {}
    if r.get("source") == "instagram" and (likes_only or _views(m) is None):
        return float(m["likes"]) if m.get("likes") is not None else None
    return _views(m)


def _likes(m: dict) -> float:
    return float(m.get("likes") if m.get("likes") is not None else m.get("reactions") or 0)


def _residuals(rows: list[tuple[float, float]]) -> list[float]:
    """ln(value+1) minus what a typical post of that age gets (fit on ln(age) once there are enough posts)."""
    ys = [math.log(v + 1) for v, _ in rows]
    if len(rows) >= 8:
        xs = [math.log(max(a, 1.0)) for _, a in rows]
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        sxx = sum((x - mx) ** 2 for x in xs)
        b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx if sxx > 1e-9 else 0.0
        b = min(max(b, 0.0), 1.0)
        a = my - b * mx
        return [y - (a + b * x) for x, y in zip(xs, ys)]
    mid = median(ys)
    return [y - mid for y in ys]


def scores(store: dict, now: dt.datetime | None = None) -> dict[str, dict]:
    """Per post: {'score', 'views', 'likes', 'platform', ...}; only posts old enough to judge."""
    now = now or _now()
    by_platform: dict[str, list[tuple[str, dict]]] = defaultdict(list)
    for pid, r in store.items():
        due = _when(r.get("due"))
        if not due or due > now - dt.timedelta(hours=MIN_AGE_H) or _value(r) is None:
            continue
        # the weekly 3-minute videos are compared with each other, not with the daily shorts
        by_platform[r["platform"] + ("/long" if str(r.get("passage", "")).startswith("long:") else "")].append((pid, r))
    out = {}
    for platform, items in by_platform.items():
        if len(items) < 4:  # too few to say what "typical" is
            continue
        ages = [max((now - _when(r["due"])).total_seconds() / 86400, 1.0) for _, r in items]
        # one measure per platform: if some reels have only likes (views came later), judge all on likes
        likes_only = any(_views(r["m"]) is None for _, r in items)
        v_res = _residuals([(_value(r, likes_only), a) for (_, r), a in zip(items, ages)])
        l_res = _residuals([(_likes(r["m"]), a) for (_, r), a in zip(items, ages)])
        for (pid, r), vr, lr, age in zip(items, v_res, l_res, ages):
            out[pid] = {**r, "score": 0.75 * vr + 0.25 * lr, "views": _value(r, likes_only), "likes": _likes(r["m"]),
                        "age_days": round(age, 1)}
    return out


DEFAULTS = {"format": "standard", "visual": "stock"}
# what the weights are learned for, and the metrics field each one reads
FACTORS = {"theme": "theme", "reciter": "reciter", "mood": "mood", "hook": "hook_style", "kind": "variant",
           "format": "format", "visual": "visual"}


def video_scores(store: dict | None = None) -> list[dict]:
    """One score per video (its platforms averaged), best first: [{date, slot, passage, reciter, score, posts}]."""
    store = store if store is not None else (load_json(METRICS, {}) or {})
    per: dict[tuple, list[float]] = defaultdict(list)
    info = {}
    for r in scores(store).values():
        key = (r.get("date"), r.get("slot"), r.get("passage"))
        per[key].append(r["score"])
        info[key] = r
    out = [{"date": k[0], "slot": k[1], "passage": k[2], "reciter": info[k].get("reciter"),
            "score": sum(v) / len(v), "posts": len(v)} for k, v in per.items()]
    return sorted(out, key=lambda x: -x["score"])


def factor_table(post_scores: dict) -> dict[str, dict[str, dict]]:
    """{factor: {value: {'n', 'mean', 'shrunk', 'weight'}}} with one score per video (platforms averaged)."""
    per_video: dict[tuple, list[float]] = defaultdict(list)
    info = {}
    for r in post_scores.values():
        key = (r.get("date"), r.get("slot"), r.get("passage"))
        per_video[key].append(r["score"])
        info[key] = r
    acc: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for key, ss in per_video.items():
        s = sum(ss) / len(ss)
        r = info[key]
        for factor, field in FACTORS.items():
            val = r.get(field) or DEFAULTS.get(field)  # posts from before a field existed
            if val:
                acc[factor][val].append(s)
    table: dict[str, dict[str, dict]] = {}
    for factor, vals in acc.items():
        table[factor] = {}
        for v, ss in vals.items():
            shrunk = sum(ss) / (len(ss) + PRIOR)
            table[factor][v] = {"n": len(ss), "mean": round(sum(ss) / len(ss), 3), "shrunk": round(shrunk, 3),
                                "weight": round(min(max(math.exp(STRENGTH * shrunk), W_MIN), W_MAX), 3)}
    return table


# ---------------------------------------------------------------- weights --
def weights() -> dict[str, dict[str, float]]:
    """{'theme': {...}, 'reciter': {...}, 'mood': {...}, 'hook': {...}} -> weight (missing = 1.0). Never raises."""
    try:
        data = load_json(WEIGHTS, {}) or {}
        return {k: {v: min(max(float(x), W_MIN), W_MAX) for v, x in (data.get(k) or {}).items()}
                for k in FACTORS}
    except Exception:
        return {k: {} for k in FACTORS}


def weight(kind: str, value: str, table: dict | None = None) -> float:
    table = table if table is not None else weights()
    return float(table.get(kind, {}).get(value, 1.0))


# ----------------------------------------------------------------- report --
def _fmt(x: float) -> str:
    return f"{x:+.2f}"


def report(post_scores: dict, table: dict, store: dict, now: dt.datetime | None = None) -> str:
    now = now or _now()
    from zoneinfo import ZoneInfo
    sa = ZoneInfo("Africa/Johannesburg")
    lines = [f"# Quraani stats (updated {now.astimezone(sa):%Y-%m-%d %H:%M} SA time)", "",
             "Score = views (and a little likes) compared with a typical post of the same age on the same platform. "
             "0 is typical, +0.7 is about twice the views, -0.7 about half. Posts count once they are 2 days old.", ""]
    lines += ["## Platforms", "", "| Platform | Posts with stats | Counted | Median views | Total views | Total likes |",
              "|---|---|---|---|---|---|"]
    for platform in ("youtube", "instagram", "tiktok"):
        rows = [r for r in store.values() if r["platform"] == platform and _value(r) is not None]
        if not rows:
            continue
        counted = sum(1 for r in post_scores.values() if r["platform"] == platform)
        vs = [_views(r["m"]) for r in rows if _views(r["m"]) is not None]
        views = f"{median(vs):.0f} | {sum(vs):.0f}" if vs else "(likes only) | -"
        lines.append(f"| {PLATFORM_NAMES[platform]} | {len(rows)} | {counted} | {views} | "
                     f"{sum(_likes(r['m']) for r in rows):.0f} |")
    lines += youtube_checks(store, now)
    names = {"theme": "Passage themes", "reciter": "Reciters", "mood": "Footage moods",
             "format": "Kinds of video (formats)", "visual": "Background sources",
             "hook": "Opening line test (since it started)", "kind": "Live and Arabic-only tests (since they started)"}
    labels = {"hook": {"verse": "the verse's own words", "you": "a line that speaks to the viewer",
                       "arabic": "Arabic line (Arabic-only videos)"},
              "kind": {"standard": "standard video", "live": "recorded live in the mosque",
                       "arabic": "Arabic only (no English)"}}
    for factor in ("format", "visual", "kind", "hook", "theme", "reciter", "mood"):
        vals = table.get(factor) or {}
        if not vals:
            continue
        ranked = sorted(vals.items(), key=lambda kv: -kv[1]["shrunk"])
        lines += ["", f"## {names[factor]}", "", "| | Videos | Score | Weight now |", "|---|---|---|---|"]
        for v, d in ranked:
            lines.append(f"| {labels.get(factor, {}).get(v, v)} | {d['n']} | {_fmt(d['mean'])} | {d['weight']:.2f} |")
    # does Gemini's "would this stop a scroll" score predict anything? (report only, never used for picks)
    by_score: dict[str, list[float]] = defaultdict(list)
    for r in post_scores.values():
        g = r.get("review_score")
        if g:
            by_score["1-5" if g <= 5 else "6-7" if g <= 7 else "8-10"].append(r["score"])
    if by_score:
        lines += ["", "## Gemini review score against real results", "", "| Gemini score | Posts | Score |",
                  "|---|---|---|"]
        for b in ("1-5", "6-7", "8-10"):
            if by_score.get(b):
                lines.append(f"| {b} | {len(by_score[b])} | {_fmt(sum(by_score[b]) / len(by_score[b]))} |")
    # posting times, per platform (report only)
    times: dict[tuple[str, str], list[float]] = defaultdict(list)
    for r in post_scores.values():
        due = _when(r["due"])
        times[(r["platform"], f"{due.astimezone(sa):%H:%M}")].append(r["score"])
    if times:
        lines += ["", "## Posting times (SA time)", "", "| Platform | Time | Posts | Score |", "|---|---|---|---|"]
        for (platform, t), ss in sorted(times.items()):
            lines.append(f"| {PLATFORM_NAMES[platform]} | {t} | {len(ss)} | {_fmt(sum(ss) / len(ss))} |")
    top = sorted(post_scores.values(), key=lambda r: -r["score"])
    if top:
        lines += ["", "## Best and weakest posts", "", "| Platform | Date | Passage | Reciter | Mood | Views | Score |",
                  "|---|---|---|---|---|---|---|"]
        pick = top[:5] + ([r for r in top[-3:] if r not in top[:5]] if len(top) > 5 else [])
        for r in pick:
            lines.append(f"| {PLATFORM_NAMES[r['platform']]} | {r.get('date')} | {r.get('passage')} | {r.get('reciter')} | "
                         f"{r.get('mood')} | {r['views']:.0f} | {_fmt(r['score'])} |")
    return "\n".join(lines) + "\n"


def youtube_checks(store: dict, now: dt.datetime | None = None) -> list[str]:
    """Report lines: the channel's growth, how many Shorts got past YouTube's first test each week, and
    every post that YouTube limits or that Buffer did not send. These are the first things to look at
    when the views drop: a blocked, private or "made for kids" Short gets few or no views whatever
    its content, and a post Buffer did not send gets none."""
    now = now or _now()
    from zoneinfo import ZoneInfo
    sa = ZoneInfo("Africa/Johannesburg")
    out = ["", "## YouTube checks", ""]
    chan = load_json(CHANNEL, []) or []
    if chan:
        last = chan[-1]
        week = next((r for r in reversed(chan) if r["date"] <= f"{now - dt.timedelta(days=7):%Y-%m-%d}"), None)
        subs = last.get("subscribers")
        grow = ""
        if week and subs is not None and week.get("subscribers") is not None:
            grow = f" ({subs - week['subscribers']:+d} in 7 days)"
        out.append(f"Channel on {last['date']}: {subs if subs is not None else 'hidden'} subscribers{grow}, "
                   f"{last.get('views', 0)} views in all, {last.get('videos', 0)} videos."
                   + (" **The channel is set as made for kids: Shorts get no comments and no notifications.**"
                      if last.get("kids") else ""))
        out.append("")
    # Shorts past the first test, by the week they were posted (only Shorts 2 days old or more)
    weeks: dict[str, list[float]] = defaultdict(list)
    for r in store.values():
        due = _when(r.get("due"))
        if r.get("platform") != "youtube" or r.get("source") != "youtube" or not due:
            continue
        if str(r.get("passage", "")).startswith("long:") or due > now - dt.timedelta(hours=MIN_AGE_H):
            continue
        v = _views(r.get("m") or {})
        if v is not None:
            d = due.astimezone(sa).date()
            weeks[f"{d - dt.timedelta(days=d.weekday())}"].append(v)
    if weeks:
        out += [f"Shorts that got past YouTube's first test (more than {BREAKOUT_VIEWS} views), by the week they "
                "were posted:", "", "| Week from | Shorts | Median views | Best | Past the first test |",
                "|---|---|---|---|---|"]
        for w in sorted(weeks)[-8:]:
            vs = weeks[w]
            past = sum(1 for v in vs if v > BREAKOUT_VIEWS)
            out.append(f"| {w} | {len(vs)} | {median(vs):.0f} | {max(vs):.0f} | {past} ({100 * past / len(vs):.0f}%) |")
        out.append("")
    # every post that YouTube limits, or that Buffer did not send
    problems = []
    for r in sorted(store.values(), key=lambda r: r.get("due") or ""):
        due = _when(r.get("due"))
        if not due or due > now - dt.timedelta(hours=CHECK_HOURS) or due < now - dt.timedelta(days=WINDOW_DAYS):
            continue
        yt, why = r.get("yt") or {}, []
        if r.get("missing"):
            why.append("Buffer did not post it (it failed, or it was deleted in Buffer)")
        if yt and not yt.get("public", True):
            why.append(f"not public on YouTube ({yt.get('privacy') or 'private, removed or deleted'})")
        if yt.get("upload") in ("rejected", "failed", "deleted"):
            why.append(f"upload {yt['upload']}")
        if yt.get("blocked"):
            why.append(f"blocked in {yt['blocked']} countries (look for a copyright claim in YouTube Studio)")
        if yt.get("allowed_only") is not None:
            why.append(f"plays in only {yt['allowed_only']} countries")
        if yt.get("kids"):
            why.append("set as made for kids")
        if yt.get("age_limit"):
            why.append("age-restricted")
        if why:
            problems.append(f"| {PLATFORM_NAMES.get(r.get('platform'), r.get('platform'))} | {r.get('date')} | "
                            f"{r.get('passage') or '-'} | {r.get('reciter') or '-'} | {'; '.join(why)} | "
                            f"{r.get('link') or ''} |")
    if problems:
        out += [f"Posts of the last {WINDOW_DAYS} days that did not go out, or that YouTube limits:", "",
                "| Platform | Date | Passage | Reciter | Problem | Link |", "|---|---|---|---|---|---|"] + problems
    else:
        out.append(f"No post of the last {WINDOW_DAYS} days is missing, blocked, private or set as made for kids.")
    return out


# ------------------------------------------------------------------- main --
def update(history: list[dict], chans: dict, gql=None) -> str:
    """Fetch, score, save weights and report. Returns a one-line summary for the log."""
    store = collect(history, chans, gql=gql)
    post_scores = scores(store)
    table = factor_table(post_scores)
    save_json(WEIGHTS, {f: {v: d["weight"] for v, d in vals.items()} for f, vals in table.items()})
    REPORT.write_text(report(post_scores, table, store), encoding="utf-8")
    n_stats = sum(1 for r in store.values() if _value(r) is not None)
    return f"stats: {n_stats} posts with numbers, {len(post_scores)} old enough to count"
