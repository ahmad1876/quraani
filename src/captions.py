"""Post captions and hashtags (plain ASCII punctuation, no hidden characters)."""
from __future__ import annotations

import re
import unicodedata

THEME_TAGS = {
    "dua": "dua", "sabr": "sabr", "jannah": "jannah", "mercy": "mercy", "hope": "hope",
    "akhirah": "akhirah", "tawakkul": "tawakkul", "parents": "parents", "kahf": "surahkahf",
    "yasin": "surahyasin", "mulk": "surahmulk", "rahman": "surahrahman", "protection": "protection",
    "healing": "healing", "shukr": "gratitude", "dhikr": "dhikr", "tawbah": "tawbah",
    "istighfar": "istighfar", "reminder": "islamicreminders", "tawheed": "tawheed",
    "names": "asmaulhusna", "salah": "salah", "qiyam": "tahajjud", "maryam": "surahmaryam",
    "taha": "surahtaha", "fatiha": "surahfatiha", "peace": "peace", "trust": "trustallah",
    "grief": "sabr", "marriage": "marriage", "character": "akhlaq", "guidance": "guidance",
    "purpose": "purpose", "dunya": "dunya", "rizq": "rizq", "ikhlas": "ikhlas", "reflection": "reflection",
    "salawat": "salawat", "qadr": "laylatulqadr", "tasbih": "tasbih", "nasr": "surahnasr",
}

# A short request for a comment, matched to the passage's theme: (on screen, Arabic under it, caption line).
# Comments are the weakest number on every account, and asking for a short dhikr is the norm for Quran Shorts.
PROMPT_AMEEN = ("Write: Ameen", "اكتب: آمين", "Comment Ameen below.")
PROMPT_SUBHAN = ("Write: SubhanAllah", "اكتب: سبحان الله", "Comment SubhanAllah below.")
PROMPT_HAMD = ("Write: Alhamdulillah", "اكتب: الحمد لله", "Comment Alhamdulillah below.")
PROMPT_ISTIGHFAR = ("Write: Astaghfirullah", "اكتب: أستغفر الله", "Comment Astaghfirullah below.")
PROMPT_SALAWAT = ("Send salawat on the Prophet", "اكتب: اللهم صل على محمد", "Comment your salawat on the Prophet below.")
PROMPT_DEFAULT = ("Write something you'll be rewarded for", "اكتب شيئًا تؤجر عليه",
                  "Comment something you'll be rewarded for.")
PROMPTS = {
    **dict.fromkeys(["dua", "parents", "marriage", "qiyam", "fatiha"], PROMPT_AMEEN),  # Ameen after Al-Fatihah
    **dict.fromkeys(["dhikr", "tasbih", "names", "tawheed", "ikhlas", "reflection"], PROMPT_SUBHAN),
    **dict.fromkeys(["shukr", "rahman", "hope", "jannah", "mercy", "peace", "healing", "rizq", "nasr"], PROMPT_HAMD),
    **dict.fromkeys(["tawbah", "istighfar", "akhirah", "reminder", "dunya", "grief"], PROMPT_ISTIGHFAR),
    "salawat": PROMPT_SALAWAT,
}


def prompt(theme: str) -> tuple[str, str, str]:
    """(English on screen, Arabic on screen, caption line) asking for a comment."""
    return PROMPTS.get(theme or "", PROMPT_DEFAULT)


BASE_TIKTOK = ["quran", "quranrecitation", "islam"]
BASE_IG = ["quran", "quranrecitation", "islam", "muslim", "allah", "quranverses", "islamicreminders", "tilawah"]
ARABIC_TAGS = ["قرآن", "تلاوة"]


def plain(text: str) -> str:
    """ASCII-friendly English: straight quotes, no dashes or invisible characters."""
    rep = {"—": " - ", "–": "-", "‘": "'", "’": "'", "“": '"', "”": '"',
           "…": "...", "\u00a0": " "}
    for k, v in rep.items():
        text = text.replace(k, v)
    text = "".join(c for c in text if unicodedata.category(c) not in ("Cf", "Co", "Cs"))
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[ \t]+", " ", text).strip()


