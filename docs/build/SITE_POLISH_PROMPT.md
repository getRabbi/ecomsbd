# ecomsbd — Site polish: identity, mobile, loading, new homepage, QA (checked live 2026-12-15/16)

Put this file at `docs/build/SITE_POLISH_PROMPT.md`. Put `HomeDesktop.dc.html`, `HomeMobile.dc.html` and
`AppIdentity.dc.html` in `docs/design/network-first/`. They are the approved screens: read them for layout,
copy and behaviour (canvas source; read, do not open in a browser). Sample names and numbers in them are made up.

Ledger: `docs/build/PROGRESS_NETWORK_GLASS.md`, new table "Site polish" S-0…S-7.
These still apply:
- sections 0, 2, 3 and 4 of `NETWORK_GLASS_PROMPT.md`;
- R1–R5;
- L1–L12;
- A1–A16;
- M1–M12.

## What the operator said

- The UX/UI looks cheap. Many things break. The phone hamburger menu does not work. Some things load very late.
- In the seller app, the word under the logo says **Seller**; in the creator app it says **Creator**. The browser
  tab title changes with the app, never "ecomsbd — Seller workstation".
- Redesign the homepage.
- The whole site must work well on phones.
- Check everything like a senior developer, bugs included.

## What was found (live, before #153/#154 were deployed)

1. **The public phone menu is broken (root cause found).**
   - `.headerRow` runs the scroll animation `headerRow` with `transform` (fill `both`). That makes `.headerRow` the
     containing block for the `position: fixed` `.sheet` inside `MobileMenu`.
   - So the sheet is laid out inside the 64 px row: measured 49 px high and 1200 px wide, instead of the full screen.
   - At the same time, `html:has(.mobileNav[open]) { overflow: hidden }` locks the page. The person taps ☰, sees
     almost nothing, and cannot scroll.
2. **The public header shows page content in a strip at its top while scrolling.** The bar scales to 0.875 and the
   row rises 4 px.
3. **Seller Home shows wrong content first.** It first paints an old layout ("Get set up", "Ask for access",
   "Not open yet"), then about 10 s later swaps it for a different Home. "How creators are doing" is an empty
   white box while it loads. The same happens on other pages: blank areas with no skeleton.
4. **Slow first answers:** `/v1/me` 7.5–15 s, the first burst 3–10 s. #153 addresses this.
5. **Wrong app names:**
   - The tab title is "ecomsbd — Seller workstation" everywhere, from the root metadata before any JS runs.
   - Under the logo it says "Network" (seller) and "Creator Studio by ecomsbd" (creator).
6. **The homepage sells mostly what is not live.**
   - It is 10,200 px over 9 sections.
   - 3 of the 4 "ways" and 3 of the 4 pricing models say Early access.
   - The creator door says "Request early access", but anyone can join.
   - "For sellers" appears 4 times.
   - The fees copy contradicts itself ("Free launch" · "Live" · "opening in stages").
   - No real deals, creators or numbers are shown.
7. **Seen before and fixed in #154 (verify on production after deploy):**
   - Studio Home: the money list shows "1. 1Orders on the way ৳0"; the verified text is crushed into a narrow
     column; the shop name wraps beside a full-width Follow button.
   - The search placeholder.
   - The shop switcher groups.
   - The 360 px top bar.
   - The workspace switch bounce.

## Decisions (final)

- **S1 App identity.**
  - The word under the logo is **Seller** in the seller app (today "Network"), **Creator** in the creator app (today
    "Creator Studio by ecomsbd"), and **Workstation** in the Workstation.
  - Colours stay: orange, purple, navy.
  - The Workstation's back button reads "← Seller".
  - Tab title: "<Page> · ecomsbd Seller", "<Page> · ecomsbd Creator", "<Page> · ecomsbd Workstation". BN uses the same
    pattern.
  - Set the title on the server through each route group's `metadata` (title template), so it is right before
    hydration. Keep the client update from #154 for page changes.
  - The root default is "ecomsbd".
  - Rename the app in UI strings only (nav label, "Your apps", the palette, settings). Routes and code names stay.
  - Layout as in `AppIdentity.dc.html`.
- **S2 Phone web, everywhere.**
  - Below 900 px, Seller and Creator get a bottom tab bar with 5 tabs:
    - Seller: Home, Creators, Deals, Messages, More.
    - Creator: Home, Opportunities, My work, Earnings, More.

    The top bar keeps ☰ (the full drawer), search and the avatar. The Workstation keeps its drawer.
  - Fix and test the drawer: it opens and closes by tap, scrim tap, ✕ and Escape, traps focus, and locks the scroll
    only while it is visible. Test with Playwright touch emulation (iPhone 13, Pixel 7).
  - Every page at 360, 390 and 430 px:
    - no horizontal scroll;
    - no clipped text;
    - tap targets of at least 44 px;
    - tables become cards;
    - forms are one column, with the main action in a sticky bottom bar;
    - popovers stay on screen;
    - safe-area insets are respected.
- **S3 Loading that never lies.**
  - Until `/me` and the page's own data have answered, show a skeleton of the real layout, never a different layout,
    old copy or an empty white card.
  - The skeleton has the same boxes as the loaded page (CLS < 0.05).
  - A section that fails shows its own retry, not a page-wide error.
  - Keep #153's quiet GET retry and hover prefetch.
