"""Build one finished short: pick span, cut audio, time the text, add footage, render."""
from __future__ import annotations

import re
import shutil
from pathlib import Path

import audio
import captions
import compose
import english as english_text
import footage
import overlay
import quran
import recitation
import segments
from common import config, ffprobe_duration

MAX_SEC = 44.6   # hard ceiling is 45 s
MIN_SEC = 9.0
LONG_MAX_SEC = 175.0  # weekly long video (catalog/long_passages.json): still a Short everywhere (3 min)
LONG_MIN_SEC = 60.0
TAIL = 0.4      # calm silence after the last ayah


KEEP_CAPS = {"He", "Him", "His", "Allah", "Allāh", "I", "We", "Our", "Us", "You", "Your", "Lord", "Moses", "Jesus",
             "Mary", "Abraham", "Joseph", "Noah", "Jacob", "John", "Zechariah", "Muhammad", "Muḥammad", "Paradise",
             "Hell", "Qur'an", "Qur'ān", "Gabriel", "The"}


def join_translation(parts: list[str]) -> str:
    """Join verse translations so a sentence running across verses reads naturally."""
    out = ""
    for t in parts:
        t = t.strip()
        if out and out[-1] not in '.!?"' and t[:1].isupper():
            first = t.split(" ", 1)[0].strip(",;:")
            if first not in KEEP_CAPS:
                t = t[0].lower() + t[1:]
        out = f"{out} {t}".strip()
    return out


def limits(passage: dict) -> tuple[float, float]:
    """(longest, shortest) video length in seconds for this passage."""
    if passage.get("long"):
        return LONG_MAX_SEC, LONG_MIN_SEC
    # config "min_seconds": very short videos did worst (under 20 s: 706 views against 1,053 for 32 s and over).
    # A passage's own "min_sec" can ask for more (a hadith video needs time for the hadith's lines).
    floor = max(MIN_SEC, float(config().get("min_seconds", MIN_SEC)))
    return MAX_SEC, max(floor, float(passage.get("min_sec") or 0))


def plan_span(passage: dict, reciter_key: str):
    t = recitation.timing(reciter_key, passage["surah"])
    max_sec, min_sec = limits(passage)
    return t, recitation.fit_span(t, passage["start"], passage["end"], max_sec - 0.9, min_sec,
                                  passage.get("need", 0))


def hook_text(passage: dict, style: str = "verse") -> str:
    """The opening line: the verse's own words ("verse") or a line that speaks to the viewer ("you")."""
    if style == "you" and passage.get("hook_you"):
        return passage["hook_you"]
    return passage.get("hook", "")


FORMATS = ("standard", "parable", "reciters", "story", "quiz", "kahf", "ramadan", "hadith")
QUIZ_HOOK = "Can you name this surah?"
QUIZ_QUESTION = "Which surah is this? Answer before the end"
QUIZ_QUESTION_AR = "ما اسم هذه السورة؟"
QUIZ_REVEAL = 4.5    # the answer is on screen for the last seconds
HOOK_END_S = 3.2     # compose.HOOK_END
STORY_STEP = 2.6     # a new story line every this many seconds
STORY_HOLD = 1.8     # the full story stays this long before the surah header takes over


def story_timing(states: list[dict], dur: float) -> tuple[list[dict], float]:
    """Timed overlays for the story lines (each state shows one more line) and when the header comes."""
    end = min(dur - 2.0, STORY_STEP * len(states) + STORY_HOLD)
    timed = []
    for k, st in enumerate(states):
        s0 = k * STORY_STEP
        last = k == len(states) - 1
        e0 = end if last else min(end, (k + 1) * STORY_STEP + 0.3)  # overlap so the old lines never dip
        timed.append({**st, "start": s0, "end": e0, "fade_in": 0.35 if k == 0 else 0.3,
                      "fade_out": 0.45 if last else 0})
    return timed, end