def unbracket(text: str) -> str:
    """The translation without the translator's [i.e. ...] notes and brackets, as on screen."""
    text = re.sub(r"\[\s*i\.e\.[^\]]*\]", "", text)
    text = re.sub(r"\(\s*i\.e\.[^)]*\)", "", text).replace("[", "").replace("]", "")
    return re.sub(r"\s+([,.;:!?])", r"\1", re.sub(r"\s+", " ", text)).strip()


def surah_tag(name_en: str) -> str:
    n = re.sub(r"^(Al|Ar|As|At|An|Az|Ad|Ash|Adh|Ath|Ad-Dh)-", "", name_en, flags=re.I)
    n = re.sub(r"[^A-Za-z]", "", n).lower()
    return "surah" + n


def reciter_hashtag(meta: dict, tag: str) -> str:
    return re.sub(r"[^a-z0-9]", "", tag.lower())


def _short(text: str, limit: int) -> str:
    text = plain(text)
    if len(text) <= limit:
        return text
    cut = text[:limit]
    m = max(cut.rfind(". "), cut.rfind("; "), cut.rfind(", "))
    cut = cut[: m + 1] if m > limit * 0.5 else cut.rsplit(" ", 1)[0]
    return cut.rstrip(",;") + " ..."


# Arabic-only videos: a short opening line by theme. General on purpose, and in our own words:
# never a quotation from another verse, which would read as part of the passage
ARABIC_HOOKS = {
    **dict.fromkeys(["dua", "parents", "marriage", "qiyam"], "دعاء من القرآن الكريم"),
    **dict.fromkeys(["sabr", "grief"], "بشرى للصابرين"),
    **dict.fromkeys(["hope", "mercy", "peace", "healing"], "آيات تطمئن القلب"),
    **dict.fromkeys(["jannah"], "وصف الجنة في القرآن"),
    **dict.fromkeys(["akhirah", "reminder", "dunya"], "تذكرة ليوم الحساب"),
    **dict.fromkeys(["tawakkul", "trust", "rizq"], "توكل على الله"),
    **dict.fromkeys(["tawheed", "names", "ikhlas", "tasbih", "dhikr"], "سبحان الله وبحمده"),
    **dict.fromkeys(["tawbah", "istighfar"], "باب التوبة مفتوح"),
    **dict.fromkeys(["shukr", "rahman", "reflection"], "تأمل نعم الله عليك"),
}
ARABIC_HOOK_DEFAULT = "أنصت بقلبك"


def arabic_hook(theme: str) -> str:
    return ARABIC_HOOKS.get(theme or "", ARABIC_HOOK_DEFAULT)


def build_arabic(meta: dict, platform: str, reciter_tag: str, ask: bool = True) -> str:
    """Caption for the Arabic-only version: the verses themselves, the surah and the reciter in Arabic."""
    text = meta.get("arabic", "")
    if len(text) > 600:
        text = text[:600].rsplit(" ", 1)[0] + " ..."
    lines = [arabic_hook(meta.get("theme", "")), "", f"﴿{text}﴾" if text else "",
             f"سورة {meta.get('surah_ar', '')} ({meta['ref']})", f"تلاوة القارئ {meta.get('reciter_ar', '')}", ""]
    if ask:
        lines += [prompt(meta.get("theme", ""))[1], ""]
    tags = ["قرآن", "تلاوة", "القرآن_الكريم", reciter_hashtag(meta, reciter_tag), "quran"]
    lines.append(" ".join((["#shorts"] if platform == "youtube" else []) + ["#" + t for t in tags]))
    return "\n".join(lines).strip()


def follow_line(platform: str, handle: str = "") -> str:
    """One short call to follow, in each platform's own words."""
    if platform == "youtube":
        return "Subscribe for a calm ayah every day."
    h = handle.strip()
    if h and not h.startswith("@"):
        h = "@" + h
    return f"Follow {h} for a calm ayah every day." if h else "Follow for a calm ayah every day."


SHARE_ASK = "Send this to someone who needs to hear it today."
AI_LINE = "Background pictures made with AI."
QUIZ_ASK = "Comment the surah before the answer at the end."
VOICES_ASK = "Comment the number of the voice you love most."
FORMAT_TAGS = {"ramadan": ["ramadan", "ramadan2027"], "kahf": ["surahkahf", "jummah"], "quiz": ["quranquiz"],
               "reciters": ["quranreciters"], "hadith": ["hadith", "sunnah"]}