- **S4 New public homepage**, as in `HomeDesktop.dc.html` and `HomeMobile.dc.html`.
  - The role switch "I sell / I create" changes the hero, card, steps, rail and calculator. Remember the choice in
    `?role=` and localStorage. The default is seller.
  - The live strip uses real `/public/site-config` counts. Each count is hidden when it is null (below the
    k-anonymity floor). The founding places come from the founding programme, if it has a limit. The courier names
    come from `couriers`.
  - Three steps, plus the return rule.
  - The rail shows real public deals (creator view) or public creators (seller view). With fewer than 4, show the
    founding programme card instead.
  - A calculator in taka.
  - 4 trust cards.
  - The Workstation band (free).
  - 3 plan cards from `plans`/`fees`, with one launch line.
  - One "Coming next" strip holds every Early access item.
  - FAQ: 6 questions. Two final doors. Footer.
  - The creator CTA is "Join free as a creator" (no early access).
  - Phone:
    - about 6 screens;
    - the start button stays at the bottom while scrolling;
    - the full-height menu works.

    Fix bug 1 by moving the sheet out of the transformed row (a portal to `body`, or drop `transform` from the row
    animation) and by locking the scroll only while the sheet is visible. Fix bug 2.
  - Keep the static prerender and EN + BN.
  - Targets on a mobile 4G profile: Lighthouse performance ≥ 90, accessibility ≥ 95, LCP < 2.5 s, CLS < 0.05.
  - Remove or right-size `content-visibility` placeholders that make the scrollbar jump.
  - The other site pages (For sellers, For creators, Fees, Deals, Explore, legal) get the same header, footer and
    phone menu, and the same honesty rules (no "request early access" for creators).
- **S5 Visual quality ("cheap" look).** One design pass over the seller and creator apps, using the existing tokens:
  - one spacing scale (4/8/12/16/24/32);
  - one type scale;
  - one card style (radius, border, shadow);
  - one button set (primary, secondary, quiet) with the same heights (40 and 48);
  - one empty-state pattern (icon, one line, one action);
  - aligned headers: title, subtitle, actions on the right, wrapping under the title on phones.

  The Deals header buttons above the title and the double "Due now" on Payments are examples. Fix every page, not
  just these.
- **S6 Senior QA sweep.** On production, signed in, gentle: one page every 2 s, and form submits only on is_test
  accounts. Cover every route of Seller, Creator, Workstation and the public site, at 390 and 1440 px, in EN and BN.
  - Automatic checks per page:
    - no horizontal overflow;
    - no text overflow;
    - no console errors;
    - no failed requests;
    - axe-core with no serious or critical issues;
    - tap targets of at least 44 px on phones;
    - no image without `alt`;
    - the tab title matches S1;
    - time until the main content shows.
  - Write `qa-output/QA_REPORT.md` with a screenshot per page and the problems found.
  - Fix every P0 and P1 problem in this run; list the rest in the ledger.

## Phases (one run; do not stop between phases)

- **S-0 Land the open work.**
  - Review #153 and #154, fix CI if red, merge.
  - Release:
    - #153 adds caches and timings; no migration expected.
    - The pre-approved rollback applies.
    - Smoke test, then a 10-minute watch.
    - Report the P1 timings before and after.
- **S-1** Identity (S1). Targeted tests.
- **S-2** Phone web (S2). Playwright tests at 360 and 390 with touch for the drawer and the bottom bar.
- **S-3** Loading (S3). A test that Home never paints the old layout before `/me` answers.
- **S-4** New homepage and site pages (S4). Lighthouse numbers in the ledger.
- **S-5** Visual pass (S5). Before and after shots of 10 key pages.
- **S-6** QA sweep (S6), then the fixes.
- **S-7 Finish:**
  - full suites once;
  - one release (web, site, API if changed);
  - smoke test and a 10-minute watch;
  - report in 12 lines: what changed, the Lighthouse and P1 numbers, QA counts (found, fixed, left), versions,
    anything for the operator.

Credit rules:
- Read narrowly.
- Run targeted tests per phase.
- Take shots only where a phase asks for them.
- After each phase, update the ledger and go on.
- If your context is compacted, re-read the ledger and continue from the Now line.

Production approvals: the same as for L-5 and A-5 (deploys, resuming auto deploy, walks on is_test accounts). Any
other production write, any flag change or any database downgrade needs my OK in chat.

Stop and ask ONLY if:
- the saved test sign-ins are missing;
- a change needs a decision not written here;
- a release rollback happened.

## Prompt (paste once)

```text
Read docs/build/SITE_POLISH_PROMPT.md fully, then sections 0, 2, 3 and 4 of docs/build/NETWORK_GLASS_PROMPT.md. Add a "Site polish" table S-0…S-7 to docs/build/PROGRESS_NETWORK_GLASS.md and do S-0 to S-7 in order in this one run without stopping between phases, merging each phase PR when CI is green, as the file says. Stop only for the three reasons the file lists. At the end report in 12 lines as the file says.
```
