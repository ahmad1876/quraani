# Quraani: automatic Quran recitation shorts

Every day this repo makes four 9:16 videos (up to 45 s) and schedules them through Buffer's free plan: Instagram Reels (3 a day: 08:15, 13:15, 19:45), YouTube Shorts (2 a day: 16:15, 19:45) and TikTok (3 a day: 06:00, 12:15, 20:45). On Fridays a longer video (up to 3 min) takes the place of the 20:45 TikTok short. It is not posted on Instagram (3 of 3 long reels stalled there, November 2026) or YouTube: YouTube blocks Shorts longer than 1 minute that carry a Content ID claim, and recitation recordings are often registered.

Each video is:
- a popular passage (`catalog/passages.json`, 118 passages; the Friday video comes from `catalog/long_passages.json`, 22 longer passages and full short surahs) recited by a well-known reciter (`catalog/reciters.json`, 28 reciters). Clips always start and end on whole ayahs.
- opened by a hook title large at the top for the first 3 seconds (white on a dark rounded box, about 30 pt on a phone), then the surah and reciter names fade in (the reciter in Arabic and English). It is also on the cover, the first caption line and the YouTube title. Each passage has two: the verse's own words (`hook`) and a line that speaks to the viewer (`hook_you`, e.g. "Think you've sinned too much to be forgiven?"), written to stay true to the passage's first verses. A 3-week test on YouTube favoured `hook_you` (975 against 643 median views), but on Instagram the verse's own words did better (7 of 9 reels reached non-followers, against 18 of 37), so the test runs again (config `hook_test`) and now learns from both platforms. Setting `hook_style` to `"you"` or `"verse"` ends it.
- asking for a comment in every caption ("Comment Ameen below." and similar, matched to the passage), except on Instagram, which asks people to send it to someone (config `instagram_ask`: sends are what Instagram weighs most for reaching new people, and comments stayed at 0 to 4 per reel). The on-screen request was dropped (config `comment_prompt_on_screen`): comments and likes fell after it started.
- the Arabic text (Uthmani script, Amiri Quran font) shown phrase by phrase in sync with the reciter (word timings from quran.com, ayah timings from mp3quran.net), with the English meaning (Saheeh International) underneath, split to follow each phrase. For reciters with quran.com word timings, each word turns gold while it is recited (follow-along). The text is sized to read at a glance on a phone (Arabic up to 92 px, English up to 50 px on the 1080 px frame) and kept left of the like and share buttons; the shade behind it gets a little stronger only on busy footage like leaves. Until December 2026 the text was kept small so the scenery led (the opening line read at about 19 pt on a phone, the English at about 11 pt): see "Why most Shorts stopped near 1,000 views" below.
- real nature footage from a screened library of free stock clips (`catalog/footage.json`, Pexels and Mixkit), grouped by mood: mountains above the clouds, glaciers, waterfalls, turquoise lakes, coastlines, canyons, dunes, night skies and more. Every clip was hand-picked and checked frame by frame (2 per second) by a person/animal detector; clips with people, animals, buildings or symbols were left out. Each clip has a `score` (3 = breathtaking, 2 = strong, 1 = calm): higher scores are picked more often and each video opens with its strongest shot. A new shot comes about every 5 seconds, on the reciter's phrase changes (`make.clip_count`, `compose.plan_cuts`; it was one shot per 12.5 s), with a short 0.4 s dissolve, and the first shot opens a little zoomed in and eases back to the full frame in the first 1.4 s (`compose.reveal_filter`), so the video moves from its first frame. Clips are streamed from the original free CDNs, not re-hosted. This "stock" library is one of four background sources (config `visuals`, see below):
  - `stock`: the Pexels and Mixkit library above.
  - `nasa`: public-domain 4K footage filmed from the International Space Station (`catalog/footage.json`, `"src": "nasa"`): 46 clips of Earth by day, cities at night and auroras. NASA's own footage needs no permission and no credit (we never use the NASA logo or suggest NASA endorses us). The compilations are 50 minutes long, so each clip is a short window cut straight from NASA's server at render time and cropped to 9:16. `scripts/nasa_footage.py` adds more: it finds stretches with no cut or fade and checks them for people.
  - `pattern`: an Islamic geometric star pattern drawn in code (`src/procedural.py`, Hankin's method on the octagon-and-square tiling). The stars open and close as the pattern slowly turns, in gold on emerald, midnight blue, dusk or teal, faint behind the text. Nothing to license or credit. Its starting weight is 0.3 (the others 1.0 to 1.2): one dark, slow design for the whole video is the opposite of the moving first second Shorts need.
  - `ai`: pictures from Cloudflare Workers AI's free daily allowance (`src/ai_visuals.py`, FLUX.1 schnell, about 100 pictures a day free), each turned into a slow camera move. Every picture is checked by the same person/animal detector, and videos with AI pictures are labelled as AI-made on every platform (Buffer's AI flag and a line in the caption). Only used once its two keys are set (setup step 5).
