"""Learn from the Quran Shorts that are winning right now, and check our own videos before they go out.

1. update(), once a week: the trends step (src/trends.py) already finds the most viewed Quran Shorts
   of the last 30 days on YouTube. Gemini watches the ones it has not seen yet (a dozen a run) and
   fills in a fixed checklist: the kind of video, the visuals, the hook in the first second, whether
   something happens on screen, cuts, text, loop, and why it works. Results: state/research.json and
   a readable summary, state/playbook.md.
   From the views behind each kind of video, priors() gives gentle weights (0.8 to 1.3) for our own
   formats and background sources. They only nudge: our own post stats count more (src/stats.py).
2. review(), before each video is published: Gemini watches the finished file. A video that clearly
   shows a person or an animal, or has music, is rejected and made again. It also gives a 1 to 10
   "would this stop someone scrolling" score; that score is only recorded, so the stats can show
   later whether it predicts views, before anyone trusts it.

Gemini cannot scroll Instagram or TikTok (they need a login and do not allow scraping), so the
research is done on YouTube, where the same niche and many of the same creators post.
Needs GEMINI_API_KEY. Everything here is best effort and never stops the posting.
"""
from __future__ import annotations

import datetime as dt
from collections import defaultdict
from pathlib import Path

import gemini
from common import STATE, config, load_json, save_json

DATA = STATE / "research.json"
REPORT = STATE / "playbook.md"
REFRESH_DAYS = 6.5
PER_RUN = 12          # videos watched per weekly run (the free tier allows far more; this keeps runs short)

KINDS = ["recitation_over_scenery", "recitation_over_visual_story", "recitation_pov", "emotional_text_story",
         "several_reciters", "quiz", "mosque_or_haram_footage", "reciter_on_camera", "lecture_or_talk",
         "animation", "text_only", "other"]
VISUALS = ["stock_nature", "space_or_sky", "ai_imagery", "geometric_pattern", "real_pov_footage",
           "mosque_or_kaaba", "people", "plain_text_background", "cartoon_animation", "other"]
# how their kinds and visuals map onto our formats and background sources
KIND_TO_FORMAT = {"recitation_over_scenery": "standard", "recitation_pov": "standard",
                  "recitation_over_visual_story": "parable", "emotional_text_story": "story",
                  "several_reciters": "reciters", "quiz": "quiz"}
VISUAL_TO_SOURCE = {"stock_nature": "stock", "real_pov_footage": "stock", "space_or_sky": "nasa",
                    "ai_imagery": "ai", "geometric_pattern": "pattern"}

CHECKLIST = {
    "type": "object",
    "properties": {
        "is_quran_content": {"type": "boolean", "description": "Is the main audio a Quran recitation?"},
        "kind": {"type": "string", "enum": KINDS},
        "visual": {"type": "string", "enum": VISUALS},
        "shows_people_or_animals": {"type": "boolean"},
        "has_music": {"type": "boolean", "description": "Musical instruments or a beat, not just voice"},
        "hook_first_second": {"type": "string", "description": "What is seen and read in the first second"},
        "hook_type": {"type": "string", "enum": ["verse_text", "question", "emotional_statement",
                                                 "curiosity_visual", "reciter_name", "none"]},
        "something_happens": {"type": "boolean", "description": "Does the picture change in a way that makes "
                                                                "you want to see what comes next?"},
        "cuts_per_10s": {"type": "number"},
        "text_language": {"type": "string", "enum": ["arabic", "english", "both", "other", "none"]},
        "text_size": {"type": "string", "enum": ["none", "small", "medium", "large"]},
        "loops": {"type": "boolean", "description": "Does the end flow back into the start?"},
        "length_seconds": {"type": "number"},
        "why_it_works": {"type": "string", "description": "At most 40 words"},
        "lesson_for_a_quran_channel": {"type": "string", "description": "At most 30 words, concrete"},
    },
    "required": ["is_quran_content", "kind", "visual", "shows_people_or_animals", "has_music",
                 "hook_first_second", "hook_type", "something_happens", "cuts_per_10s", "text_language",
                 "text_size", "loops", "length_seconds", "why_it_works", "lesson_for_a_quran_channel"],
}
ANALYSE = ("You are studying short vertical Quran videos to learn why some reach millions of people. "
           "Watch the whole video and fill in the checklist honestly and briefly. Describe only what is "
           "actually in the video.")