# The hadith format: the opening line, then the hadith told in short lines at the top, one at a time,
# while the recitation plays; the surah header comes in after the last line.
HADITH_HOLD = 1.0    # the last line stays this much longer before the header comes in
HADITH_FADE = 0.25   # one line fades out, then the next fades in


def beat_seconds(text: str) -> float:
    """How long one line of a hadith stays on screen: time to read about 16 characters a second while
    the recitation plays, 2.8 s at least and 6.2 s at most."""
    return max(2.8, min(6.2, 1.2 + len(text) / 16))


def hadith_seconds(h: dict, hook: bool = True) -> float:
    """When the last line of a hadith goes (the opening line first when hook is on)."""
    return (HOOK_END_S if hook else 0.0) + sum(beat_seconds(t) for t in h["lines"]) + HADITH_HOLD


def hadith_min_seconds(h: dict) -> float:
    """The shortest recitation for a hadith video: every line, then 2.5 s of the surah header."""
    return min(MAX_SEC - 1.5, hadith_seconds(h) + 2.5)


def hadith_timing(beats: list[dict], lines: list[str], dur: float, start: float) -> tuple[list[dict], float]:
    """Timed overlays for the hadith's lines (one PNG each, one at a time) from `start`, and when the
    header comes. A short recitation makes every line a little shorter (2.2 s at least)."""
    want = [beat_seconds(t) for t in lines]
    room = dur - 2.0 - start - HADITH_HOLD
    k = min(1.0, room / sum(want)) if want and room > 0 else 1.0
    t, timed = start, []
    for i, (b, d) in enumerate(zip(beats, want)):
        last = i == len(beats) - 1
        end = t + max(2.2, d * k) + (HADITH_HOLD if last else 0.0)
        timed.append({**b, "start": t, "end": end, "fade_in": HADITH_FADE, "fade_out": 0.45 if last else HADITH_FADE})
        t = end
    header_from = min(dur - 2.0, t)
    if timed and timed[-1]["end"] > header_from:  # never under the header: the planner gives enough time
        timed = [x for x in timed if x["start"] < header_from - 1.0]
        if timed:
            timed[-1] = {**timed[-1], "end": header_from, "fade_out": 0.45}
    return timed, header_from


def visual_of(clip_ids: list[str]) -> str:
    """The background source of a video, from its clip ids."""
    first = (clip_ids or [""])[0].split(":")[0]
    return {"pattern": "pattern", "ai": "ai", "nasa": "nasa"}.get(first, "stock")


def clip_count(dur: float, visual: str, long: bool = False) -> int:
    """How many background shots a video gets. December 2026: a new shot about every 5 seconds, on the
    reciter's phrase changes (compose.plan_cuts). It was one shot per 12.5 s, so a viewer saw the same
    calm picture for up to 15 s, while the Quran Shorts that break out change picture every few seconds
    (state/playbook.md: something happens on screen in all of them). NASA clips are cut from NASA's
    server at render time, so they change a little less often; the pattern is one moving design."""
    if long:
        return max(2, min(14, round(dur / 12)))
    if visual == "pattern":
        return max(1, min(4, round(dur / 12.5)))
    if visual == "nasa":
        return max(2, min(6, round(dur / 7)))
    if visual == "ai":
        return max(2, min(7, round(dur / 6)))
    return max(2, min(9, round(dur / 5)))


def pick_background(n, min_len, history, seed, local_footage, visual, theme, scenes):
    """Clips from the chosen source; if that source fails (no Cloudflare key, NASA's server slow),
    fall back to the stock library so the video is still made. Returns (clips, source used)."""
    try:
        return footage.pick_clips(n, min_len, history, seed=seed, local_dir=local_footage, visual=visual,
                                  theme=theme, prompts=scenes), visual
    except Exception as e:
        if visual == "stock":
            raise
        print(f"   background: {visual} failed ({str(e)[:200]}), using stock footage", flush=True)
        return footage.pick_clips(n, min_len, history, seed=seed, local_dir=local_footage), "stock"