- one of eight formats (config `formats`, `src/make.py`):
  - `standard`: as described above.
  - `parable`: a parable from the Quran told scene by scene (`catalog/parables.json`, 14 parables: the seed that grows seven ears (2:261), the good tree (14:24-26), the light verse (24:35), the dead earth brought to life (36:33-36) and more). With AI pictures on, each scene of the parable is its own picture, in order; without, it uses the other sources.
  - `reciters`: one short ayah by 3 to 5 reciters in a row, numbered, ending with "Which voice is yours? Comment its number" (`catalog/reciters_ayat.json`). Every voice recites exactly the same words.
  - `story`: 2 or 3 short lines at the top lead into the passage, one at a time, before the surah header comes in (`catalog/stories.json`, 18 stories: parents, hardship, despair, grief, money...). They are reflections written for the passage, never presented as true events or as hadith.
  - `quiz`: "Can you name this surah?": the surah's name is hidden until the last seconds, and the caption and title never give it away.
  - `hadith`: an authentic hadith, told as a story (`catalog/hadiths.json`, 16 hadiths, see "The hadiths" below). The opening line comes first, then the hadith in short lines at the top, one line at a time, while the recitation plays. A small gold line above them gives the source, for example "Sahih al-Bukhari 3149 · Sahih Muslim 1057a". The surah header comes in after the last line. Each hadith has a link to the passage that the video recites: a person in the hadith recites it, Allah revealed it after the event, it tells of the same event, the hadith quotes it, or it has the same message (the caption tells which).
  - `kahf`: every Friday, slot C is a Surah Al-Kahf passage opening with "It's Friday. Have you read Surah Al-Kahf today?" (config `friday_kahf`).
  - `ramadan`: during Ramadan, slot A posts one passage a day from juz 1 to juz 30 ("Ramadan day 12: ...", "the last ten nights" from day 21; `catalog/ramadan.json`, config `ramadan`). The start date (8 February 2027) is an estimate: correct it once the moon is sighted.
  The free slots get a format by weight: `standard` starts at about 25%, parables, stories and hadiths at about 16% each (the pattern behind the top Quran Shorts, see `state/playbook.md`), reciters 14% and the quiz 12%; then the stats and the Gemini research move the weights toward what does best. Every format keeps at least an 8% chance, so none stops being measured.
- exported as a clean H.264 MP4. Posts are marked "not AI-generated" on Buffer, except videos with AI pictures, which are marked AI-generated: the recitation and the other footage are real.

Total cost: R0. GitHub Actions, GitHub Pages, Buffer Free (3 channels, 10 queued posts each), the YouTube Data API and the Quran APIs are free. No card anywhere.

## Why most Shorts stopped near 1,000 views (December 2026)