REVIEW = {
    "type": "object",
    "properties": {
        "clearly_shows_person_or_animal": {"type": "boolean",
                                           "description": "A human face, body or hands, or an animal, bird or "
                                                          "insect, clearly visible. Not rock or cloud shapes."},
        "has_music": {"type": "boolean", "description": "Musical instruments or a beat. Quran recitation alone "
                                                        "is not music."},
        "visual_problem": {"type": "string", "description": "A glitch, unreadable text, writing or a symbol "
                                                            "in the background; empty if none"},
        "scroll_stop_score": {"type": "integer", "description": "1 to 10: how likely a viewer is to stop "
                                                                "scrolling and watch to the end"},
        "why": {"type": "string", "description": "At most 25 words"},
    },
    "required": ["clearly_shows_person_or_animal", "has_music", "visual_problem", "scroll_stop_score", "why"],
}
REVIEW_ASK = ("This is a short Quran recitation video for YouTube Shorts, TikTok and Instagram Reels. "
              "The channel never shows people or animals and never uses music. Check it.")


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def priors() -> dict[str, dict[str, float]]:
    """{'format': {...}, 'visual': {...}} -> weight (missing = 1.0). Never raises."""
    try:
        return (load_json(DATA, {}) or {}).get("priors") or {}
    except Exception:
        return {}


def _share_priors(videos: dict, field: str, mapping: dict) -> dict[str, float]:
    """Views behind each of our formats (or sources) among the top Quran videos, turned into gentle
    weights: a share above the average of what we can make pushes toward 1.3, below toward 0.8."""
    views = defaultdict(float)
    for v in videos.values():
        a = v.get("analysis") or {}
        if not a.get("is_quran_content") or a.get("shows_people_or_animals") or a.get("has_music"):
            continue  # we would not make those, so they say nothing about our choices
        ours = mapping.get(a.get(field, ""))
        if ours:
            views[ours] += float(v.get("views") or 0) ** 0.5  # square root: one giant hit does not decide
    if len(views) < 2:
        return {}
    mean = sum(views.values()) / len(set(mapping.values()))
    return {k: round(min(1.3, max(0.8, 1 + 0.3 * (views.get(k, 0) - mean) / max(mean, 1e-9))), 2)
            for k in set(mapping.values())}


def update(force: bool = False) -> str:
    if not gemini.key():
        return "research: skipped (no GEMINI_API_KEY)"
    data = load_json(DATA, {}) or {}
    last = data.get("updated")
    if last and not force:
        age = _now() - dt.datetime.fromisoformat(last)
        if age.total_seconds() < REFRESH_DAYS * 86400:
            return f"research: up to date ({age.days} day(s) old)"
    trends = load_json(STATE / "trends.json", {}) or {}
    top = trends.get("top") or []
    videos = data.get("videos") or {}
    todo = [v for v in top if v.get("id") and v["id"] not in videos][:PER_RUN]
    done = 0
    for v in todo:
        try:
            a = gemini.ask([gemini.youtube_part(v["id"]), {"text": ANALYSE}], CHECKLIST)
        except gemini.GeminiError as e:
            print(f"research: {v['id']} skipped ({str(e)[:160]})", flush=True)
            continue
        videos[v["id"]] = {"title": v.get("title", ""), "channel": v.get("channel", ""), "views": v.get("views", 0),
                           "seen": _now().date().isoformat(), "analysis": a}
        done += 1
    for v in top:  # keep view counts current for videos seen before
        if v.get("id") in videos:
            videos[v["id"]]["views"] = v.get("views", videos[v["id"]].get("views", 0))
    data["videos"] = videos
    data["priors"] = {"format": _share_priors(videos, "kind", KIND_TO_FORMAT),
                      "visual": _share_priors(videos, "visual", VISUAL_TO_SOURCE)}
    data["updated"] = _now().isoformat(timespec="seconds")
    save_json(DATA, data)
    REPORT.write_text(report(data), encoding="utf-8")
    return f"research: Gemini watched {done} new video(s), {len(videos)} in total (see state/playbook.md)"


