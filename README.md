# Quraani: automatic Quran recitation shorts

Every day this repo makes four 9:16 videos (up to 45 s) and schedules them through Buffer's free plan: Instagram Reels (3 a day: 08:15, 13:15, 19:45), YouTube Shorts (2 a day: 16:15, 19:45) and TikTok (3 a day: 06:00, 12:15, 20:45). On Fridays a longer video (up to 3 min) takes the place of the 20:45 TikTok short. It is not posted on Instagram (3 of 3 long reels stalled there, November 2026) or YouTube: YouTube blocks Shorts longer than 1 minute that carry a Content ID claim, and recitation recordings are often registered.

Each video is:
- a popular passage (`catalog/passages.json`, 118 passages; the Friday video comes from `catalog/long_passages.json`, 22 longer passages and full short surahs) recited by a well-known reciter (`catalog/reciters.json`, 28 reciters). Clips always start and end on whole ayahs.
- opened by a hook title large at the top for the first 3 seconds, then the surah and reciter names fade in (the reciter in Arabic and English). It is also on the cover, the first caption line and the YouTube title. Each passage has two: the verse's own words (`hook`) and a line that speaks to the viewer (`hook_you`, e.g. "Think you've sinned too much to be forgiven?"), written to stay true to the passage's first verses. A 3-week test on YouTube favoured `hook_you` (975 against 643 median views), but on Instagram the verse's own words did better (7 of 9 reels reached non-followers, against 18 of 37), so the test runs again (config `hook_test`) and now learns from both platforms. Setting `hook_style` to `"you"` or `"verse"` ends it.
- asking for a comment in every caption ("Comment Ameen below." and similar, matched to the passage), except on Instagram, which asks people to send it to someone (config `instagram_ask`: sends are what Instagram weighs most for reaching new people, and comments stayed at 0 to 4 per reel). The on-screen request was dropped (config `comment_prompt_on_screen`): comments and likes fell after it started.
- the Arabic text (Uthmani script, Amiri Quran font) shown phrase by phrase in sync with the reciter (word timings from quran.com, ayah timings from mp3quran.net), with the English meaning (Saheeh International) underneath, split to follow each phrase. For reciters with quran.com word timings, each word turns gold while it is recited (follow-along). The text is kept small and the background shade light so the scenery leads; the shade gets a little stronger only on busy footage like leaves.
- real nature footage from a screened library of free stock clips (`catalog/footage.json`, Pexels and Mixkit), grouped by mood: mountains above the clouds, glaciers, waterfalls, turquoise lakes, coastlines, canyons, dunes, night skies and more. Every clip was hand-picked and checked frame by frame (2 per second) by a person/animal detector; clips with people, animals, buildings or symbols were left out. Each clip has a `score` (3 = breathtaking, 2 = strong, 1 = calm): higher scores are picked more often and each video opens with its strongest shot. Clips are streamed from the original free CDNs, not re-hosted. This "stock" library is one of four background sources (config `visuals`, see below):
  - `stock`: the Pexels and Mixkit library above.
  - `nasa`: public-domain 4K footage filmed from the International Space Station (`catalog/footage.json`, `"src": "nasa"`): 46 clips of Earth by day, cities at night and auroras. NASA's own footage needs no permission and no credit (we never use the NASA logo or suggest NASA endorses us). The compilations are 50 minutes long, so each clip is a short window cut straight from NASA's server at render time and cropped to 9:16. `scripts/nasa_footage.py` adds more: it finds stretches with no cut or fade and checks them for people.
  - `pattern`: an Islamic geometric star pattern drawn in code (`src/procedural.py`, Hankin's method on the octagon-and-square tiling). The stars open and close as the pattern slowly turns, in gold on emerald, midnight blue, dusk or teal, faint behind the text. Nothing to license or credit.
  - `ai`: pictures from Cloudflare Workers AI's free daily allowance (`src/ai_visuals.py`, FLUX.1 schnell, about 100 pictures a day free), each turned into a slow camera move. Every picture is checked by the same person/animal detector, and videos with AI pictures are labelled as AI-made on every platform (Buffer's AI flag and a line in the caption). Only used once its two keys are set (setup step 5).
