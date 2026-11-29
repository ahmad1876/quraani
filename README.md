# Quraani: automatic Quran recitation shorts

Every day this repo makes four 9:16 videos (up to 45 s) and schedules them through Buffer's free plan: Instagram Reels (3 a day: 08:15, 13:15, 19:45), YouTube Shorts (2 a day: 16:15, 19:45) and TikTok (3 a day: 06:00, 12:15, 20:45). Facebook Reels (3 a day, at the Instagram times) are posted straight to the Facebook Page with Meta's free Graph API, because Buffer Free has room for 3 channels and Instagram's sharing to Facebook skips posts made through Buffer. On Fridays a longer video (up to 3 min) takes the place of the 20:45 TikTok short. It is not posted on Instagram (3 of 3 long reels stalled there, November 2026) or YouTube: YouTube blocks Shorts longer than 1 minute that carry a Content ID claim, and recitation recordings are often registered.

Each video is:
- a popular passage (`catalog/passages.json`, 118 passages; the Friday video comes from `catalog/long_passages.json`, 22 longer passages and full short surahs) recited by a well-known reciter (`catalog/reciters.json`, 28 reciters). Clips always start and end on whole ayahs.
- opened by a hook title large at the top for the first 3 seconds, then the surah and reciter names fade in (the reciter in Arabic and English). It is also on the cover, the first caption line and the YouTube title. Each passage has two: the verse's own words (`hook`) and a line that speaks to the viewer (`hook_you`, e.g. "Think you've sinned too much to be forgiven?"), written to stay true to the passage's first verses. A 3-week test on YouTube favoured `hook_you` (975 against 643 median views), but on Instagram the verse's own words did better (7 of 9 reels reached non-followers, against 18 of 37), so the test runs again (config `hook_test`) and now learns from both platforms. Setting `hook_style` to `"you"` or `"verse"` ends it.
- asking for a comment in every caption ("Comment Ameen below." and similar, matched to the passage), except on Instagram, which asks people to send it to someone (config `instagram_ask`: sends are what Instagram weighs most for reaching new people, and comments stayed at 0 to 4 per reel). The on-screen request was dropped (config `comment_prompt_on_screen`): comments and likes fell after it started.
- the Arabic text (Uthmani script, Amiri Quran font) shown phrase by phrase in sync with the reciter (word timings from quran.com, ayah timings from mp3quran.net), with the English meaning (Saheeh International) underneath, split to follow each phrase. For reciters with quran.com word timings, each word turns gold while it is recited (follow-along). The text is kept small and the background shade light so the scenery leads; the shade gets a little stronger only on busy footage like leaves.
- real nature footage from a screened library of free stock clips (`catalog/footage.json`, Pexels and Mixkit), grouped by mood: mountains above the clouds, glaciers, waterfalls, turquoise lakes, coastlines, canyons, dunes, night skies and more. Every clip was hand-picked and checked frame by frame (2 per second) by a person/animal detector; clips with people, animals, buildings or symbols were left out. Each clip has a `score` (3 = breathtaking, 2 = strong, 1 = calm): higher scores are picked more often and each video opens with its strongest shot. Clips are streamed from the original free CDNs, not re-hosted.
- exported as a clean H.264 MP4. Posts are marked "not AI-generated" on Buffer: the recitation and footage are real.

Total cost: R0. GitHub Actions, GitHub Pages, Buffer Free (3 channels, 10 queued posts each), the YouTube Data API and the Quran APIs are free. No card anywhere.

## How it runs

`.github/workflows/daily.yml` runs every night at 03:17 (SA time), plus a safety-net run at 15:17:
1. picks the next passages and reciters (no repeats), renders the videos (25 to 45 s, config `min_seconds`: shorter ones did worst on YouTube and on Instagram). About 70% of videos give the first try to the 8 reciters people watch most (top of the reciter leaderboard below), Al-Fatihah, Ar-Rahman, Ya-Sin, Al-Mulk and Al-Baqarah come back at least once a week with a different reciter (Al-Fatihah every 3 days, config `surah_gap_days`: 4 of 4 reached non-followers on Instagram), and every 3 days a clear winner (about twice the usual views, at least a week old) is remade with another top reciter and new footage (3 of 3 remakes did well on Instagram),
   Two tests run side by side (config `tests`): on even days slot A takes a reciter recorded live in the mosque (`"live": true` in `catalog/reciters.json`, found by measuring the room echo and noise of the recordings), and on odd days slot B was Arabic only (no English line, Arabic opening line, title and caption). The Arabic test is off since 2026-11-29 (`"off": true`): all 3 Arabic-only reels stalled on Instagram. `state/stats.md` compares the tests with the standard videos.