# ------------------------------------------------------------------------------------- hadith --
# The whole hadith, its grade, its main sunnah.com links, the recitation and the AI label (when there
# are AI pictures) are always in the caption. When a platform's limit is near, the optional parts go
# first, in this order: the Arabic text (YouTube only), the follow line, the footage credit, the note on
# the verse, the background's links, the background, the links to the further narrations.
CAPTION_MAX = {"instagram": 2200, "tiktok": 2200}  # characters
YOUTUBE_MAX_BYTES = 4900  # YouTube allows 5,000 bytes in a description
SALAWAT_SIGN = "ﷺ"
HADITH_GRADE = {
    "agreed": "Grade: sahih (authentic). Agreed upon: narrated by both al-Bukhari and Muslim.",
    "bukhari": "Grade: sahih (authentic). Narrated by al-Bukhari in his Sahih.",
    "muslim": "Grade: sahih (authentic). Narrated by Muslim in his Sahih.",
}
HADITH_TAGS = ["hadith", "sunnah", "prophetmuhammad", "quran", "islam"]


def plain_keep(text: str) -> str:
    """plain(), but the salawat sign after the Prophet's name stays as it is."""
    return plain(text.replace(SALAWAT_SIGN, "QQSAWQQ")).replace("QQSAWQQ", SALAWAT_SIGN)


def _fits(text: str, platform: str) -> bool:
    if platform == "youtube":
        return len(text.encode("utf-8")) <= YOUTUBE_MAX_BYTES
    return len(text) <= CAPTION_MAX.get(platform, 2200)


def build_hadith(meta: dict, platform: str, reciter_tag: str, handle: str = "", ask: bool = True,
                 ig_ask: str = "share", credit: bool = True) -> str:
    """The caption of a hadith video: the opening line, the whole hadith with its reference and grade,
    the background, every source with its sunnah.com link, then the recitation and the verse's link to
    the hadith."""
    h = meta["hadith"]
    t = h["text"]
    main = [r for r in h["refs"] if r["ref"] == t["ref"]]
    main += [r for r in h["refs"] if r["ref"].split(":")[0] != t["ref"].split(":")[0]][:1]
    extra = [r for r in h["refs"] if r not in main]
    seen = {r["ref"] for r in h["refs"]}
    bg_refs = [r for r in h.get("background_refs", []) if r["ref"] not in seen]
    link = lambda r: f"{r['label']}: {r['url']}"
    reciter = plain(meta["reciter_en"])
    names = [{"pexels": "Pexels", "mixkit": "Mixkit"}[s] for s in meta.get("sources", [])]
    footage = ("Footage: " + " / ".join(names)) if credit and names else ""
    if platform == "instagram":
        ask_line = SHARE_ASK if ig_ask == "share" else PROMPT_SALAWAT[2]
    else:
        ask_line = PROMPT_SALAWAT[2] if ask else ""
    theme = THEME_TAGS.get(meta.get("theme", ""))
    tags = list(dict.fromkeys(HADITH_TAGS + ([theme] if theme else []) + [reciter_hashtag(meta, reciter_tag)]))
    if platform == "instagram":  # Instagram counts 5 hashtags at most
        tag_line = " ".join("#" + x for x in tags[:4] + tags[5:6])
    elif platform == "youtube":
        tag_line = " ".join(["#shorts"] + ["#" + x for x in tags[:6]])
    else:
        tag_line = " ".join("#" + x for x in tags[:7])

    def caption(drop: set[str]) -> str:
        lines = [plain_keep(h["hook"]), "", plain_keep(t["en"]),
                 f"{t['label']}, translated by {t['translator']}", "", HADITH_GRADE.get(h.get("grade"), "")]
        if "background" not in drop and h.get("background"):
            lines += ["", "Background: " + plain_keep(h["background"])]
        lines += ["", "Sources (sunnah.com):"] + [link(r) for r in main]
        if "extra" not in drop:
            lines += [link(r) for r in extra]
        if "bg_refs" not in drop:
            lines += [link(r) for r in bg_refs]
        if platform == "youtube" and "arabic" not in drop and t.get("ar"):
            lines += ["", "The hadith in Arabic (" + t["label"] + "):", t["ar"]]
        rec = f"Recitation: Surah {plain(meta['surah_en'])} {meta['ref']}, by {reciter}."
        if "verse_note" not in drop and h.get("verse_note"):
            rec += " " + plain_keep(h["verse_note"])
        lines += ["", rec, ""]
        lines += [x for x in (ask_line, "" if "follow" in drop else follow_line(platform, handle)) if x]
        credit_line = "" if "footage" in drop else footage
        if credit_line or meta.get("ai_visuals"):
            lines += [""] + ([credit_line] if credit_line else []) + ([AI_LINE] if meta.get("ai_visuals") else [])
        lines += ["", tag_line]
        text = "\n".join(lines).strip()
        return re.sub(r"\n{3,}", "\n\n", text).replace("<", "(").replace(">", ")")

    drop: set[str] = set()
    text = caption(drop)
    for part in ("arabic", "follow", "footage", "verse_note", "bg_refs", "background", "extra"):
        if _fits(text, platform):
            break
        drop.add(part)
        text = caption(drop)
    return text