- one of seven formats (config `formats`, `src/make.py`):
  - `standard`: as described above.
  - `parable`: a parable from the Quran told scene by scene (`catalog/parables.json`, 14 parables: the seed that grows seven ears (2:261), the good tree (14:24-26), the light verse (24:35), the dead earth brought to life (36:33-36) and more). With AI pictures on, each scene of the parable is its own picture, in order; without, it uses the other sources.
  - `reciters`: one short ayah by 3 to 5 reciters in a row, numbered, ending with "Which voice is yours? Comment its number" (`catalog/reciters_ayat.json`). Every voice recites exactly the same words.
  - `story`: 2 or 3 short lines at the top lead into the passage, one at a time, before the surah header comes in (`catalog/stories.json`, 18 stories: parents, hardship, despair, grief, money...). They are reflections written for the passage, never presented as true events or as hadith.
  - `quiz`: "Can you name this surah?": the surah's name is hidden until the last seconds, and the caption and title never give it away.
  - `kahf`: every Friday, slot C is a Surah Al-Kahf passage opening with "It's Friday. Have you read Surah Al-Kahf today?" (config `friday_kahf`).
  - `ramadan`: during Ramadan, slot A posts one passage a day from juz 1 to juz 30 ("Ramadan day 12: ...", "the last ten nights" from day 21; `catalog/ramadan.json`, config `ramadan`). The start date (8 February 2027) is an estimate: correct it once the moon is sighted.
  The free slots get a format by weight: `standard` starts at about 30%, parables and stories at about 18% each (the pattern behind the top Quran Shorts, see `state/playbook.md`), reciters 17% and the quiz 14%; then the stats and the Gemini research move the weights toward what does best. Every format keeps at least an 8% chance, so none stops being measured.
- exported as a clean H.264 MP4. Posts are marked "not AI-generated" on Buffer, except videos with AI pictures, which are marked AI-generated: the recitation and the other footage are real.

Total cost: R0. GitHub Actions, GitHub Pages, Buffer Free (3 channels, 10 queued posts each), the YouTube Data API and the Quran APIs are free. No card anywhere.

## How it runs

`.github/workflows/daily.yml` runs every night at 03:17 (SA time), plus a safety-net run at 15:17:
1. picks the next passages and reciters (no repeats), renders the videos (25 to 45 s, config `min_seconds`: shorter ones did worst on YouTube and on Instagram). About 70% of videos give the first try to the 8 reciters people watch most (top of the reciter leaderboard below), Al-Fatihah, Ar-Rahman, Ya-Sin, Al-Mulk and Al-Baqarah come back at least once a week with a different reciter (Al-Fatihah every 3 days, config `surah_gap_days`: 4 of 4 reached non-followers on Instagram), and every 3 days a clear winner (about twice the usual views, at least a week old) is remade with another top reciter and new footage (3 of 3 remakes did well on Instagram),
   Two tests run side by side (config `tests`): on even days slot A takes a reciter recorded live in the mosque (`"live": true` in `catalog/reciters.json`, found by measuring the room echo and noise of the recordings), and on odd days slot B was Arabic only (no English line, Arabic opening line, title and caption). The Arabic test is off since 2026-11-29 (`"off": true`): all 3 Arabic-only reels stalled on Instagram. `state/stats.md` compares the tests with the standard videos.
