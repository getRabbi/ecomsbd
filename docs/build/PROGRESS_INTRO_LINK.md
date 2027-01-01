# Creator intro video, a YouTube link: build ledger

Brief: `docs/build/CREATOR_INTRO_LINK_PROMPT.md` (a local file on the operator's machine; Parts 1 and 2 are final) · Base: main `0a313d4` · **One branch (`creator/intro-link`), one draft PR ("Creator intro video: a YouTube link instead of an upload"), one merge, in N4**

## Now

**The link version is live (PR #221, main `f70f3d6`, database `a85001`). The switch is on for the one test creator and off for everybody else. Open: N4, step 5, the check with a real video, which needs the operator's `TEST_LINK` and sign-ins; then step 6, on for everybody.**

| Phase | What | State | Commit |
| --- | --- | --- | --- |
| N0 | Off, then map | done | "intro link: N0 off and map" |
| N1 | Backend | done | "intro link: N1 backend" |
| N2 | Web | done | "intro link: N2 web" |
| N3 | Phone and documents | done | "intro link: N3 phone and documents" |
| N4 | Full suites, walk, release (the only merge), switch on | steps 1 to 4 done; step 5 waits for the operator | PR #221, `f70f3d6` |

**Migrations:** the head on main is `a84001` (`20270102_0100_a84001_payout_fee.py`). No open PR adds one (checked #207, #211, #213, #217, #218, #220). N1 chains from `a84001`. Looked again in N4: main had not moved, no other open PR adds one. `a85001` is on production.

**Production (2026-12-29):** the switch had one row, for one test creator, no global row. It is off now, with an audit line, and was read back. No video was deleted. `YOUTUBE_API_KEY` is set for the API (whether it works is seen in N4, step 5). After the release: API and worker run `f70f3d6`, database `a85001`, web version `686981f2-5164-4ede-8078-c011ab5f6a20`, public site version `72a9a6ec-eab9-4b1e-b920-68f20384df14`.

## Rollback (written before the release)

- **At any time:** `creator_intro_enabled` off. Nothing else changes.
- API and worker: the build of `0a313d4` (`flowing-rest-8256`). It runs on `a85001` too: the migration only adds two nullable columns.
- Web: version `56a6db17-5d22-4ea1-93b6-cef41c6af39a`. Public site: version `04c1cf97-00de-42e4-811d-de78009d5470`.
- Database: stays at `a85001`. No downgrade without the operator.

## Findings, checked on main `0a313d4`

Paths are under `backend/app/` unless they start with `apps/`.

| # | Result | Where |
| --- | --- | --- |
| F1 | Confirmed | `creator_profiles/intro.py` `_upload_key` :93, `_video_key` :97, `start` :140, `confirm` :163 |
| F2 | Confirmed | `apps/web/lib/video.ts` `videoProblem`; the phone's `core/video.dart` has the same rule |
| F3 | Confirmed, and one more trap | `social/youtube.py` `parse_url` :67, `_split` :57. `_VIDEO_ID` ends in `$`, which also matches before a line break: `watch?v={id}%0A` gave an id of 12 characters |
| F4 | Confirmed | `YouTubePublic` :114; `social/registry.py` `platform_for` :53, `FLAG_OFF` :65 |
| F5 | Confirmed | `apps/web/lib/channel.ts` `embedUrl` :229; `VideoGrid` in `apps/web/app/(network)/channel-views.tsx` |
| F6 | Confirmed | `apps/web/next.config.ts` :136, :143; `apps/web/lib/panel-route.ts` :100. The public site and the app send `strict-origin-when-cross-origin` |
| F7 | Confirmed | `apps/mobile_flutter/lib/features/market_v2/profile_parts.dart` `openLink` :451 (it does not say whether the link opened) |
| F8 | Confirmed | `_clear` :218, `remove` :237, `own_view` :247, `intro_projection` :264, `shown` :280, `report` :311, `waiting` :357, `queue` :375, `decide` :423, `close` :452 |
| F9 | Confirmed | `apps/web/components/listings/ListingWizard.tsx` :19, :245, :815; `core/video.dart` is imported by `data/market/market.dart` and `intro_part.dart` only |

No finding contradicts a decision of Part 2. One sentence of the prompt is only half true: "an app or tab that knows only `url` then shows nothing" holds for the phone (it asks for a string), but a **web tab opened before the release** draws an empty player when the answer has `intro` without `url`. The switch is off through the release, so only a tab older than the release sees it, until its next load.

## Readers

- `video_key`, `video_seconds` of `creator_intro_videos`: only `creator_profiles/intro.py`. The other readers (`market/listings.py`, `market/projections.py`, `api/v1/market*.py`, the deal cards) are about listings.
- `intro_video_key`, `intro_video_seconds`: `intro_projection`, `shown`, `market/models.py` :271.
- `intro.url`: web `IntroCard.tsx`, `MeetCreator.tsx`, `app/(network)/meet.tsx`, `creators/profile/page.tsx` :125 (a React key), `admin/moderation/page.tsx` (`video_url`); phone `market.dart` :258, `intro_part.dart`, `creator_profile_screen.dart` :158, :597.
- `mv.intro.*`: web `IntroCard`, `MeetCreator`, the menu of `creators/profile/page.tsx`; phone `intro_part.dart`, `creator_profile_screen.dart`.
- Used by the upload alone: in `market/video.py` the intro's own limits, the `metadata` refusal and `_has_metadata` (all added by PR #219).

## Decisions

The brief's L1-L11 are final. Working decisions, made where the brief leaves a gap:

- **N-D1 A live stream is said to be live**, also while YouTube's `uploadStatus` is `uploaded`: "try again in a few minutes" would be wrong there.
- **N-D2 What YouTube does not say counts as a no.** Only `processed`, `public` or `unlisted`, and `embeddable: true` pass.
- **N-D3 An old uploaded file with an undecided report** still makes the next video wait (L6), although nothing shows that file any more. Removing deletes such a file too.
- **N-D4 `market/video.py` is again what it was before PR #219**: nothing but the upload used the additions.
- **N-D5 The API holds the words of each refusal**, in both languages (`_REFUSED` in `intro.py`), and the web and the phone show what it says at the field. So a sentence can change without a new app.
- **N-D6 The player is at least 200 px high**, as L4 asks: 16:9 alone would be about 170 px on a phone of 360 px.
- **N-D7 On the phone the words "Watch on YouTube" stand under the photo**, so nobody is surprised that a tap leaves the app. `openLink` now says whether something opened.
- **N-D8 The visible date of the privacy policy** still said 19 December although the text changed on 29 December (PR #219): both say 29 December now.

## Operator actions

- [ ] `TEST_LINK`: the prompt still had the placeholder. An own YouTube video, Unlisted, up to 3 minutes: send its link in chat for N4, step 5 (it is not written here).
- [ ] Type the test accounts' passwords in N4, step 5 (the test creator, then a test shop).
- [ ] Open the test creator's profile once on an iPhone and once on an Android phone.
- [ ] Before the next Android build: Play Console "Data safety", as `docs/launch/PLAY_DATA_SAFETY.md` then says.
- [ ] Have a lawyer read the changed privacy and terms sentences.

## Log

- 2026-12-29 · N0 · Switch off on production (one row, audited, read back). Read main `0a313d4`: F1 to F9, readers, head of the migrations. No code.
- 2026-12-29 · N1 · Migration `a85001` (two columns), `YouTubePublic.embed_problem`, `save_link`, `PUT /market/creator/profile/intro`; the upload routes and what only they used are gone. Tests: `test_creator_intro.py` 45, `test_social_youtube.py` with `test_listing_video.py` 38, today, network access, migrations, foundations, capacity, realtime, launch, admin desk, channels: all passed (2 skipped: PostgreSQL only). Migration up, down, up on SQLite.
- 2026-12-29 · N2 · `YouTubeVideo.tsx`, the creator's card with its field, the shop's block, the public page, the staff section; the upload is out of the intro's screens. Tests: `intro.test.mjs` rewritten, 11 more web files; tsc and eslint clean.
- 2026-12-29 · N3 · `intro_part.dart` with the field, `IntroPoster` for the two places that show it, `core/video.dart` and `sendIntro` removed (nothing else used them). Privacy, Terms (marked for legal review), Play data safety, kill switches. Tests: `intro_video_test.dart` 14, the five other files that touch these screens 120; analyzer clean; web tsc and eslint clean.
- 2026-12-29 · N4, steps 1 to 4 · **Suites**, each once, in CI on `2517224`: backend on SQLite and PostgreSQL, Flutter, web, extension: green. Both web builds. **Walk** on a local stack with a stand-in for YouTube's Data API and YouTube's own player (EN and BN, 1440 and 360, no overflow): seven wrong links refused, each with its sentence; when YouTube does not answer, nothing is saved; a good link shows at once and deletes the old file; change; remove; it plays on the creator's card, the shop's page, the staff page and `/@handle`; three reports hide it; staff keep it, staff remove it, the next one waits. **Release** 12:47 to 12:56 UTC: backup read back, migration (the old build stayed ready), web, merge, API and worker (never unready), public site. Address check 75 of 75; more than 11 minutes without an error line.
- 2026-12-29 · N4, step 5 · Begun: on for the one test creator. In a real browser on production, with the switch off: no intro on the creator's page nor on the shop's. **Not checked yet:** a saved link on production (so also whether the YouTube key works), the player there, the old file leaving the bucket. A test creator has no public page, so `/@handle` with a video was only seen in the walk. The phone screens were tested by widget tests only, on no device.
