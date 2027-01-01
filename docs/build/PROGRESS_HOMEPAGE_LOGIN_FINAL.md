# Homepage, menu, login and sign-up final UI: build ledger

Brief: `docs/build/HOMEPAGE_LOGIN_FINAL_PROMPT.md`, design: `docs/design/homepage-login-final/` (both local files on the operator's machine, see L1) · Base: main `b796bae` · **One branch (`site/homepage-login-final`), one draft PR, one merge, in S7**

## Now

S0 to S7 are built and proven. **Released on 1 January 2027** with everything else that was ready: `docs/build/RELEASE_2027-01-01.md`.

| Phase | What | State | Commit |
| --- | --- | --- | --- |
| S0 | Map, no code | done | "site-final: S0 map" |
| S1 | Prices from one source | done | "site-final: S1 prices from one source" |
| S2 | Menu, footer, language, logged-in button | done | "site-final: S2 menu, footer, language" |
| S3 | Homepage | done | "site-final: S3 homepage" |
| S4 | Fees page | done | "site-final: S4 fees page" |
| S5 | Login, sign-up, code, reset | done | "site-final: S5 login, sign-up, code, reset" |
| S6 | First steps and the phone app | done | "site-final: S6 first steps and the phone app" |
| S7 | Proof, then stop | done, released | "site-final: S7 proof" |

**Migrations:** none planned. **Flags:** none planned; code login has a build switch (L8).

## S0: what the code already has, checked

| Line of the brief | Result |
| --- | --- |
| Homepage parts | Confirmed: `SiteHome.tsx`, `HomeLive.tsx`, `lib/site-home.ts` `calcMonth` (10% buyer discount, 4.3 weeks a month) |
| Static site | Confirmed. The public pages (`*.site.tsx`) exist only in the static build; the app answers `/sign-in`, `/reset-password` and every workspace path, and keeps the legal and support pages too |
| Live price book | Confirmed: version 5, Free 15%, Growth 7%, Pro 5%, no later version waiting. Only `LiveFee`, `LivePayout`, `LiveOffers` and `FeeCalc` read it |
| Login page | Confirmed, 682 lines, all states listed below |
| First steps | Confirmed: `ShopGate`, `ShopForm`, `CreatorStart`, `StudioOnboarding`. The studio asks one thing per `next_step`: handle, topics, channel, districts, terms |
| "The booking step already refuses without a pickup address" (D25) | **Corrected.** No courier reads the shop's pickup address. Pathao and Carrybee need a pickup store chosen on the courier account and refuse without it; RedX takes one but does not need it; Steadfast has none. The shop's own address and phone are used on labels, for the online payment form and for verification. See L9 |
| "The name check asks the API" (D26) | **Corrected.** No such read exists; the name is checked only when it is saved. S6 adds one |
| "Countdown, Magic link" (D17, D28) | `signInWithOtp` is not used anywhere yet; the reset page is reached by a link |

### Every place that prints a price, a percent, a limit or an offer

| Place | Reads today |
| --- | --- |
| `FeeTable`, rows | Live (seller and creator fee) |
| `FeeTable`, one line on a phone's homepage | The build's fee. This is the 10% of bug 1 |
| `FeesPage`: plan table, "from" line, trial line | The build's plans |
| `PlanCalc` on `/fees` | The build's plans |
| `FeesPage`: examples | The build's fee |
| `FeesPage`: free SMS, calls and the bonus; packs | The build's |
| `FeeCalc` | Live |
| `LiveOffers` | Live; an ended offer stays until the live answer |
| `RolePages` `sellFaq`, `SiteHome` `homeFaq`, `feesFaq`, each with its JSON-LD | The build's fee; only the sentence about withdrawals is live, and never in the JSON-LD |
| Page descriptions (`payoutMeta`) | The build's. They are read by search engines from the HTML, so they stay the build's |

Numbers that are not prices: sample orders and bids in `Specimens` (labelled samples), the 10% buyer discount of the calculator.

### Every state of today's login page and its place

| Today | New place |
| --- | --- |
| Log in: Google, Apple (when on), e-mail and password | `Login`, the same order |
| Link "Create account" and back | The line under the form on both |
| `?mode=signup`, `/signup?as=`, `?next=` | Same addresses, `SignUp` |
| Role as two radio buttons | `SignUp`, two cards, first on the page |
| `?expired=1`, and an expired session | `LoginStates`, the note above the form |
| Google or Apple came back with an error | The same note, with the reason |
| Wrong e-mail or password | `LoginStates`, one sentence that never says which part; after three tries the other ways come first |
| Address not confirmed yet | The code step, `Code` |
| Weak password | `SignUp`, the countdown and the sentence under the box |
| Code step: 6 to 10 digits, Bangla digits, paste, resend after 60 seconds, wrong or expired code, too many tries | `Code` |
| "Use another address" | `Code`, "Wrong address? Change it" |
| Reset: ask, sent | `Forgot`, both states |
| New password, only from the link | `NewPassword`; without the link: "This link is used or too old" |
| The role could not be saved | The note on the first page after login with a retry, as today |
| Loading, signed in already | The logo loader, then the landing page |
| Links to terms, privacy and account deletion | Under the form |

## Decisions in this build

- **L1.** The brief and the design folder stay out of the commits, as in the programs before: the repository is public. The ledger holds what was decided.
- **L2.** Base is main. PR #231 (Creator Studio) and #232 (Seller) are open and unreleased; they also change `globals.css`, `lib/i18n.ts`, `lib/session.tsx`, `lib/plans.ts` and `next.config.ts`. This branch keeps its styles in CSS modules and its words in files of its own; whoever is merged later merges main.
- **L3.** No migration, no new table.
- **L4.** Growth has priority support in the live price book too; the design shows it only under Pro. The page shows what the book says.
- **L5.** The API withholds both counts below five, so the live strip (D11) does not show after the release. "Open deals" (D5) needs only one deal, so the API now says `market.open_deals` (additive, test workspaces left out); each deal is public on `/deals` anyway. An older API answers through the count.
- **L6.** The API's `next` price version carries the seller fee, the withdrawal fee and the plans, but not the creator fee, the free credit, the bonus and the packs. S1 adds them to the answer (fields are only added).
- **L7.** Page descriptions for search engines keep the numbers of the build. Everything a visitor can read on the page follows D1.
- **L8.** Code login is behind `NEXT_PUBLIC_EMAIL_CODE_LOGIN` (web) and `--dart-define=EMAIL_CODE_LOGIN=true` (phone), both off.
- **L9.** The booking panel asks once for the pickup address and phone when the shop has none, on the web and on the phone. The API does not start to refuse: phones with an older app would meet an error they cannot solve.

## S1: how prices work now

`lib/site-price.ts` `bookAt(facts, now)` is the one place that says which numbers count: the live answer's when it has whole prices, else the build's, and in both the waiting version from its day on. `components/site/prices.tsx` puts it into a context in the page frame; every component reads `usePrices()` or `<PriceText>`. The clock is looked at once a minute, so a page that stays open over midnight changes too. Free's own fee is the headline fee, so the two cannot disagree. `tests/site-clock.test.mjs` draws `/`, `/bn`, `/fees` and `/bn/fees` from the real components one minute before and after a change, with two books that share no number.

The HTML file itself keeps the numbers of its build until a script runs. After a price change, build and deploy the site once, as the operator action below says.

## S2: the frame

- `components/site/Header.tsx`, `MobileMenu.tsx`, `Footer.tsx` and `nav.tsx` with their own styles in `frame.module.css`; the words are in `lib/site-words.ts`. The new colours are the tokens at the top of `site.module.css`, so every page that keeps its content takes them too.
- Every link from the site to the app goes through `appHref(path, lang, params)`, where the language is a required argument: a new link that forgets it does not compile.
- The app takes `?lang=` once in `lib/session.tsx`, stores it and removes it from the address.
- `eb_kind` is written in `lib/shop.tsx` when `/me` answers and deleted on `SIGNED_OUT` or when no session is found. The site marks the page (`data-member`) in a script before the first paint; both buttons are in the HTML and CSS shows one, so nothing moves.
- "Opening in stages" is now a part of `/sell`, "What our team checks" a part of `/earn`; the menu leads there.
- Differences from the design, on purpose: on a tablet (560 to 1080 px) "Start free" stays in the bar beside the menu button; the phone list shows "Open deals" only while there is one.

## S3: the homepage

- `components/site/SiteHome.tsx` (drawn on the server), `HomeLive.tsx` (switch, parcel, calculator, fee; they read `usePrices()`), `home.module.css`, words in `lib/home-words.ts`. Words for one reader carry `data-for`, the two endings `data-when`; both are in the HTML. Without a script a `<noscript>` style shows both readers and both endings and hides the switches.
- The example parcel (৳1,800, 12%) and its fee are counted with today's price book. Every sentence about who holds the money has a second form for `escrow_live`; it is taken from the live config.
- While a withdrawal costs creators something, the sentences that call it free change too.
- Pictures: `public/site/`, AVIF and JPEG, made from the design folder (293 px wide originals, so the large one is a little soft; real pictures replace them under the same names).
- Removed: `HeroStack`, `HeroStackCards`, `HomeRail`, `ComingNext`, `WorkstationBand`, `Steps`, `Trust`, `Founding`, the fee table's home form, `siteCopy.home2`, `hero.stack` and about 900 lines of styles nothing used.
- Differences from the design, on purpose: no "she" or "her" in the words; all six questions on a phone too; what the offer says comes from the offer itself; the calculator keeps room for two lines so the sliders do not move.

## S4: the fees page

- `FeesPage.tsx`, `FeeNumbers.tsx` (`FeePlans`, `FeeOffers`, `FeeExamples`, `FeeMore`), `fees.module.css`, words in `lib/fee-words.ts`. The slider ends past the border of the dearest plan (`sliderEnd`), so every plan wins somewhere on it with any price book. The change of the cheapest plan is read aloud.
- Under the examples, as today's page had them: what is free without a limit, the monthly bonus, the packs, and a price change that is already decided.
- Offers keep their own names and words from the API; the design's wording is not typed over them.
- Two differences from the design: one line under the plans says that automatic calls and AI work where a shop has them switched on, and the buttons of Growth and Pro carry `next=/workstation`, where a plan is chosen.
- On a phone the examples are two small lists instead of a table that moves sideways, and the button stays at the bottom.
- Removed: `FeeCalc` (one deal), the four explaining cards (their facts are in the questions), the words behind them.

## S5: login, sign-up, code, reset

- `app/sign-in/page.tsx` holds what the steps share and decides where a person lands; each step is a file in `components/login/`. The rules without a screen are in `lib/login.ts`, the words in `lib/login-words.ts`. The step stands in the address (`?mode=`), so the back button goes one step back and the typed address stays.
- **Same answer for everybody.** Sign-up, code and reset show the same screen for a known and an unknown address. Supabase answers a second e-mail within a minute differently for a known address; that difference is not shown either. Only what has nothing to do with the address is told: no internet, too many tries, a weak password, not an address.
- A login with the right password and an unconfirmed address goes straight to the code step with a fresh code.
- After three wrong tries Google, Apple and the code stand above the form. A wrong code empties the box. Without internet the last try runs again by itself when the phone is back online.
- Inside Facebook, Messenger and Instagram the Google button becomes "Open in Chrome" (Android) or a sentence that says how; the address carries the role, the language, `next` and the shop's invite.
- "Change password" in the settings opened a page that only worked with a link from an e-mail. It now offers to send that link.
- `/signup?as=seller&ref=CODE` is new: a shop's invite code is kept on the device and used when the shop is opened (S6). The page does not say whose code it is, because a code alone must not reveal a shop.
- D15: "Log in", "Log out" and "Create account" in every text of the web app and the site. The privacy policy and the terms keep their words; they are legal texts with a date, and "Google Sign-In" is a product name.
- Removed: 104 texts, the styles of the old page.
- Tested against a made-up Supabase and API in a real browser, all states in both languages: a triple click sent one request; `next=//evil.example` ended on the own first page; the role came through e-mail, Google and a failed save with its retry.
- **Turnstile, found while building.** Supabase's CAPTCHA switch asks for a token on every password login too. The phone apps people already have cannot send one and would be locked out. The web is ready for a key, but the switch in Supabase must stay off until a phone app that sends the token has reached everybody. Written down in `docs/email-templates/README.md`.

## S6: first steps and the phone app

**A shop (D25).** Two questions, name and what it sells most; the pickup address and phone are asked once, in the booking panel, of somebody who may change the shop (L9). Nothing is preselected as category: a shop listed under a wrong one is not found.

**A creator (D26).** Four steps in `components/setup/CreatorSetup.tsx`: name and link, topics (3 to 8), channel, viewers and rules. Each is saved at once; the Studio home shows "go on" at the step where somebody stopped. New read `GET /v1/creators/handle?name=` answers `free`, `taken`, `reserved` or `format`, for logged-in people, 60 a minute each. It tells nothing new, every name is public at `ecomsbd.com/@name`. Saving checks again.

**No role yet** (Google on the login page): the two role cards come first.

**An invite.** The code of `/signup?as=seller&ref=` is used when the shop is opened, the creator's when the workspace is made. The phone app has no invite link, so a new creator there can write who invited them.

**Phone app.** The same words (`lib/l10n/login_strings.dart`, made from the web's files), order, sentences and steps. New: role first, "Did you mean", the countdown, one password box with Show, the last way used, three wrong tries, 8-number codes with Bangla digits, "Log out everywhere else". After a new password the phone stays logged in. Google and Apple stay native. About 70 old texts are gone.

**D15 in the API.** E-mails and error messages say "Log in" and "লগ ইন" too.

**Found on the way, fixed**
- Pressing the button before the page's script had loaded sent the form as an address: e-mail and password would have stood in the browser's history. Every form is `method="post"` now, and text typed or filled in early is taken over.
- The two language buttons and some text links were 38 to 43 px high on phones; all are 44 now.
- On the phone app the top line of the login page ran out of the screen at 360 wide with large text.

**Differences from the design, on purpose**
- The last button says "Open my Studio", not "Send for checking": the check also needs a photo and a way to be paid. The Studio's own card sends it.
- The preview shows a letter until there is a photo. The topics are the real twelve, the channels the six the API knows.
- "Log out" stands at the foot: somebody in the wrong account gets out.

**Checked.** Login, sign-up, code, forgotten, new password, shop and all four creator steps at 360, 390 and 412 wide, in both languages, and at 360 with 130% text: nothing moves sideways, no target under 44 px, no box under 16 px. The phone app's pages at 360 wide with 130% text.

## S7: proof

**Suites.** Main had nothing new to merge. Web 752 of 752, types and lint clean. Backend and phone app: one full run each in CI, see the log below. Five billing tests failed on main since 1 January 2027, because their made-up subscription ended that day; the fix is the one from the seller branch.

**Phone Lighthouse** (simulated slow 4G; before = live on 1 January 2027, after = production build on the operator's machine, middle of three)

| Page | Performance | Accessibility | Largest paint | Blocking | Weight |
| --- | --- | --- | --- | --- | --- |
| `/bn` before | 84 | 100 | 3.8 s | 120 ms | 376 KB |
| `/bn` after | 91 | 100 | 3.3 s | 120 ms | 337 KB |
| `/sign-in` before | 77 | 100 | 4.2 s | 370 ms | 537 KB |
| `/sign-in` after | 92 | 100 | 2.7 s | 210 ms | 337 KB |

`/` is at 95 with 272 KB. Single runs move by two or three points either way.

**What made the difference**
- The login pages loaded every text of the whole app, 200 KB. `SessionProvider` now takes the dictionary from the layout that needs it (`say`); a test walks the login pages' imports and fails if it comes back.
- A Bangla page used three Latin font files, now two. An English login page loaded 39 KB for the word "বাংলা" on its button.
- The logo in the bars is 4 KB instead of 14. Legal links on the login pages load when they are pressed.

**Walked on the local stack with the real API**, English and Bangla, 1440, 820 and 360: seller by e-mail to the open shop; a new person through Google, the role question, four creator steps, the Studio; code login with a wrong code first; three wrong passwords; forgotten password to the first page; the Facebook browser; a logged-in visit to the homepage; an old reset link; a creator who opens a shop. All public pages at 360: one `h1`, nothing wider than the screen. Pictures are beside the design in `built/` (local).

**Found in the walk, fixed**
- At 360 wide the button "Open my studio" pushed the menu button out of the bar.
- An error stayed under a box after the right thing had been typed.

**Differences from the design.** They stand under S2, S3, S4 and S6. In addition: the Apple button shows in the Facebook browser (it works there, Google's does not); "Email me a code" shows only after the switch is on.

## Release note (after the operator's yes)

1. Merge PR #233. The API deploys by itself from main. No migration. New: `GET /v1/creators/handle`, `market.open_deals`, four fields in the price answer. An older web or phone app does not notice.
2. Web app: build and deploy (`npm run cf:deploy` in `apps/web`). Check `/sign-in` in both languages, log in, open `/home` and `/studio`.
3. Public site: `npm run site:build`, `npm run site:deploy`. Check `/`, `/bn`, `/fees`. The app goes first: the site's buttons carry `lang` and the role, which the old app ignores.
4. Supabase: paste the Magic link template. Code login stays off until `NEXT_PUBLIC_EMAIL_CODE_LOGIN=true` is set and the app is built again. Code length 8 was set and read back on 22 December 2026; look once more before step 2, the screen accepts only 8.
5. Phone app: with the next store build. The web and the API do not wait for it.

**Back:** `wrangler rollback` of the two workers to the versions noted before the release; the API can stay, its changes only add. Nothing to undo in the database.

**What visitors see:** a new homepage with a switch for sellers and creators, a fees page that says which plan is cheapest, a new bar, phone menu and footer, new pages to log in and sign up, two questions to open a shop, four steps to a Studio. Nobody is logged out.

Open pull requests #231 and #232 also change the Studio home and shared files: whoever is merged later merges main first.

## Blockers

None.

## Operator actions

- [ ] **Today, without waiting for this work:** build and deploy the public site once (`npm run site:build`, `npm run site:deploy` in `apps/web`), so the new fee is everywhere. Check `/fees` afterwards.
- [ ] Supabase, Authentication, Emails: paste `docs/email-templates/magic-link.html` as the Magic link template. Then switch on code login (order in the README there).
- [ ] Supabase, Authentication, Providers, Email: minimum password length 8 and code length 8. The screens say these numbers.
- [ ] Say if the code and the reset link should last one hour. The screens say one hour; they must match the Supabase setting.
- [ ] Turnstile: not now. Supabase's switch would lock out the phone apps in use (S5).
- [ ] Real pictures of creators and products with written permission, when you have them.
- [ ] Which support channel should "Talk to support" open?

## Later, not built

- Login by phone number (D29): each login costs an SMS and needs limits of its own against abuse.

## Log

- 2027-01-01: S7 done and stopped. Suites, walk, Lighthouse, release note.
- 2027-01-01: S6 done. Two questions open a shop, four steps a Studio, the pickup address at the first parcel; the phone app follows.
- 2027-01-01: S5 done. New login, sign-up, code and reset pages; one word for logging in everywhere on the web.
- 2027-01-01: S4 done. The fees page with the slider and the cheapest plan.
- 2027-01-01: S3 done. The new homepage in both languages, for both readers.
- 2027-01-01: S2 done. New bar, phone menu and footer; the language travels; the logged-in button; one more field in the public config.
- 2027-01-01: S1 done. One source for prices, the clock test, four more fields in the API's `next` version.
- 2027-01-01: S0 done. Code, design, open pull requests, `RELEASE_ORDER.md` and the live price book read.