def build_quiz(meta: dict, platform: str, reciter_tag: str, handle: str = "") -> str:
    """The surah quiz: the caption must not give the answer, so no surah name, reference or surah tag."""
    lines = [plain(meta.get("hook") or "Can you name this surah?"), "", QUIZ_ASK,
             f"Recited by {plain(meta['reciter_en'])}", follow_line(platform, handle)]
    if meta.get("ai_visuals"):
        lines.append(AI_LINE)
    tags = ["quran", "quranquiz", "quranrecitation", reciter_hashtag(meta, reciter_tag), "islam"]
    lines += ["", " ".join((["#shorts"] if platform == "youtube" else []) + ["#" + t for t in tags[:5]])]
    return "\n".join(lines).strip()


def build(meta: dict, platform: str, reciter_tag: str, credit: bool = True, handle: str = "",
          ask: bool = True, ig_ask: str = "share") -> str:
    """ask: add the line asking for a comment (config "comment_prompt").
    ig_ask: what the Instagram caption asks for (config "instagram_ask"): "share" (sends to a friend are what
    Instagram weighs most for reaching non-followers; comments stayed at 0 to 4 per reel) or "comment"."""
    if meta.get("lang") == "ar":
        return build_arabic(meta, platform, reciter_tag, ask=ask)
    fmt = meta.get("format", "standard")
    if fmt == "quiz":
        return build_quiz(meta, platform, reciter_tag, handle)
    if fmt == "hadith" and meta.get("hadith"):
        return build_hadith(meta, platform, reciter_tag, handle, ask=ask, ig_ask=ig_ask, credit=credit)
    if fmt == "reciters":  # this format lives on comments, so ask for one everywhere
        ask, ig_ask = True, "comment"
    ref = meta["ref"]
    follow = follow_line(platform, handle)
    ask_line = prompt(meta.get("theme", ""))[2] if ask else ""
    if fmt == "reciters":
        ask_line = VOICES_ASK
    surah = plain(meta["surah_en"])
    hook = plain(meta.get("hook") or "")
    if fmt == "story" and meta.get("story_lines"):
        hook = plain(" ".join(meta["story_lines"]))
    tr = _short(unbracket(meta.get("translation", "")), 420 if platform in ("instagram", "youtube") else 300).replace('"', "'")
    if tr and not tr.endswith("..."):  # a verse cut mid-sentence ends with a dash or comma in the translation
        tr = re.sub(r"[\s,;:-]+$", "", tr)
        if tr and tr[-1] not in ".!?')]":
            tr += " ..."
    tags_extra = [reciter_hashtag(meta, reciter_tag), surah_tag(meta["surah_en"])]
    if meta["passage"] == "2:255":
        tags_extra.append("ayatulkursi")
    theme = THEME_TAGS.get(meta.get("theme", ""))
    if theme:
        tags_extra.append(theme)
    tags_extra = FORMAT_TAGS.get(fmt, [])[:1] + tags_extra
    seen, tags = set(), []
    base = BASE_IG if platform == "instagram" else BASE_TIKTOK
    pool = base + tags_extra + (ARABIC_TAGS if platform == "instagram" else ARABIC_TAGS[:1])
    if platform == "instagram":  # Instagram counts 5 hashtags at most: the ones people search, most specific first
        pool = ["quran", "quranrecitation"] + tags_extra
    for t in pool:
        if t and t not in seen:
            seen.add(t)
            tags.append("#" + t)
    names = [{"pexels": "Pexels", "mixkit": "Mixkit"}[s] for s in meta.get("sources", [])]
    footage = ("Footage: " + " / ".join(names)) if credit and names else ""
    if meta.get("ai_visuals"):
        footage = (footage + "\n" if footage else "") + AI_LINE
    voices = ""
    if fmt == "reciters" and meta.get("voice_names"):
        voices = "  ".join(f"{i}. {plain(n)}" for i, n in enumerate(meta["voice_names"], 1))
    if platform == "instagram":
        # one request only (the comment prompt when it is on), and the words people search for
        lines = [hook, "", f'"{tr}"', f"Quran recitation: Surah {surah} {ref}", voices or f"Recited by {plain(meta['reciter_en'])}",
                 "", (SHARE_ASK if ig_ask == "share" else ask_line) or SHARE_ASK, follow, ""]
        if footage:
            lines += [footage, ""]
        lines.append(" ".join(tags[:5]))
    elif platform == "youtube":
        lines = [hook, "", f'"{tr}"', f"Surah {surah} {ref} - {voices or plain(meta['reciter_en'])}", "",
                 *([ask_line] if ask_line else []), follow, ""]
        if footage:
            lines += [footage, ""]
        lines.append(" ".join(["#shorts"] + tags[:6]))
    else:  # tiktok
        lines = [hook, "", f'"{tr}"', f"Surah {surah} {ref} | {voices or plain(meta['reciter_en'])}", "",
                 *([ask_line] if ask_line else []), follow]
        if footage:
            lines += [footage]
        lines.append(" ".join(tags[:7]))
    return "\n".join(lines).strip()