def cut_audio(passage: dict, reciter_key: str, work: Path, span=None, english: bool = True):
    """Steps 1 and 2 of a video: the recitation cut on silence, and the on-screen phrases timed to it.
    Returns (wav, duration, units, (a, b))."""
    ch = passage["surah"]
    t = recitation.timing(reciter_key, ch)
    if span is None:
        _, span = plan_span(passage, reciter_key)
    if not span:
        raise ValueError(f"{passage['id']} does not fit {limits(passage)[0]}s for {reciter_key}")
    a, b, t0, t1 = span
    vs = t["verses"]
    work.mkdir(parents=True, exist_ok=True)
    # 1) audio: decode a little extra around the span, then cut on silence
    r0 = max(0.0, t0 - 0.9)
    nxt = vs.get(b + 1)
    r1 = t1 + 1.0
    raw = audio.extract(t["audio_url"], r0, r1, work / "raw.wav")
    env = audio.envelope(audio.read_mono(raw))
    if t["kind"] == "word":
        # quran.com chapter files are spliced per ayah: cut on the quietest point near the edges
        cut0 = r0 + audio.quietest(env, max(0.0, t0 - r0 - 0.15), 0.15)
        hi = (recitation._first_sound(nxt) + 0.05) if nxt else t1 + 0.6
        mid = min(t1 + 0.1, hi - 0.05)
        cut1 = r0 + audio.quietest(env, mid - r0, min(0.3, max(0.05, hi - mid)))
        cut1 = max(cut1, t1 - 0.05)
    else:
        cut0 = r0 + audio.quietest(env, t0 - r0, 0.35)
        cut1 = r0 + audio.quietest(env, t1 - r0, 0.35)
    cut1 = min(cut1, cut0 + limits(passage)[0] - TAIL)
    final_wav = work / "audio.wav"
    dur = audio.finalize(raw, cut0 - r0, cut1 - r0, final_wav, tail=TAIL)

    # 2) on-screen phrases synced to the reciter
    units = segments.build_units(ch, a, b, t, env, r0, cut0, cut1, total=dur)
    if english:
        english_text.attach(units, ch)

    return final_wav, dur, units, (a, b)