2. publishes them on this repo's GitHub Pages (`gh-pages` branch, only files with posts still waiting),
3. schedules them on Buffer for the times in `config.json`, one day ahead (Buffer Free allows 10 queued posts per channel). If a channel is connected later, a post failed or a queue was full, the next run adds the missing posts for videos that are still online.
4. learns from the numbers: it reads every sent post's stats into `state/metrics.json` (YouTube straight from YouTube with a free API key; TikTok and Instagram only if the Buffer key has `insights:read`, which needs a paid Buffer plan; `state/instagram_seed.json` holds Instagram likes read by hand, for reels with no numbers), compares each post with a typical post of the same age on the same platform, and gently favours the passage themes, reciters, footage moods, formats and background sources that do better (weights between 0.6 and 1.8, so nothing is ever dropped). `state/stats.md` is a readable summary, refreshed every run.
5. follows what is popular: once a week it searches YouTube for the most viewed Quran Shorts of the last 30 days (videos that never mention the Quran, a surah or a reciter, like the drama clips YouTube mixes in, are left out) and finds the surah in each title, and searches once per reciter to rank our reciters by how their recent Shorts do on other channels (the reciter leaderboard). The most watched surahs and reciters get a small boost (weights 1.0 to 1.4, so our own stats still lead). `state/trends.md` lists what it found.
6. studies the winners with Gemini (optional, free, `src/research.py`): once a week Gemini watches the most viewed Quran Shorts that step 5 found (a dozen new ones a run, straight from their YouTube links) and fills in the same checklist for each: the kind of video, the visuals, the hook in the first second, whether something happens on screen, cuts, text, loop, why it works and a lesson for us. `state/playbook.md` is the readable result. The views behind each kind of video give our formats and background sources a gentle push (weights 0.8 to 1.3); our own stats still count more. Videos that show people or animals or use music are listed but never counted. Gemini cannot scroll Instagram or TikTok (they need a login and do not allow scraping), so this runs on YouTube, where the same niche posts.
7. checks every video before it is published (optional, `research.review`): Gemini watches the finished file. If it clearly shows a person or an animal, or has music, the video is made again with other footage (and skipped if it fails twice). Gemini's 1 to 10 "would this stop a scroll" score is only recorded: `state/stats.md` compares it with the real results, so we can see whether it predicts anything before trusting it.

## Setup (done once)

1. Buffer: TikTok, Instagram (Creator/Business) and YouTube connected; a personal API key with `account:read`, `posts:read` and `posts:write` (plus `insights:read` on a paid plan, for Instagram and TikTok stats).
2. Repo secret `BUFFER_API_KEY` (Settings > Secrets and variables > Actions) holding the Buffer key. Buffer keys last up to a year: when it expires, make a new one in Buffer (Settings > API) and paste it over this secret.
3. YouTube API key (free, no card), for YouTube stats and trends:
   1. Sign in at https://console.cloud.google.com with a Google account. Accept the terms if asked. If it asks you to start a free trial or add a card, skip it: this API does not need billing.
   2. Top bar > project picker > New project > name it `quraani` > Create, then select it.
   3. Search bar > "YouTube Data API v3" > Enable.
   4. APIs & Services > Credentials > Create credentials > API key. Copy the key.
   5. On the new key: Edit > API restrictions > Restrict key > tick "YouTube Data API v3" > Save.
   6. Repo Settings > Secrets and variables > Actions > New repository secret: name `YOUTUBE_API_KEY`, value the key.
   7. If `state/stats.md` stays empty for YouTube after two days, put your YouTube handle in `config.json` as `"youtube_channel": "@yourhandle"` so the job can find the videos itself.
4. Gemini (optional, free, no card): for the weekly research and the check before posting.
   1. Sign in at https://aistudio.google.com with a Google account and accept the terms.
   2. Get API key > Create API key (pick the `quraani` project from step 3 if it asks). Copy the key.
   3. Repo Settings > Secrets and variables > Actions > New repository secret: name `GEMINI_API_KEY`, value the key.
   On the free tier Google may use what is sent to improve its products; we only send public YouTube links and our own finished videos.
5. Cloudflare Workers AI (optional, free, no card): for the AI pictures.
   1. Sign up at https://dash.cloudflare.com/sign-up (the free plan).
   2. Your account ID is on the right of the account home page (or in the address bar after `dash.cloudflare.com/`). Copy it.
   3. My Profile > API Tokens > Create Token > Create Custom Token: name `quraani`, Permissions: Account > Workers AI > Read, and Account > Workers AI > Edit. Continue > Create Token. Copy the token.
   4. Add two repo secrets: `CLOUDFLARE_ACCOUNT_ID` (the account ID) and `CLOUDFLARE_API_TOKEN` (the token).
   The free allowance (10,000 neurons a day) is about 100 pictures; a day of videos uses about 15.
