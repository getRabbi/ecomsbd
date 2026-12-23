# Routes of the app host (app.ecomsbd.com)

Written by `node --experimental-strip-types scripts/route-audit.mjs --write` (apps/web). Do not edit by hand.
App: network = seller (Network shell), studio = Creator Studio, workstation = the seller Workstation,
shared = opens in the shell you came from, auth/admin/public = no app shell.

| Path | App | Page | Purpose |
| --- | --- | --- | --- |
| `/analytics` | network | `(app)/(seller)/analytics/page.tsx` | A1: Analytics, right under Home in the network nav (never in the Workstation, which keeps `/insights`) |
| `/creators/account` | network | `(app)/(seller)/creators/account/page.tsx` | D4: the Network's Settings |
| `/creators/applications` | network | `(app)/(seller)/creators/applications/page.tsx` | Applications, invites and sample requests (V5 §5.4.4): approve or decline in one tap, invite a creator by handle (optionally at a private… |
| `/creators/campaigns` | network | `(app)/(seller)/creators/campaigns/page.tsx` | V6 WP-H2.5: the shop's hire campaigns (never the SMS campaigns at `/campaigns`) |
| `/creators/campaigns/[id]` | network | `(app)/(seller)/creators/campaigns/[id]/page.tsx` | V6 WP-H2.5: one campaign and its sealed bids (spec §7 "Bids screen"); its results (WP-H3.5) |
| `/creators/campaigns/new` | network | `(app)/(seller)/creators/campaigns/new/page.tsx` | V6 WP-H2.5: the seller's 5-step campaign wizard (spec §7): product → goal → format and platforms → budget and pricing → brief (AI draft),… |
| `/creators/contracts` | network | `(app)/(seller)/creators/contracts/page.tsx` | The seller's contracts with creators (V5 §5.4.5): terms, clicks, posts, pause / end |
| `/creators/deals` | network | `(app)/(seller)/creators/deals/page.tsx` | D10: Deals, one screen |
| `/creators/deals/[id]` | network | `(app)/(seller)/creators/deals/[id]/page.tsx` | L8: the seller's page for one listing (`ListingSeller.dc.html`) |
| `/creators/deals/new` | network | `(app)/(seller)/creators/deals/new/page.tsx` | L1–L7 (`ListingNew.dc.html`): "Post a listing", seven steps |
| `/creators/disputes` | network | `(app)/(seller)/creators/disputes/page.tsx` | Seller disputes (V5 §3.11, WP-M4.5); `?commission=` opens one about that commission |
| `/creators/explore` | network | `(app)/(seller)/creators/explore/page.tsx` | The matched-feed tabs (they need creator deals open; Search and Shortlists do not) |
| `/creators/hire` | network | `(app)/(seller)/creators/hire/page.tsx` | V6 WP-H2.5: "Hire now" from a creator's rate card (`ecomsbd.com/@handle` links here) |
| `/creators/hires` | network | `(app)/(seller)/creators/hires/page.tsx` | V6 WP-H2.5: the shop's hires |
| `/creators/hires/[id]` | network | `(app)/(seller)/creators/hires/[id]/page.tsx` | V6 WP-H2.5: one hire (the API answers with this side's view) |
| `/creators/inbox` | network | `(app)/(seller)/creators/inbox/page.tsx` | The seller's chats with creators (V5 §5.4) |
| `/creators/money` | network | `(app)/(seller)/creators/money/page.tsx` | Payments (D8, R2 F4): network money only, in four tabs |
| `/creators/overlays` | network | `(app)/(seller)/creators/overlays/page.tsx` | V6 WP-H3.2: Overlay Studio for a hire (`?hire=`) or a creator's deal (`?contract=`) |
| `/creators/profile` | network | `(app)/(seller)/creators/profile/page.tsx` | A creator profile as a seller sees it |
| `/creators/reviews` | network | `(app)/(seller)/creators/reviews/page.tsx` | Seller "Reviews & badges" (V5 §5.4 item 8, WP-M6.1): the shop's badges and what each needs, deals to review, reviews from creators and th… |
| `/creators/settings` | network | `(app)/(seller)/creators/settings/page.tsx` | Network settings (§5.4.9): the shop's opt-in public page, and where a creator's link sends shoppers (WP-M2.3: WhatsApp number, Messenger … |
| `/creators/shop-profile` | network | `(app)/(seller)/creators/shop-profile/page.tsx` | Network-first P5: Shop profile, what creators see of the shop (Brands list and brand page): logo, cover, name, about in English and Bangl… |
| `/home` | network | `(app)/(seller)/home/page.tsx` |  |
| `/studio` | studio | `(app)/(studio)/studio/page.tsx` | The creator Studio's home (V5 §5.3) |
| `/studio/brands` | studio | `(app)/(studio)/studio/brands/page.tsx` | Brands (seller shop profiles) a creator can browse |
| `/studio/channels` | studio | `(app)/(studio)/studio/channels/page.tsx` | V6 WP-H1.3: the creator's channels, connections and portfolio (spec §3.1) |
| `/studio/deals` | studio | `(app)/(studio)/studio/deals/page.tsx` | "My deals" (V5 §5.3.6): invites waiting for an answer, applications, then every contract with its clicks, code, links and posts |
| `/studio/deals/[slug]` | studio | `(app)/(studio)/studio/deals/[slug]/page.tsx` | L9 (Q-1 item 6): the shop's review average, only from 5 reviews |
| `/studio/disputes` | studio | `(app)/(studio)/studio/disputes/page.tsx` | Creator disputes (V5 §3.11, WP-M4.5); `?commission=` opens one about that commission |
| `/studio/earnings` | studio | `(app)/(studio)/studio/earnings/page.tsx` | Creator earnings (V5 §5.3.7, WP-M3.5): every amount says its state — estimate, pending, on hold until a date, due from the seller (DIRECT… |
| `/studio/hires` | studio | `(app)/(studio)/studio/hires/page.tsx` | V6 WP-H2.5: the creator's hires ("My hires", spec §7) |
| `/studio/hires/[id]` | studio | `(app)/(studio)/studio/hires/[id]/page.tsx` | V6 WP-H2.5: one hire (the API answers with this side's view) |
| `/studio/inbox` | studio | `(app)/(studio)/studio/inbox/page.tsx` | The creator's deal chats (V5 §5.3.8) |
| `/studio/level` | studio | `(app)/(studio)/studio/level/page.tsx` | Studio "Level & reviews" (V5 §5.3 item 10, WP-M6.1): level and what it unlocks, reviews to write, reviews received and written, the leade… |
| `/studio/open-shop` | studio | `(app)/(studio)/studio/open-shop/page.tsx` | WP "Two personas" (B1): "Open a shop" from a creator's avatar menu |
| `/studio/opportunities` | studio | `(app)/(studio)/studio/opportunities/page.tsx` | D11, Analytics M1: Opportunities opens on the feed (For you · Following · New · Paid work · Saved) |
| `/studio/opportunities/[id]` | studio | `(app)/(studio)/studio/opportunities/[id]/page.tsx` | V6 WP-H2.5: a brief, the bid sheet (or the application) and my bids on it |
| `/studio/overlays` | studio | `(app)/(studio)/studio/overlays/page.tsx` | V6 WP-H3.2: Overlay Studio for a hire (`?hire=`) or a creator's deal (`?contract=`) |
| `/studio/profile` | studio | `(app)/(studio)/studio/profile/page.tsx` | The creator's profile and channels (§5.3.9) |
| `/studio/rate-card` | studio | `(app)/(studio)/studio/rate-card/page.tsx` | V6 WP-H1.3: rate card, availability and media kit in the Studio (spec §3.1) |
| `/studio/settings` | studio | `(app)/(studio)/studio/settings/page.tsx` | D5: the Creator Studio's Settings |
| `/studio/work` | studio | `(app)/(studio)/studio/work/page.tsx` | WP "Two personas" (B1): My work, the creator's deals (V5 commission contracts and invitations) and hires (V6 paid work) in one place; eac… |
| `/automation` | workstation | `(app)/(workstation)/automation/page.tsx` | Automation rules |
| `/automation/[id]` | workstation | `(app)/(workstation)/automation/[id]/page.tsx` | One automation rule |
| `/automation/new` | workstation | `(app)/(workstation)/automation/new/page.tsx` | New automation rule |
| `/campaigns` | workstation | `(app)/(workstation)/campaigns/page.tsx` | SMS campaigns to customers |
| `/campaigns/[id]` | workstation | `(app)/(workstation)/campaigns/[id]/page.tsx` | One SMS campaign |
| `/campaigns/new` | workstation | `(app)/(workstation)/campaigns/new/page.tsx` | New SMS campaign |
| `/couriers` | workstation | `(app)/(workstation)/couriers/page.tsx` | Couriers — connect, manage and compare Steadfast, Pathao and RedX |
| `/customers` | workstation | `(app)/(workstation)/customers/page.tsx` | Customers (CRM) |
| `/customers/[id]` | workstation | `(app)/(workstation)/customers/[id]/page.tsx` | One customer |
| `/dashboard` | workstation | `(app)/(workstation)/dashboard/page.tsx` | Where each backend alert kind is worked on, on the desktop |
| `/developers` | workstation | `(app)/(workstation)/developers/page.tsx` | Developer portal (V3.8): owner only; the API enforces it |
| `/expenses` | workstation | `(app)/(workstation)/expenses/page.tsx` | Expenses — what the shop spent, and how much of it reached profit |
| `/forecasting` | workstation | `(app)/(workstation)/forecasting/page.tsx` | Stock forecasting |
| `/forecasting/accuracy` | workstation | `(app)/(workstation)/forecasting/accuracy/page.tsx` | Forecast accuracy |
| `/forecasting/cash` | workstation | `(app)/(workstation)/forecasting/cash/page.tsx` | Cash forecast |
| `/forecasting/item` | workstation | `(app)/(workstation)/forecasting/item/page.tsx` | Forecast for one item |
| `/imports` | workstation | `(app)/(workstation)/imports/page.tsx` | Imports |
| `/inbox` | workstation | `(app)/(workstation)/inbox/page.tsx` | Inbox — where orders arrive as text |
| `/insights` | workstation | `(app)/(workstation)/insights/page.tsx` | Sales and delivery insights |
| `/integrations` | workstation | `(app)/(workstation)/integrations/page.tsx` | The one place a seller connects, checks and fixes every order source |
| `/integrations/[id]` | workstation | `(app)/(workstation)/integrations/[id]/page.tsx` | One connection |
| `/messaging` | workstation | `(app)/(workstation)/messaging/page.tsx` | Customer messaging (SMS) |
| `/money` | workstation | `(app)/(workstation)/money/page.tsx` | Money |
| `/money/payouts` | workstation | `(app)/(workstation)/money/payouts/page.tsx` | Courier payouts: statement import, manual entry, and line-by-line matching |
| `/money/receivables` | workstation | `(app)/(workstation)/money/receivables/page.tsx` | COD receivables on their own page — the same table the Money overview links into |
| `/network` | workstation | `(app)/(workstation)/network/page.tsx` | Network intelligence (V3.7): anonymous cohorts next to the shop's own facts |
| `/order-sources` | workstation | `(app)/(workstation)/order-sources/page.tsx` | Order sources — orders pushed in from the seller's own website or system |
| `/orders` | workstation | `(app)/(workstation)/orders/page.tsx` | Orders — the desktop table this workspace exists for |
| `/procurement` | workstation | `(app)/(workstation)/procurement/page.tsx` | Purchase orders |
| `/procurement/[id]` | workstation | `(app)/(workstation)/procurement/[id]/page.tsx` | One purchase order |
| `/procurement/new` | workstation | `(app)/(workstation)/procurement/new/page.tsx` | New purchase order |
| `/procurement/payables` | workstation | `(app)/(workstation)/procurement/payables/page.tsx` | Money owed to suppliers |
| `/procurement/stock` | workstation | `(app)/(workstation)/procurement/stock/page.tsx` | Stock received |
| `/procurement/suppliers` | workstation | `(app)/(workstation)/procurement/suppliers/page.tsx` | Suppliers |
| `/products` | workstation | `(app)/(workstation)/products/page.tsx` | Products and inventory |
| `/quick-order` | workstation | `(app)/(workstation)/quick-order/page.tsx` | Quick order (V4 Phase 5): where the browser extension sends the seller after a capture, as `/quick-order?draft=<id>` |
| `/reconciliation` | workstation | `(app)/(workstation)/reconciliation/page.tsx` | COD reconciliation |
| `/returns` | workstation | `(app)/(workstation)/returns/page.tsx` | The server's counts |
| `/settings` | workstation | `(app)/(workstation)/settings/page.tsx` | Settings |
| `/settings/autopilot` | workstation | `(app)/(workstation)/settings/autopilot/page.tsx` | Settings → Autopilot (V4 Phase 4), against `/v1/autopilot` |
| `/settings/delivery` | workstation | `(app)/(workstation)/settings/delivery/page.tsx` | Settings → Delivery rules (V4 WP0.4), against `GET/PATCH /v1/shop/delivery-rules` |
| `/settings/extension` | workstation | `(app)/(workstation)/settings/extension/page.tsx` | Settings → Browser extension (V4 Phase 5) |
| `/settings/features` | workstation | `(app)/(workstation)/settings/features/page.tsx` | Settings → Features (launch run 19), against `GET/PATCH /v1/shop/switches` |
| `/settings/risk-provider` | workstation | `(app)/(workstation)/settings/risk-provider/page.tsx` | Settings → Risk provider (V3.7) |
| `/settings/sms` | workstation | `(app)/(workstation)/settings/sms/page.tsx` | Settings → SMS (launch run 14) |
| `/settings/voice` | workstation | `(app)/(workstation)/settings/voice/page.tsx` | Settings → Confirmation call voice (V4 WP3.3), against `/v1/voice/intro` |
| `/feedback` | shared | `(app)/(shared)/feedback/page.tsx` | "Feedback pathan" (launch run 19): any member sends the team a note and an optional screenshot (`POST /v1/feedback`) |
| `/notifications` | shared | `(app)/(shared)/notifications/page.tsx` | The notification centre |
| `/plans` | shared | `(app)/(shared)/plans/page.tsx` | Old address: opens /workstation |
| `/pricing` | shared | `(app)/(shared)/pricing/page.tsx` | Old address: opens /workstation |
| `/subscription` | shared | `(app)/(shared)/subscription/page.tsx` | Old address: opens /workstation |
| `/team` | shared | `(app)/(shared)/team/page.tsx` | Roles a member can be given |
| `/upgrade` | shared | `(app)/(shared)/upgrade/page.tsx` | Old address: opens /workstation |
| `/workstation` | shared | `(app)/(shared)/workstation/page.tsx` | Days before a change that costs more may start (the Pricing Book's notice rule) |
| `/reset-password` | auth | `reset-password/page.tsx` | Where a password-reset email lands |
| `/sign-in` | auth | `sign-in/page.tsx` |  |
| `/admin` | admin | `admin/page.tsx` | Staff: goes to the first page the role may see |
| `/admin/access-requests` | admin | `admin/access-requests/page.tsx` | Staff queue: network access requests |
| `/admin/audit` | admin | `admin/audit/page.tsx` |  |
| `/admin/commissions` | admin | `admin/commissions/page.tsx` |  |
| `/admin/coupons` | admin | `admin/coupons/page.tsx` | Staff: codes, and SMS or calls for a shop |
| `/admin/couriers` | admin | `admin/couriers/page.tsx` |  |
| `/admin/disputes` | admin | `admin/disputes/page.tsx` |  |
| `/admin/disputes/one` | admin | `admin/disputes/one/page.tsx` |  |
| `/admin/early-access` | admin | `admin/early-access/page.tsx` | Staff: early access switches |
| `/admin/feedback` | admin | `admin/feedback/page.tsx` | What sellers and creators sent with "Send feedback" in the app or on the web |
| `/admin/flags` | admin | `admin/flags/page.tsx` | Staff: feature flags |
| `/admin/hire-disputes` | admin | `admin/hire-disputes/page.tsx` |  |
| `/admin/intake` | admin | `admin/intake/page.tsx` |  |
| `/admin/jobs` | admin | `admin/jobs/page.tsx` | Staff: failed background jobs and billing messages |
| `/admin/market-money` | admin | `admin/market-money/page.tsx` |  |
| `/admin/matching` | admin | `admin/matching/page.tsx` |  |
| `/admin/moderation` | admin | `admin/moderation/page.tsx` |  |
| `/admin/numbers` | admin | `admin/numbers/page.tsx` |  |
| `/admin/payments` | admin | `admin/payments/page.tsx` | Staff: TrxID payments to check, and the numbers sellers pay to |
| `/admin/people` | admin | `admin/people/page.tsx` | Staff: who may open the panel, and as what |
| `/admin/pricing` | admin | `admin/pricing/page.tsx` | Staff: the Pricing Book |
| `/admin/promotions` | admin | `admin/promotions/page.tsx` | Staff: promotions |
| `/admin/promotions/[id]` | admin | `admin/promotions/[id]/page.tsx` | Staff: one promotion and its numbers |
| `/admin/promotions/review` | admin | `admin/promotions/review/page.tsx` | Staff: offers held for a check |
| `/admin/providers` | admin | `admin/providers/page.tsx` |  |
| `/admin/referrals` | admin | `admin/referrals/page.tsx` |  |
| `/admin/repairs` | admin | `admin/repairs/page.tsx` |  |
| `/admin/shops` | admin | `admin/shops/page.tsx` |  |
| `/admin/shops/one` | admin | `admin/shops/one/page.tsx` |  |
| `/admin/subscriptions` | admin | `admin/subscriptions/page.tsx` |  |
| `/admin/support` | admin | `admin/support/page.tsx` | Staff: support cases |
| `/admin/support/one` | admin | `admin/support/one/page.tsx` |  |
| `/admin/view-flags` | admin | `admin/view-flags/page.tsx` |  |
| `/` | public | `page.tsx` | The entry point decides where a visitor belongs, and nothing else |
| `/account-deletion` | public | `account-deletion/page.tsx` | How to delete an account (public) |
| `/account-deletion/bn` | public | `account-deletion/bn/page.tsx` | How to delete an account (public, Bangla) |
| `/bn/u/[handle]/media-kit` | public | `(network)/bn/u/[handle]/media-kit/page.tsx` | A creator media kit (public, Bangla) |
| `/c/[token]` | public | `c/[token]/page.tsx` | Where the customer's SMS link lands (V4 WP2.3) |
| `/ecomsbd-support` | public | `ecomsbd-support/page.tsx` |  |
| `/ecomsbd-support/bn` | public | `ecomsbd-support/bn/page.tsx` |  |
| `/ecomsbd/whatsapp-connect` | public | `ecomsbd/whatsapp-connect/page.tsx` | WhatsApp connect landing |
| `/go/[code]` | public | `go/[code]/route.ts` | `ecomsbd.com/go/{code}` (V5 WP-M2.3, spec §5.2): one signed API call, then a 302 to the seller's destination (order form, WhatsApp or Mes… |
| `/o/[slug]/order` | public | `(network)/o/[slug]/order/route.ts` | Route handler |
| `/privacy-policy` | public | `privacy-policy/page.tsx` | Privacy policy |
| `/privacy-policy/bn` | public | `privacy-policy/bn/page.tsx` | Privacy policy (Bangla) |
| `/terms` | public | `terms/page.tsx` | Terms |
| `/terms/bn` | public | `terms/bn/page.tsx` | Terms (Bangla) |
| `/u/[handle]/media-kit` | public | `(network)/u/[handle]/media-kit/page.tsx` | A creator media kit (public) |

## Redirects (next.config.ts, before the file system)

| From | To |
| --- | --- |
| `/sell` | `https://ecomsbd.com/sell` (app host) |
| `/fees` | `https://ecomsbd.com/fees` (app host) |
| `/how-it-works` | `https://ecomsbd.com/how-it-works` (app host) |
| `/explore` | `https://ecomsbd.com/explore` (app host) |
| `/earn` | `https://ecomsbd.com/earn` (app host) |
| `/deals` | `https://ecomsbd.com/deals` (app host) |
| `/deals/:slug` | `https://ecomsbd.com/deals/:slug` (app host) |
| `/shop/:slug` | `https://ecomsbd.com/shop/:slug` (app host) |
| `/o/:slug` | `https://ecomsbd.com/o/:slug` (app host) |
| `/bn/sell` | `https://ecomsbd.com/bn/sell` (app host) |
| `/bn/fees` | `https://ecomsbd.com/bn/fees` (app host) |
| `/bn/how-it-works` | `https://ecomsbd.com/bn/how-it-works` (app host) |
| `/bn/explore` | `https://ecomsbd.com/bn/explore` (app host) |
| `/bn/earn` | `https://ecomsbd.com/bn/earn` (app host) |
| `/bn/deals` | `https://ecomsbd.com/bn/deals` (app host) |
| `/bn/deals/:slug` | `https://ecomsbd.com/bn/deals/:slug` (app host) |
| `/bn/shop/:slug` | `https://ecomsbd.com/bn/shop/:slug` (app host) |
| `/bn/o/:slug` | `https://ecomsbd.com/bn/o/:slug` (app host) |
| `/ecomsbd` | `https://ecomsbd.com/` (app host) |
| `/ecomsbd/bn` | `https://ecomsbd.com/bn` (app host) |
| `/u/:handle` | `https://ecomsbd.com/@:handle` (app host) |
| `/bn/u/:handle` | `https://ecomsbd.com/bn/@:handle` (app host) |
| `/signup` | `/sign-in?mode=signup` |
| `/creators` | `/creators/explore` |
| `/creators/discover` | `/creators/explore` |