def make_video(passage: dict, reciter_key: str, out_mp4: Path, *, history: list | None = None,
               handle: str = "", seed: int = 0, work: Path | None = None, preset: str = "medium",
               local_footage: str | None = None, english: bool = True, clip_ids: list[str] | None = None,
               hook_title: bool = True, hook_style: str = "verse", comment_prompt: bool = False,
               follow_along: bool = False, lang: str = "", fmt: str = "standard", visual: str = "stock",
               story: list[str] | None = None, hook_override: str = "", prompts: list[str] | None = None,
               hadith: dict | None = None) -> dict:
    """fmt: the kind of video (see FORMATS); visual: the background source (footage.VISUALS).
    story: lines shown one by one at the top first (fmt "story"); hook_override: a fixed opening line
    (Friday Al-Kahf, Ramadan); prompts: AI scenes in order (fmt "parable"); hadith: a record of
    catalog/hadiths.json (fmt "hadith"): its opening line, then its lines one at a time under its source.
    hook_style: which opening line to show ("verse" or "you", see hook_text).
    comment_prompt: ask for a short comment at the start (captions.prompt, by theme).
    follow_along: each Arabic word turns gold while it is recited (reciters with word timings).
    lang: "ar" makes the Arabic-only version: no English line, Arabic opening line and names."""
    history = history or []
    hadith = hadith if fmt == "hadith" else None
    if fmt == "hadith" and not hadith:
        raise ValueError("a hadith video needs its hadith")
    hook_style = hook_style if hook_style == "you" and passage.get("hook_you") else "verse"
    arabic = lang == "ar" and not hadith  # the hadith's lines are in English
    english = english and not arabic
    rec = recitation.reciters()[reciter_key]
    ch = passage["surah"]
    t, span = plan_span(passage, reciter_key)
    if not span:
        raise ValueError(f"{passage['id']} does not fit {limits(passage)[0]}s for {reciter_key}")
    out_mp4 = Path(out_mp4).resolve()
    work = Path(work or out_mp4.with_suffix("")).resolve()
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    final_wav, dur, units, (a, b) = cut_audio(passage, reciter_key, work, span, english)

    # 3) background: stock footage, NASA, a generated pattern or AI pictures (never people or animals)
    n = clip_count(dur, visual, long=bool(passage.get("long")))
    if clip_ids:  # re-render with the same footage as before
        clips = footage.clips_by_ids(clip_ids)
        visual = visual_of(clip_ids)
    else:
        scenes = None
        if visual == "ai" and prompts:  # a parable told scene by scene, always ending on its last scene
            k = max(2, min(len(prompts), round(dur / 9)))
            scenes = [prompts[round(i * (len(prompts) - 1) / max(1, k - 1))] for i in range(k)]
            n = len(scenes)
        clips, visual = pick_background(n, dur / n + 1.2, history, seed, local_footage, visual,
                                        passage.get("theme", ""), scenes)

    # 4) text overlays + final render
    chap = quran.chapter(ch)
    backdrop = compose.text_shade([c["path"] for c in clips])
    ask = (captions.PROMPT_SALAWAT if hadith else captions.prompt(passage.get("theme", "")))[:2] if comment_prompt else None
    if fmt == "quiz":
        hook = QUIZ_HOOK
    elif hadith:
        hook = hadith["hook"]
    elif hook_override:
        hook = hook_override
    elif arabic:
        hook = captions.arabic_hook(passage.get("theme", ""))
    else:
        hook = hook_text(passage, hook_style)
    titles = {}
    reveal = max(HOOK_END_S + 3.0, dur - QUIZ_REVEAL)
    if fmt == "quiz":
        titles = {"q": (QUIZ_QUESTION, QUIZ_QUESTION_AR, 60, 280),
                  "a": (f"Surah {chap['name_en']}", "سورة " + chap["name_ar"], 72, 270)}
    ov = overlay.render(units, "سورة " + chap["name_ar"], rec["name_ar"], work / "ov", handle=handle,
                        english=english, backdrop=backdrop,
                        hook=("" if fmt == "story" and story else hook) if hook_title else "",
                        reciter_en=re.sub(r"\s*\(.*?\)", "", rec["name_en"]) if english else "",
                        prompt=ask, follow_along=follow_along, story=story if fmt == "story" else None,
                        titles=titles, beats=hadith["lines"] if hadith else None,
                        source=hadith.get("source_line", "") if hadith else "")
    if fmt == "story" and ov["story"]:
        ov["timed"], ov["header_from"] = story_timing(ov["story"], dur)
    elif hadith and ov["beats"]:
        start = HOOK_END_S if ov["hook"] and dur > HOOK_END_S + 2 else 0.0
        ov["timed"], ov["header_from"] = hadith_timing(ov["beats"], hadith["lines"], dur, start)
        if ov["source"]:  # the source stays from the first frame (the cover) until the header comes in
            ov["timed"].insert(0, {**ov["source"], "start": 0.0, "end": ov["header_from"], "fade_in": 0,
                                   "fade_out": 0.45})
    elif fmt == "quiz":
        ov["timed"] = [{**ov["titles"]["q"], "start": HOOK_END_S, "end": reveal},
                       {**ov["titles"]["a"], "start": reveal, "end": dur + 0.5}]
        ov["header"] = None  # the surah's name only comes at the end
    compose.build(clips, final_wav, ov, out_mp4, dur, seed=seed, preset=preset, small=bool(passage.get("long")))
    shutil.rmtree(work, ignore_errors=True)

    ref = f"{ch}:{a}" if a == b else f"{ch}:{a}-{b}"
    return {
        "file": str(out_mp4),
        "passage": ("long:" if passage.get("long") else "") + passage["id"],
        "ref": ref,
        "surah": ch,
        "ayah_from": a,
        "ayah_to": b,
        "surah_en": chap["name_en"],
        "surah_ar": chap["name_ar"],
        "surah_meaning": chap["meaning"],
        "reciter": reciter_key,
        "reciter_en": rec["name_en"],
        "reciter_ar": rec["name_ar"],
        "duration": round(ffprobe_duration(out_mp4), 2),
        "clips": [c["id"] for c in clips],
        "footage_theme": clips[0].get("theme", "") if clips else "",
        "credits": sorted({c["credit"] for c in clips if c.get("credit")}),
        "sources": sorted({c["source"] for c in clips if c.get("source") in ("pexels", "mixkit")}),
        "hook": hook,
        "hook_style": "arabic" if arabic else hook_style,
        "format": fmt,
        "visual": visual,
        "ai_visuals": visual == "ai",
        "lang": "ar" if arabic else "",
        "arabic": " ".join(quran.verse(f"{ch}:{k}")["text"] for k in range(a, b + 1)),
        "follow_along": bool(follow_along and any(u.get("words") for u in ov["units"])),
        "theme": passage.get("theme", ""),
        "translation": join_translation([quran.verse(f"{ch}:{k}")["translation"] for k in range(a, b + 1)]),
        **({"hadith": hadith} if hadith else {}),
    }