2. publishes them on this repo's GitHub Pages (`gh-pages` branch, only files with posts still waiting),
3. schedules them on Buffer for the times in `config.json`, one day ahead (Buffer Free allows 10 queued posts per channel), and the Facebook Reels on the Page directly (Facebook fetches each video when it is scheduled; Reels must be 3 to 90 s, so the Friday long video is not posted there). If a channel is connected later, a post failed or a queue was full, the next run adds the missing posts for videos that are still online.
4. learns from the numbers: it reads every sent post's stats into `state/metrics.json` (YouTube straight from YouTube with a free API key; Instagram straight from Meta with the Facebook Page token, once it has `instagram_basic` and `instagram_manage_insights`; TikTok only if the Buffer key has `insights:read`, which needs a paid Buffer plan; until the token can read Instagram, `state/instagram_seed.json` holds likes read by hand for November's reels), compares each post with a typical post of the same age on the same platform, and gently favours the passage themes, reciters and footage moods that do better (weights between 0.6 and 1.8, so nothing is ever dropped). `state/stats.md` is a readable summary, refreshed every run.
5. follows what is popular: once a week it searches YouTube for the most viewed Quran Shorts of the last 30 days and finds the surah in each title, and searches once per reciter to rank our reciters by how their recent Shorts do on other channels (the reciter leaderboard). The most watched surahs and reciters get a small boost (weights 1.0 to 1.4, so our own stats still lead). `state/trends.md` lists what it found.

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
4. Facebook Page (optional, free): Reels go to the Page directly, so they need a Meta app and a Page token.
   1. Log in at https://developers.facebook.com with the Facebook account that manages the Page. First time: click Get Started and register as a developer.
   2. Open https://developers.facebook.com/apps/creation/. App details: a name like `Calm Quraan Poster` (Meta refuses names with "Facebook" or "Insta") and your email > Next. Use cases: tick "Manage everything on your Page" > Next. Business: "I don't want to connect a business portfolio yet" > Next. Requirements: Next. Overview: Go to dashboard.
   3. Dashboard > Customize the "Manage everything on your Page" use case > Permissions: click Add next to `pages_manage_posts` and `pages_read_engagement` (`pages_show_list` is already there). For Instagram stats also add `instagram_basic` and `instagram_manage_insights` (if this use case does not list them, add the Instagram use case that does and add them there).
   4. App settings > Basic: Privacy Policy URL and User data deletion (instructions URL) `https://github.com/ahmad1876/quraani/blob/main/PRIVACY.md`, a category (e.g. Education), then Save changes.
   5. Publish the app (Publish in the left menu, or the App Mode switch from Development to Live). This matters: while the app is in Development mode, the Reels it posts are only visible to you. It only uses Standard Access, which Meta grants without App Review for apps used only by their own admins.
   6. Open the Graph API Explorer: https://developers.facebook.com/tools/explorer. Meta App: your app. User or Page: Get User Access Token, tick `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`, `instagram_basic` and `instagram_manage_insights`, Generate Access Token, and allow the Calm Quraan Page and the @calmquraan.daily Instagram account in the Facebook window. (The two Instagram permissions only let the daily job read the reels' numbers. If you already have a token without them, make a new one with these steps and paste it over the secret.)
   7. Make it long-lived: click the i next to the token > Open in Access Token Tool > Extend Access Token (at the bottom) and copy the new token.
   8. Back in the Explorer, paste that token in the Access Token box, type `me/accounts` in the query box and Submit. Copy the `access_token` shown for the Calm Quraan Page. Check it in the Access Token Debugger (https://developers.facebook.com/tools/debug/accesstoken): Expires should say Never.
   9. Repo Settings > Secrets and variables > Actions > New repository secret: name `FACEBOOK_PAGE_TOKEN`, value the Page token.
5. Actions > Quraani daily > Run workflow > `check`. Then Settings > Pages > Deploy from a branch > `gh-pages` / root. Run `check` again until all lines say OK, then run `daily` once.

## Changing things

`config.json`: posting times (`slots`, Africa/Johannesburg time; `facebook` times only apply once `FACEBOOK_PAGE_TOKEN` is set), how many days ahead to schedule, `handle` (e.g. `@calmquraan.daily`) printed small on the videos, `english` (true/false) for the translation line, `hook_title` (true/false) for the opening title, `learn_from_stats` (true/false) for the stats step, `learn_from_trends` (true/false) for the weekly YouTube trends step, `comment_prompt`, `follow_along` and `hook_test` (true/false) for the comment request, the gold follow-along words and the opening line test, `focus_reciters` (`top` = how many leaderboard reciters, `share` = how often they get first try), `weekly_surahs` (surah numbers that come back every week), `remake` (`every_days`, `min_score` = 0.7 is about twice the usual views, `min_age_days`; `"off": true` to stop), `youtube_channel` (optional, e.g. `@yourhandle`) to find our YouTube videos when Buffer gives no link, the `L` slot (`"long": true`, `"weekdays": [4]` = Fridays, Monday is 0, `"replaces": "B"` = posts in place of slot B that day, on the platforms the long slot lists) for the longer video, and `platform_plan` to pause a platform or limit it to some slots from a date on (used to warm up TikTok: paused, then 1, 2 and 3 posts a day).

After a style change, Actions > Quraani daily > Run workflow > `rerender` redoes the videos that are already scheduled, under the same links. `new-footage` does the same with fresh clips from the library (useful after adding footage).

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