What the numbers in `state/metrics.json` showed (120 Shorts with views, October to early December 2026):
- YouTube shows every new Short to a first test audience, here about 1,000 people. 116 of 120 Shorts stayed at 1,500 views or fewer (108 below 1,300), and their views stopped 1 to 2 days after posting: YouTube did not send them further.
- The people who watched liked them: about 11 of every 100 viewers left a like, a high share for Shorts. So the passages and the recitations were not the problem; the first second was. YouTube sends a Short further when few people swipe away at the start.
- The first second was easy to swipe past: small text (the opening line read at about 19 pt on a phone, the English at about 11 pt), slow, calm footage with a new shot only every 12.5 s, and the same look as thousands of other Quran Shorts. The Quran Shorts that break out open with large text, and something happens on screen from the first frame (`state/playbook.md`).
- Not the cause: video length (every length band had a median of 860 to 1,030 views) and posting the same passage again (0.96 to 1.07 times the same week's median).
- Late November the views fell further (a median of about 1,000, then about 300). 6 YouTube posts from 20 to 29 November were never sent by Buffer. The data cannot show why; the "YouTube checks" part of `state/stats.md` now looks for blocked, private and "made for kids" Shorts every run.

What changed: large text on a dark box that reads at a glance, a new shot about every 5 seconds, a zoom that moves the first second, less of the static pattern background, the surah's Arabic name in the YouTube title, and the checks above. Watch the "Past the first test" column in `state/stats.md`: it was 0% every week since the week of 19 October.

## How it runs

`.github/workflows/daily.yml` runs every night at 03:17 (SA time), plus a safety-net run at 15:17:
1. picks the next passages and reciters (no repeats), renders the videos (25 to 45 s, config `min_seconds`: shorter ones did worst on YouTube and on Instagram). About 70% of videos give the first try to the 8 reciters people watch most (top of the reciter leaderboard below), Al-Fatihah, Ar-Rahman, Ya-Sin, Al-Mulk and Al-Baqarah come back at least once a week with a different reciter (Al-Fatihah every 3 days, config `surah_gap_days`: 4 of 4 reached non-followers on Instagram), and every 3 days a clear winner (about twice the usual views, at least a week old) is remade with another top reciter and new footage (3 of 3 remakes did well on Instagram),
   Two tests run side by side (config `tests`): on even days slot A takes a reciter recorded live in the mosque (`"live": true` in `catalog/reciters.json`, found by measuring the room echo and noise of the recordings), and on odd days slot B was Arabic only (no English line, Arabic opening line, title and caption). The Arabic test is off since 2026-11-29 (`"off": true`): all 3 Arabic-only reels stalled on Instagram. `state/stats.md` compares the tests with the standard videos.
   Before a slot gets the `hadith` format, the run checks every hadith against the source data (`src/hadith_check.py`). A hadith that does not pass is left out, and the log says why (see "The hadiths").
2. publishes them on this repo's GitHub Pages (`gh-pages` branch, only files with posts still waiting),
3. schedules them on Buffer for the times in `config.json`, one day ahead (Buffer Free allows 10 queued posts per channel). If a channel is connected later, a post failed or a queue was full, the next run adds the missing posts for videos that are still online.
4. learns from the numbers: it reads every sent post's stats into `state/metrics.json` (YouTube straight from YouTube with a free API key; TikTok and Instagram only if the Buffer key has `insights:read`, which needs a paid Buffer plan; `state/instagram_seed.json` holds Instagram likes read by hand, for reels with no numbers), compares each post with a typical post of the same age on the same platform, and gently favours the passage themes, reciters, footage moods, formats and background sources that do better (weights between 0.6 and 1.8, so nothing is ever dropped). `state/stats.md` is a readable summary, refreshed every run. Its "YouTube checks" part shows the channel's subscribers (one row a day in `state/channel.json`), how many Shorts got past YouTube's first test (more than 1,500 views) each week, and every post of the last 21 days that Buffer did not send or that YouTube limits: blocked in some countries (a copyright claim can do this), private or removed, set as made for kids, or age-restricted.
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

## The hadiths

`catalog/hadiths.json` has 16 hadiths for the `hadith` format. Each one tells a true event with a clear lesson: the Prophet ﷺ weeps when Ibn Mas'ud recites An-Nisa, Abu Bakr in the cave, the moon splits, a Bedouin pulls the Prophet's cloak, a mother among the captives, the angel of the mountains, and more.

How the hadiths were chosen:

- Each hadith is in Sahih al-Bukhari or Sahih Muslim. 15 of the 16 are in both books, from the same Companion (agreed upon). One, the words of Abu Bakr on the day the Prophet ﷺ died, is in Sahih al-Bukhari only. Its caption says this.
- No hadith in the list gives a ruling on which the four Sunni madhabs disagree. No hadith in the list has words about the attributes of Allah that the schools explain in different ways. The `notes` field of each record tells why the hadith is safe on these points.
- Some well-known hadiths were left out for these reasons, for example: the man who gave water to a dog (the purity of dogs), the Bedouin who urinated in the mosque (purification), the hadith of Jibril (more than one explanation of a sign of the Hour), the Ansari guest (an attribute of Allah), and Ubayy and Ayat al-Kursi (whether some verses are better than others).

The texts and the links:

- The full English and Arabic texts come from the hadith-api data by fawazahmed0 (on jsDelivr). This data has the sunnah.com translations: Muhsin Khan for al-Bukhari, Abdul Hamid Siddiqui for Muslim.
- Only the punctuation was tidied: missing closing quotes and full stops, and extra spaces. No word was changed. The daily run checks this for every hadith before it picks one, and `python scripts/check_hadiths.py` shows the same check. The check also tests each reference and each link.
- The lines on the screen tell the same narration in short, plain English, close to the translation. When a detail comes from a second narration, that narration is in the list of sources.
- The links go to sunnah.com and use its numbers. In Sahih Muslim, a letter after the number (800a, 2639d) gives one narration under that number. The sunnah.com pages were not opened during this work, because the site blocks automated requests. Open some links once before the first posts, to make sure that they show the correct hadith.

In the daily run:

- The free slots get the `hadith` format by weight (config `formats`, start weight 1.0: about 1 free slot in 6). The post stats then move this weight, as they do for the other formats. A weight of 0 stops the format.
- Each hadith is used once before a hadith comes back. A repeat gets a reciter that did not recite that passage before.
- Before the run picks a hadith, it checks every record in `catalog/hadiths.json` against the source data (`src/hadith_check.py`): the fields, the length of the lines, each reference and link, the grade, and the English and Arabic texts. A hadith that does not pass is left out of that run, and the job log shows `left out <id>: <reason>`. If the run cannot get the source data, it makes no hadith video, and the slot gets a standard video.
- The source data (about 28 MB) is kept in `.cache/http` for 30 days. The workflow keeps this folder between runs, so a normal run downloads nothing.
- The `check` mode of the workflow also runs this check (`scripts/check_setup.py`).

The caption has the opening line, the full hadith with its reference and translator, the grade, a short background, a sunnah.com link for each narration, and the recitation with its link to the hadith. On YouTube, the Arabic text is added when it fits. Instagram and TikTok allow 2,200 characters, and YouTube allows 5,000 bytes. When a caption is too long, optional parts go first, in this order: the Arabic text, the follow line, the footage credit, the note on the verse, the links in the background, the background, the links to the other narrations. The full hadith, the grade, the main links, the recitation line and the AI label always stay (`captions.build_hadith`).

To add a hadith, add a record to `catalog/hadiths.json` with the same fields, then run `python scripts/check_hadiths.py`. The daily run leaves out a record that does not pass this check. The check cannot see whether the lines on the screen tell the narration correctly, so a person must read them:

- `passage`, `surah`, `start`, `end`: the passage that the video recites. `need` (optional) is the last ayah that the video must recite.
- `link` and `verse_note`: how the passage connects to the hadith (`recited`, `revealed`, `about`, `quoted`, `named` or `theme`). For `theme`, the note must say that we chose the verse.
- `hook` and `lines`: the opening line and the lines on the screen (90 characters or less each).
- `text`: the full narration (`ref`, `label`, `translator`, `en`, `ar`). `refs` and `background_refs`: the narrations with their sunnah.com links. `grade`: `agreed`, `bukhari` or `muslim`. `source_line`: the gold line on the screen.

The recitation must be long enough for all the lines (`make.hadith_min_seconds`). A hadith with long lines fits fewer reciters. To see one hadith video: `python scripts/make_one.py hadith:cave-two yasser-aldosari` renders it and shows its Instagram caption.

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