# ------------------------------------------------------------ same ayah, several voices --
RECITERS_MAX_EACH = 13.0   # one voice may take at most this long
RECITERS_HOOK = "Same ayah. {n} voices. Which one is yours?"
RECITERS_ASK = ("Which voice is yours? Comment its number", "أي صوت أقرب إلى قلبك؟")


def reciters_fit(passage: dict, keys: list[str], total_max: float = MAX_SEC - 0.6, want: int = 4) -> list[tuple]:
    """(reciter, span) for up to `want` voices that each recite the whole passage within
    RECITERS_MAX_EACH seconds and together fit total_max. At least 3, or an empty list."""
    out, total = [], 0.0
    tags = set()
    for k in keys:
        rec = recitation.reciters().get(k)
        if not rec or rec.get("tag") in tags:
            continue
        try:
            t = recitation.timing(k, passage["surah"])
            span = recitation.fit_span(t, passage["start"], passage["end"], RECITERS_MAX_EACH, 3.0)
        except Exception:
            continue
        if not span or span[0] != passage["start"] or span[1] != passage["end"]:
            continue  # every voice must recite exactly the same words
        d = span[3] - span[2] + 0.9
        if total + d > total_max:
            continue
        out.append((k, span))
        tags.add(rec.get("tag"))
        total += d
        if len(out) == want:
            break
    return out if len(out) >= 3 else []