def report(data: dict) -> str:
    videos = sorted((data.get("videos") or {}).items(), key=lambda kv: -float(kv[1].get("views") or 0))
    quran = [(k, v) for k, v in videos if (v.get("analysis") or {}).get("is_quran_content")]
    lines = [f"# Playbook: what the top Quran Shorts do (updated {data.get('updated', '')[:10]})", "",
             "Gemini watched the most viewed Quran Shorts of the last 30 days (from state/trends.md) and filled "
             "in the same checklist for each. Videos with people, animals or music are listed but not counted "
             "for our weights.", ""]
    def share(field):
        tot = defaultdict(float)
        for _, v in quran:
            tot[v["analysis"].get(field, "other")] += float(v.get("views") or 0)
        s = sum(tot.values()) or 1
        return sorted(((k, x / s) for k, x in tot.items()), key=lambda kv: -kv[1])
    for title, field in (("Kind of video", "kind"), ("Visuals", "visual"), ("Hook", "hook_type"),
                         ("Text", "text_language")):
        lines += [f"## {title} (share of views)", "", "| | Share |", "|---|---|"]
        lines += [f"| {k.replace('_', ' ')} | {x:.0%} |" for k, x in share(field)]
        lines.append("")
    if quran:
        moving = sum(float(v.get("views") or 0) for _, v in quran if v["analysis"].get("something_happens"))
        allv = sum(float(v.get("views") or 0) for _, v in quran) or 1
        lines += [f"Something happens on screen in videos holding {moving / allv:.0%} of the views.", ""]
    pri = data.get("priors") or {}
    lines += ["## Weights this gives our choices (1.0 = no change)", "",
              "| | Weight |", "|---|---|"]
    lines += [f"| format: {k} | {w:.2f} |" for k, w in sorted((pri.get("format") or {}).items())]
    lines += [f"| background: {k} | {w:.2f} |" for k, w in sorted((pri.get("visual") or {}).items())]
    lines += ["", "## The videos", "", "| Views | Video | Kind | Visual | Why it works | Lesson |", "|---|---|---|---|---|---|"]
    for vid, v in videos[:40]:
        a = v.get("analysis") or {}
        flag = "" if a.get("is_quran_content") else " (not Quran)"
        cell = lambda s: str(s or "").replace("|", "/").replace("\n", " ")
        lines.append(f"| {int(v.get('views') or 0):,} | [{cell(v.get('title'))[:50]}](https://youtube.com/shorts/{vid}){flag} "
                     f"| {cell(a.get('kind'))} | {cell(a.get('visual'))} | {cell(a.get('why_it_works'))} "
                     f"| {cell(a.get('lesson_for_a_quran_channel'))} |")
    return "\n".join(lines) + "\n"


def review(path: Path, meta: dict) -> dict | None:
    """Gemini watches a finished video. None when the review is off or Gemini is unreachable (the video
    is then posted as before); otherwise {'reject', 'score', 'why'}."""
    if not gemini.key() or not config().get("gemini_review", True):
        return None
    f = None
    try:
        f = gemini.upload(Path(path))
        r = gemini.ask([gemini.file_part(f), {"text": REVIEW_ASK}], REVIEW)
    except Exception as e:
        print(f"   Gemini review skipped ({type(e).__name__}: {str(e)[:160]})", flush=True)
        return None
    finally:
        if f:
            gemini.delete(f)
    bad = []
    if r.get("clearly_shows_person_or_animal"):
        bad.append("shows a person or animal")
    if r.get("has_music"):
        bad.append("has music")
    out = {"reject": bool(bad), "score": int(r.get("scroll_stop_score") or 0),
           "why": "; ".join(bad) or str(r.get("why", ""))[:200]}
    if r.get("visual_problem"):
        out["problem"] = str(r["visual_problem"])[:200]
    print(f"   Gemini review: {out['score']}/10 - {out['why']}", flush=True)
    return out