def youtube_title(meta: dict) -> str:
    """YouTube allows 100 characters: drop the reciter before cutting anything else."""
    if meta.get("lang") == "ar":
        surah_ar = f"سورة {meta.get('surah_ar', '')}"
        for title in (f"{arabic_hook(meta.get('theme', ''))} | {surah_ar} | {meta.get('reciter_ar', '')}",
                      f"{surah_ar} | {meta.get('reciter_ar', '')}"):
            if len(title) <= 100:
                return title
        return surah_ar
    if meta.get("format") == "hadith" and meta.get("hadith"):
        h = meta["hadith"]
        hook = plain_keep(h["hook"]).rstrip(".")
        src = h["text"]["label"].split(",")[0]
        for title in (f"{hook} | {src} | Surah {plain(meta['surah_en'])} {meta['ref']}", f"{hook} | {src}",
                      f"{hook} | Hadith"):
            if len(title) <= 100:
                return title
        return hook[:100].rsplit(" ", 1)[0]
    if meta.get("format") == "quiz":  # never give the answer away in the title
        title = f"{plain(meta['hook']).rstrip('?')}? | Quran quiz | {plain(meta['reciter_en'])}"
        return title if len(title) <= 100 else f"{plain(meta['hook']).rstrip('?')}? | Quran quiz"
    hook = plain(meta["hook"]).rstrip(".")
    surah = f"Surah {plain(meta['surah_en'])} {meta['ref']}"
    # the surah's Arabic name too: many who watch Quran Shorts search and read in Arabic, and the title
    # is one of the few things that tells YouTube which viewers a new Short is for
    ar = f" (سورة {meta['surah_ar']})" if meta.get("surah_ar") else ""
    reciter = plain(meta["reciter_en"])
    for title in (f"{hook} | {surah}{ar} | {reciter}", f"{hook} | {surah} | {reciter}", f"{hook} | {surah}{ar}",
                  f"{hook} | {surah}"):
        if len(title) <= 100:
            return title
    return hook[:100].rsplit(" ", 1)[0]