def make_reciters_video(passage: dict, voices: list[tuple], out_mp4: Path, *, history: list | None = None,
                        handle: str = "", seed: int = 0, preset: str = "medium", english: bool = True,
                        clip_ids: list[str] | None = None, visual: str = "stock", follow_along: bool = False,
                        local_footage: str | None = None) -> dict:
    """One short ayah recited by 3 to 5 reciters in a row, each labelled with a number and name, ending
    with a request to comment the number of the favourite voice. voices: reciters_fit()."""
    history = history or []
    out_mp4 = Path(out_mp4).resolve()
    work = out_mp4.with_suffix("")
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    ch = passage["surah"]
    chap = quran.chapter(ch)
    n = len(voices)
    parts, offset = [], 0.0
    for i, (k, span) in enumerate(voices):
        wav, d, units, _ = cut_audio(passage, k, work / f"v{i}", span, english)
        parts.append((k, wav, d, units, offset))
        offset += d
    dur = offset
    wav_all = work / "audio.wav"
    args = ["ffmpeg", "-v", "error", "-y"]
    for _, wav, _, _, _ in parts:
        args += ["-i", str(wav)]
    args += ["-filter_complex", "".join(f"[{i}:a]" for i in range(n)) + f"concat=n={n}:v=0:a=1[a]",
             "-map", "[a]", "-c:a", "pcm_s16le", str(wav_all)]
    from common import run
    run(args)

    nclips = clip_count(dur, visual)
    if clip_ids:
        clips, visual = footage.clips_by_ids(clip_ids), visual_of(clip_ids)
    else:
        clips, visual = pick_background(nclips, dur / nclips + 1.2, history, seed, local_footage, visual,
                                        passage.get("theme", ""), None)
    backdrop = compose.text_shade([c["path"] for c in clips])
    merged = {"units": [], "header": None, "handle": None, "hook": None, "prompt": None, "timed": []}
    names = []
    for i, (k, wav, d, units, off) in enumerate(parts):
        rec = recitation.reciters()[k]
        name_en = re.sub(r"\s*\(.*?\)", "", rec["name_en"])
        names.append(name_en)
        ov = overlay.render(units, "سورة " + chap["name_ar"], rec["name_ar"], work / f"ov{i}",
                            handle=handle if i == 0 else "", english=english, backdrop=backdrop,
                            hook=RECITERS_HOOK.format(n=n) if i == 0 else "",
                            reciter_en=f"{i + 1} / {n}  {name_en}", follow_along=follow_along,
                            titles={"ask": (RECITERS_ASK[0], RECITERS_ASK[1], 46, overlay.PROMPT_TOP)} if i == n - 1 else None)
        for u in ov["units"]:
            u["start"] += off
            u["end"] += off
            for w in u.get("words", []):
                w["start"] += off
                w["end"] += off
        merged["units"] += ov["units"]
        if i == 0:
            merged["hook"], merged["handle"] = ov["hook"], ov["handle"]
        start = HOOK_END_S if i == 0 else off
        merged["timed"].append({**ov["header"], "start": start, "end": off + d, "fade_in": 0.35, "fade_out": 0.3})
        if i == n - 1:
            merged["timed"].append({**ov["titles"]["ask"], "start": max(off, dur - 4.0), "end": dur + 0.5})
    compose.build(clips, wav_all, merged, out_mp4, dur, seed=seed, preset=preset)
    shutil.rmtree(work, ignore_errors=True)
    a, b = passage["start"], passage["end"]
    ref = f"{ch}:{a}" if a == b else f"{ch}:{a}-{b}"
    first = recitation.reciters()[voices[0][0]]
    return {
        "file": str(out_mp4), "passage": passage["id"], "ref": ref, "surah": ch, "ayah_from": a, "ayah_to": b,
        "surah_en": chap["name_en"], "surah_ar": chap["name_ar"], "surah_meaning": chap["meaning"],
        "reciter": voices[0][0], "reciter_en": first["name_en"], "reciter_ar": first["name_ar"],
        "voices": [k for k, _ in voices], "voice_names": names,
        "duration": round(ffprobe_duration(out_mp4), 2), "clips": [c["id"] for c in clips],
        "footage_theme": clips[0].get("theme", "") if clips else "",
        "credits": sorted({c["credit"] for c in clips if c.get("credit")}),
        "sources": sorted({c["source"] for c in clips if c.get("source") in ("pexels", "mixkit")}),
        "hook": RECITERS_HOOK.format(n=n), "hook_style": "verse", "lang": "", "format": "reciters",
        "visual": visual, "ai_visuals": visual == "ai",
        "arabic": " ".join(quran.verse(f"{ch}:{k}")["text"] for k in range(a, b + 1)),
        "follow_along": bool(follow_along), "theme": passage.get("theme", ""),
        "translation": join_translation([quran.verse(f"{ch}:{k}")["translation"] for k in range(a, b + 1)]),
    }