6. Actions > Quraani daily > Run workflow > `check`. Then Settings > Pages > Deploy from a branch > `gh-pages` / root. Run `check` again until all lines say OK, then run `daily` once.

## Changing things

`config.json`: posting times (`slots`, Africa/Johannesburg time), how many days ahead to schedule, `handle` (e.g. `@calmquraan.daily`) printed small on the videos, `english` (true/false) for the translation line, `hook_title` (true/false) for the opening title, `learn_from_stats` (true/false) for the stats step, `learn_from_trends` (true/false) for the weekly YouTube trends step, `comment_prompt`, `follow_along` and `hook_test` (true/false) for the comment request, the gold follow-along words and the opening line test, `focus_reciters` (`top` = how many leaderboard reciters, `share` = how often they get first try), `weekly_surahs` (surah numbers that come back every week), `remake` (`every_days`, `min_score` = 0.7 is about twice the usual views, `min_age_days`; `"off": true` to stop), `youtube_channel` (optional, e.g. `@yourhandle`) to find our YouTube videos when Buffer gives no link, the `L` slot (`"long": true`, `"weekdays": [4]` = Fridays, Monday is 0, `"replaces": "B"` = posts in place of slot B that day, on the platforms the long slot lists) for the longer video, and `platform_plan` to pause a platform or limit it to some slots from a date on (used to warm up TikTok: paused, then 1, 2 and 3 posts a day).

After a style change, Actions > Quraani daily > Run workflow > `rerender` redoes the videos that are already scheduled, under the same links. `new-footage` does the same with fresh clips from the library (useful after adding footage).

New in config: `formats` and `visuals` (starting weights for the kinds of video and the background sources; 0 switches one off), `parable_ai` (parables use AI pictures when they are set up), `friday_kahf` (`slot`, or `"off": true`), `ramadan` (`start`, `days`, `slot`), `reciters_count` (voices in a reciters video), `quiz_passages` (optional list of passage ids for the quiz), `research` and `gemini_review` (true/false), `gemini_model` (optional; the default follows Google's current Flash model) and `ai_images` (optional: `model`, `steps`, `width`, `height` for Cloudflare).

More NASA clips: `python scripts/nasa_footage.py --sheet exp65 x 465 1185` makes contact sheets of the 9:16 crops around those times (seconds) to look at; `python scripts/nasa_footage.py exp65 earth-from-space 465 1185` adds them (other sources: `exp67`, `earthday21`; `--crop 0.3` moves the crop left).

Run locally: `pip install -r requirements.txt && python -m playwright install chromium`, then `python scripts/batch.py 5 out/batch` renders five videos with their captions.

## Instagram agent skills (for Claude)

`.claude/skills/ig-*` holds the 13 skills from [instagram-agent-skill](https://github.com/Jakeschincariol/instagram-agent-skill)
(MIT, copied at d03c56b; licence in `.claude/skills/INSTAGRAM-AGENT-LICENSE`). They load automatically in any Claude Code
session opened on this repo. They write; nothing is posted without you. They read `.claude/instagram/voice.md`
(Calm Quraan's voice and off-limits rules) and write their notes (`plan.md`, `swipe.md`, `log.md`) next to it.

Useful here: `/ig-caption` (caption lint; the daily captions already pass it: 5 hashtags, one ask, "Quran recitation"
in the text), `/ig-profile` (score and rewrite the bio), `/ig-viral` (what Quran reels are working, by outlier multiple),
`/ig-audit` (post-mortem on our posts), `/ig-plan`, `/ig-reply` and `/ig-comment` (replies and comments). `/ig-reel`'s
hook score rewards numbers and stakes, so do not use it to rewrite verse lines.
