/**
 * V5 Phase M2 in the workstation: contracts, applications, invites, deal chat,
 * links and samples (mirrors `backend/app/api/v1/market_deals.py`).
 *
 * Both personas use these types; the API decides which side the active
 * workspace is on and returns the other side as `counterpart` (a seller sees a
 * creator's name, handle, level, niches and districts; a creator sees the
 * seller's public name). No customer and no payout detail ever reaches here.
 */

import type { CommissionTerms } from './commission.ts';
import { inDigits } from './digits.ts';
import type { StringKey } from './i18n';
import type { Terms } from './market';
import { formatPaisa } from './money.ts';
import { readHundredths, writeHundredths } from './numbers.ts';

/** The public site's origin: links and codes are shared from there (`/go/{code}`). */
export const NETWORK_ORIGIN = 'https://ecomsbd.com';

export interface ListingCard {
  id: string;
  slug: string;
  title_en: string;
  title_bn: string | null;
  display_price_paisa: number;
  status: string;
  deal_mode: 'OPEN' | 'APPROVAL';
  image_urls: string[];
}

export interface Counterpart {
  name?: string;
  handle?: string | null;
  level?: number;
  niches?: string[];
  audience_districts?: string[];
  rating_avg?: string | null;
  reviews?: number;
}

export interface LinkView {
  id: string;
  code: string;
  path: string;
  channel_tag: string | null;
  active: boolean;
}

export type ContractStatus = 'ACTIVE' | 'PAUSED' | 'ENDED';

export interface ContractView {
  id: string;
  listing_id: string;
  listing: Partial<ListingCard>;
  counterpart: Counterpart;
  source: 'OPEN_TAKE' | 'APPLICATION' | 'INVITE' | 'CUSTOM_OFFER';
  status: ContractStatus;
  started_at: string;
  paused_by: 'SELLER' | 'CREATOR' | null;
  pause_reason: string | null;
  ended_at: string | null;
  ended_by: string | null;
  end_reason: string | null;
  version: number;
  terms: Terms;
  terms_origin: 'LISTING' | 'PRIVATE';
  per_delivered_paisa: number;
  pending_terms: Terms | null;
  pending_effective_at: string | null;
  /** What one delivered order will pay under `pending_terms`. */
  pending_per_delivered_paisa?: number | null;
  links: LinkView[];
  promo_code: { code: string; editable: boolean; active: boolean } | null;
  clicks: { total: number; human: number };
  /** Marketplace V2: the creator's own numbers since the deal was taken; shops do not get them here. */
  orders?: number;
  delivered?: number;
  posts?: { id: string; platform: string; url: string; posted_at: string }[];
  thread_id?: string | null;
}

export interface ApplicationView {
  id: string;
  listing: Partial<ListingCard>;
  counterpart: Counterpart;
  note: string | null;
  state: 'PENDING' | 'APPROVED' | 'DECLINED' | 'WITHDRAWN' | 'EXPIRED';
  rule: string | null;
  decline_reason: string | null;
  contract_id: string | null;
  created_at: string;
}

export interface InviteView {
  id: string;
  listing: Partial<ListingCard>;
  counterpart: Counterpart;
  /** The invite's own terms, or while it is open the deal's: what accepting gives. */
  terms: Terms | null;
  per_delivered_paisa?: number | null;
  note: string | null;
  /** No place left now (absent on an older API). */
  deal_full?: boolean;
  state: 'PENDING' | 'ACCEPTED' | 'DECLINED' | 'WITHDRAWN' | 'EXPIRED';
  expires_at: string;
  contract_id: string | null;
}

export interface SampleView {
  id: string;
  listing: Partial<ListingCard>;
  counterpart: Counterpart;
  state: 'PENDING' | 'APPROVED' | 'DECLINED' | 'WITHDRAWN';
  district: string | null;
  note: string | null;
  order_id: string | null;
  order_number: string | null;
  decline_reason: string | null;
  created_at: string;
}

export interface ThreadView {
  id: string;
  listing: Partial<ListingCard>;
  /** V6: what a hire's chat is about (it has no deal). */
  subject?: string | null;
  hire_id?: string | null;
  counterpart: Counterpart;
  contract_id: string | null;
  last_message_at: string | null;
  unread: number;
  last_message: { kind: string; body: string | null; created_at: string } | null;
}

export interface MessageView {
  id: string;
  kind: 'TEXT' | 'OFFER' | 'SYSTEM' | 'ATTACHMENT' | 'SPONSORED';
  body: string | null;
  body_masked: boolean;
  from: 'SELLER' | 'CREATOR' | 'SYSTEM';
  mine: boolean;
  offer_terms: Terms | null;
  offer_state: 'OPEN' | 'ACCEPTED' | 'DECLINED' | 'COUNTERED' | 'SUPERSEDED' | 'WITHDRAWN' | 'EXPIRED' | null;
  attachment_urls: string[];
  /** WP-M6.4: set on SPONSORED messages. */
  sponsorship?: SponsorshipView | null;
  created_at: string;
}

export interface PercentBounds {
  min_bps: number;
  max_bps: number;
}

export interface MessagesPage {
  thread: ThreadView;
  masking: boolean;
  /** WP-M6.3: offer "Suggest replies" (flag on and allowed to send). */
  smart_replies?: boolean;
  /** WP-M6.4: the seller may offer a sponsored post (ESCROW + market.money). */
  sponsored_offers?: boolean;
  /** The marketplace's limits for a percent offer. */
  offer_bounds?: PercentBounds;
  mask_notice: { en: string; bn: string };
  items: MessageView[];
}

// ------------------------------------------------------ sponsored (M6.4) ---

export const SPONSOR_STATES = ['OFFERED', 'FUNDED', 'POST_SUBMITTED', 'DISPUTED', 'RELEASED', 'REFUNDED', 'CLOSED'] as const;
export type SponsorState = (typeof SPONSOR_STATES)[number];

/** `GET /v1/market/sponsorships/{id}`: the seller alone sees the platform fee and the refund. */
export interface SponsorshipView {
  id: string;
  state: SponsorState;
  end_reason: string | null;
  side: 'SELLER' | 'CREATOR';
  contract_id: string | null;
  fee_paisa: number;
  platform_fee_paisa: number | null;
  /** Already off the platform fee; seller only. */
  fee_discount_paisa?: number | null;
  promotion_id?: string | null;
  seller_cost_paisa: number | null;
  tds_paisa: number;
  creator_net_paisa: number;
  reserved_paisa: number;
  released_paisa: number;
  refunded_paisa: number | null;
  brief: string;
  brief_masked: boolean;
  post_due_days: number;
  offer_expires_at: string;
  post_due_at: string | null;
  post: { id: string | null; url: string; platform: string | null } | null;
  review_due_at: string | null;
  change_requests: number;
  change_note: string | null;
}

/** The seller asks for changes at most this often, then approves or disputes. */
export const SPONSOR_MAX_CHANGES = 2;

export const SPONSOR_ACTIONS = ['accept', 'decline', 'withdraw', 'post', 'cancel', 'approve', 'changes'] as const;
export type SponsorAction = (typeof SPONSOR_ACTIONS)[number];

/** What this side may do now (the API refuses everything else). */
export function sponsorActions(view: Pick<SponsorshipView, 'state' | 'side' | 'change_requests'>): SponsorAction[] {
  const seller = view.side === 'SELLER';
  switch (view.state) {
    case 'OFFERED':
      return seller ? ['withdraw'] : ['accept', 'decline'];
    case 'FUNDED':
      return seller ? [] : ['post', 'cancel'];
    case 'POST_SUBMITTED':
      if (!seller) return [];
      return view.change_requests < SPONSOR_MAX_CHANGES ? ['approve', 'changes'] : ['approve'];
    default:
      return [];
  }
}

/** The API path of an action (`changes` is `request-changes`). */
export function sponsorPath(id: string, action: SponsorAction): string {
  return `/market/sponsorships/${id}/${action === 'changes' ? 'request-changes' : action}`;
}

/** A stored post link opens in a new tab even without its scheme. */
export function postHref(url: string): string {
  return /^https?:\/\//i.test(url) ? url : `https://${url}`;
}

export interface FeedItem {
  id: string;
  slug: string;
  title_en: string;
  title_bn: string | null;
  category: string;
  display_price_paisa: number;
  per_delivered_paisa: number;
  image_urls: string[];
  seller_name: string;
  deal_mode: 'OPEN' | 'APPROVAL';
  my_contract_status: ContractStatus | null;
}

export interface Standing {
  listing_id: string;
  deal_mode: 'OPEN' | 'APPROVAL';
  listing_status: string;
  samples_allowed: boolean;
  terms: Terms | null;
  eligibility_problem: 'min_level' | 'districts' | null;
  ready: boolean;
  contract: ContractView | null;
  application: { id: string; state: ApplicationView['state'] } | null;
  invite: { id: string; terms: Terms | null; note: string | null; deal_full?: boolean; expires_at: string } | null;
  sample_request: { id: string; state: SampleView['state'] } | null;
  // Listings (L9, B3): the brief, where buyers order, the creator's requirement checks.
  brief?: { points?: string[]; do?: string | null; dont?: string | null; hashtags?: string[] } | null;
  destination?: string;
  destination_url?: string | null;
  qualify?: { key: 'niches' | 'platforms' | 'min_followers' | 'min_level'; ok: boolean; need: unknown; have: unknown }[];
  hold_days?: number;
  notice_days?: number;
}

// ---------------------------------------------------------------- helpers ---

export function shareLink(code: string): string {
  return `${NETWORK_ORIGIN}/go/${code}`;
}

/** A ready-to-post caption: the product, the link and the code. */
export function shareCaption(title: string, code: string, promo: string | null, locale: 'en' | 'bn'): string {
  const link = shareLink(code);
  if (locale === 'bn') {
    return `${title} — অর্ডার করুন এখানে: ${link}${promo ? ` · কোড: ${promo}` : ''}`;
  }
  return `${title} — order here: ${link}${promo ? ` · Code: ${promo}` : ''}`;
}

export function facebookShare(code: string): string {
  return `https://www.facebook.com/sharer/sharer.php?u=${encodeURIComponent(shareLink(code))}`;
}

export function whatsappShare(text: string): string {
  return `https://wa.me/?text=${encodeURIComponent(text)}`;
}

/** The day new terms reach creators, as everybody in Bangladesh reads it (QA-04). */
export function noticeDay(iso: string, locale: 'en' | 'bn'): string {
  return new Date(iso).toLocaleDateString(locale === 'bn' ? 'bn-BD' : 'en-GB', {
    day: 'numeric',
    month: 'long',
    year: 'numeric',
    timeZone: 'Asia/Dhaka',
  });
}

/** Percent terms exactly ("12%", "12.34%"), fixed as the amount per unit (paisa → taka). */
export function rateLabel(terms: Terms | null | undefined, locale: 'en' | 'bn' = 'en'): string {
  if (!terms) return '—';
  if (terms.basis === 'FIXED') return formatPaisa(terms.fixed_paisa_per_unit ?? 0, { locale });
  return `${inDigits(writeHundredths(terms.rate_bps ?? 0), locale)}%`;
}

/**
 * What an offer brings besides its commission: the listing's own terms, which the API
 * puts into `offer_terms`. Both sides read them on the card before they accept.
 */
export function offerExtras(
  terms: Terms | null | undefined,
  t: (key: StringKey, vars?: Record<string, string | number>) => string,
  locale: 'en' | 'bn' = 'en',
): string[] {
  if (!terms) return [];
  const own = terms as CommissionTerms;
  const pct = (bps: number) => inDigits(writeHundredths(bps), locale);
  const money = (paisa: number) => formatPaisa(paisa, { locale });
  return [
    ...(own.basis === 'FIXED' ? [] : (own.tiers ?? [])).map((tier) =>
      t('deal.inbox.with.tier', { rate: pct(tier.rate_bps), n: inDigits(String(tier.min_delivered_in_month), locale) }),
    ),
    ...(own.customer_discount_bps ? [t('deal.inbox.with.discount', { rate: pct(own.customer_discount_bps) })] : []),
    ...(own.cap_paisa_per_order != null ? [t('deal.inbox.with.cap', { amount: money(own.cap_paisa_per_order) })] : []),
    ...(own.new_customer_bonus_paisa ? [t('deal.inbox.with.bonus', { amount: money(own.new_customer_bonus_paisa) })] : []),
  ];
}

/** An invite's line: the shop, the rate, and what one delivered order pays. */
export function inviteLine(
  invite: Pick<InviteView, 'counterpart' | 'terms' | 'per_delivered_paisa'>,
  t: (key: 'deal.perDelivered', vars: { amount: string }) => string,
  money: (paisa: number) => string,
  locale: 'en' | 'bn' = 'en',
): string {
  return [
    invite.counterpart.name,
    invite.terms ? rateLabel(invite.terms, locale) : null,
    invite.per_delivered_paisa ? t('deal.perDelivered', { amount: money(invite.per_delivered_paisa) }) : null,
  ]
    .filter(Boolean)
    .join(' · ');
}

/** The inbox list's line for a thread's last message, in the words of the open chat. */
export function lastLine(
  last: { kind: string; body: string | null } | null,
  t: (key: StringKey, vars?: Record<string, string | number>) => string,
  locale: 'en' | 'bn' = 'en',
): string | null {
  const body = last?.body ?? null;
  if (!last || !body) return null;
  if (last.kind === 'SYSTEM') {
    return (SYSTEM_MESSAGES as readonly string[]).includes(body) ? t(`deal.inbox.system.${body}` as StringKey) : null;
  }
  const [, basis, amount] = /^OFFER (PERCENT|FIXED) (\d+)$/.exec(body) ?? [];
  if (last.kind === 'OFFER' && basis) {
    const n = Number(amount);
    return t('deal.inbox.offerLabel', {
      rate: rateLabel(basis === 'FIXED' ? { basis, fixed_paisa_per_unit: n } : { basis: 'PERCENT', rate_bps: n }, locale),
    });
  }
  if (last.kind === 'SPONSORED') return t('deal.sponsor.make');
  return body;
}

/** Running, but the shop's deal is not live now: the link's new clicks do not count. */
export function offAir(contract: Pick<ContractView, 'status' | 'listing'>): boolean {
  return contract.status === 'ACTIVE' && Boolean(contract.listing.status) && contract.listing.status !== 'ACTIVE';
}

/** The limits the API uses unless it says otherwise (`offer_bounds`). */
export const PERCENT_BOUNDS: PercentBounds = { min_bps: 500, max_bps: 5_000 };

/**
 * A percent offer as TermsV1 from "12", "12.5", "12,5" or "১২.৫" (QA-06). The whole
 * text must be the number, with at most two decimals and inside the marketplace's
 * limits; anything else is null and is never sent.
 */
export function percentOffer(text: string, bounds: PercentBounds = PERCENT_BOUNDS): Terms | null {
  const bps = readHundredths(text);
  if (bps === null || bps < bounds.min_bps || bps > bounds.max_bps) return null;
  return { basis: 'PERCENT', rate_bps: bps };
}

/** What to tell somebody whose typed percent cannot be sent; null when it can, or is empty. */
export function percentProblem(
  text: string,
  t: (key: StringKey, vars?: Record<string, string | number>) => string,
  locale: 'en' | 'bn',
  bounds: PercentBounds = PERCENT_BOUNDS,
): string | null {
  if (!text.trim() || percentOffer(text, bounds)) return null;
  const pct = (bps: number) => inDigits(writeHundredths(bps), locale);
  return t('deal.percentWrong', { min: pct(bounds.min_bps), max: pct(bounds.max_bps) });
}

/** System messages arrive as codes; the UI words them. */
export const SYSTEM_MESSAGES = [
  'CONTRACT_STARTED',
  'OFFER_ACCEPTED',
  'OFFER_DECLINED',
  'SPONSOR_ACCEPTED',
  'SPONSOR_DECLINED',
  'SPONSOR_WITHDRAWN',
  'SPONSOR_POST_SUBMITTED',
  'SPONSOR_CHANGES_REQUESTED',
  'SPONSOR_APPROVED',
  'SPONSOR_AUTO_APPROVED',
  'SPONSOR_CANCELLED',
  'SPONSOR_POST_MISSED',
] as const;

// ----------------------------------------------------------- earnings (M3) ---

export interface EarningsSummary {
  buckets: Partial<Record<'tracked' | 'pending' | 'on_hold' | 'due' | 'available' | 'paid' | 'void', { count: number; amount_paisa: number }>>;
  open_clawbacks_paisa: number;
  months: { month: string; earned_paisa: number }[];
  next_releases: { commission_id: string; hold_until: string; amount_paisa: number }[];
  /** Received straight from shops for hires, less what was given back. */
  hires_paid?: { count: number; amount_paisa: number };
  settlement_mode: string;
}

export interface CommissionLine {
  id: string;
  state: string;
  net_to_creator_paisa: number;
  estimate: boolean;
  hold_until: string | null;
  void_reason: string | null;
  explain: Record<string, unknown>[];
}

export interface AttributedOrder {
  id: string;
  order_number: string;
  order_created_at: string;
  district: string | null;
  items: { name: string; qty: number }[];
  item_revenue_paisa: number;
  last_consignment_status: string | null;
  method: string;
  commissions: CommissionLine[];
}

export interface ClaimView {
  id: string;
  contract_id: string;
  order_number: string;
  note: string | null;
  state: 'PENDING' | 'APPROVED' | 'DECLINED';
  decline_reason: string | null;
  creator_handle?: string | null;
}

/** Whole days until ``iso`` (0 when it has passed): the hold countdown. */
export function daysUntil(iso: string | null, now: number = Date.now()): number {
  if (!iso) return 0;
  const left = Date.parse(iso) - now;
  return Number.isFinite(left) && left > 0 ? Math.ceil(left / 86_400_000) : 0;
}

/** One step of a commission's "why?" (the engine's ``explain[]``), in words. */
export function explainLine(
  step: Record<string, unknown>,
  t: (key: string, vars?: Record<string, string | number>) => string,
  money: (paisa: number) => string,
): string {
  const n = (key: string) => Number(step[key] ?? 0);
  switch (step.step) {
    case 'line':
      return t('earn.ex.line', { delivered: n('delivered'), of: n('of'), base: money(n('base_paisa')) });
    case 'rate':
      return t('earn.ex.rate', { rate: `${n('rate_bps') / 100}%`, base: money(n('base_paisa')) });
    case 'fixed':
      return t('earn.ex.fixed', { per: money(n('per_unit_paisa')), units: n('units') });
    case 'tier':
      return t('earn.ex.tier', { n: n('delivered_this_month') });
    case 'new_customer_bonus':
      return t('earn.ex.bonus', { amount: money(n('bonus_paisa')) });
    case 'cap':
      return t('earn.ex.cap', { amount: money(n('cap_paisa')) });
    case 'tds':
      return t('earn.ex.tds', { amount: money(n('tds_paisa')) });
    case 'hold':
      return t('earn.ex.hold', { days: n('days') });
    case 'void':
      return t('earn.ex.void');
    default:
      return '';
  }
}

// ---------------------------------------------------------------- strings ---

export const dealsEn = {
  'notif.cat.MARKET': 'Creator deals',
  'deal.feed.title': 'New deals',
  'deal.feed.all': 'All',
  'deal.feed.empty': 'No live deals yet. New ones appear here first.',
  'deal.feed.more': 'Load more',
  'deal.feed.taken': 'Promoting',
  'deal.perDelivered': '{amount} per delivered order',
  'deal.by': 'by {seller}',
  'deal.open': 'Open deal',
  'deal.take': 'Take deal',
  'deal.apply': 'Apply',
  'deal.applyNote': 'A note for the seller (optional)',
  'deal.applied': 'Application sent. The seller decides soon.',
  'deal.confirmTitle': 'Start promoting this deal?',
  'deal.confirmBody': 'You earn {amount} per delivered order. Commission counts only for delivered orders, after a short hold for returns.',
  'deal.confirm': 'Yes, start',
  'deal.cancel': 'Cancel',
  'deal.notEligible.min_level': 'This deal needs a higher creator level.',
  'deal.notEligible.districts': 'This deal is for audiences in other districts.',
  'deal.notReady': 'Finish your creator profile first.',
  'deal.share.title': 'Share and earn',
  'deal.share.link': 'Your link',
  'deal.share.code': 'Your code',
  'deal.share.files': 'Get the photos and video',
  'deal.share.photo': 'Download photo {n}',
  'deal.share.video': 'Download the video',
  'deal.share.noFiles': 'This deal has no photos yet.',
  'deal.share.caption': 'Caption',
  'deal.share.copy': 'Copy',
  'deal.share.copied': 'Copied',
  'deal.share.facebook': 'Share on Facebook',
  'deal.share.whatsapp': 'Share on WhatsApp',
  'deal.sample.title': 'Ask for a free sample',
  'deal.sample.name': 'Your name',
  'deal.sample.phone': 'Phone',
  'deal.sample.address': 'Full address',
  'deal.sample.district': 'District',
  'deal.sample.consent': 'I agree to share my name, phone and address with this seller for the sample.',
  'deal.sample.send': 'Request sample',
  'deal.sample.sent': 'Sample requested. The seller will decide.',
  'deal.sample.state': 'Sample: {state}',
  'deal.message': 'Message the seller',
  'deal.invite.title': 'You are invited',
  'deal.invite.accept': 'Accept invite',
  'deal.invite.decline': 'Decline',
  'deal.invite.full': 'This deal is full. If a place opens, you can accept.',
  'deal.invite.dismiss': 'Dismiss',
  'deal.invite.sent': 'Invite sent to @{handle}',
  'deal.sellerCode': 'Creator’s code',
  'deal.status.ACTIVE': 'Active',
  'deal.status.PAUSED': 'Paused',
  'deal.offAir.CREATOR': 'The shop\'s deal is not live now. New clicks on your link do not count until it is back.',
  'deal.offAir.SELLER': 'This deal is not live now. New clicks on this creator\'s link do not count until it is back.',
  'deal.status.ENDED': 'Ended',
  'deal.state.PENDING': 'Waiting',
  'deal.state.APPROVED': 'Approved',
  'deal.state.DECLINED': 'Declined',
  'deal.state.WITHDRAWN': 'Withdrawn',
  'deal.state.EXPIRED': 'Expired',
  'deal.state.ACCEPTED': 'Accepted',
  'deal.mine.title': 'My deals',
  'deal.mine.empty': 'No deals yet. Take one from your feed.',
  'deal.clicks': '{human} {human|click|clicks}',
  'deal.pause': 'Pause',
  'deal.resume': 'Resume',
  'deal.end': 'End',
  'deal.reason': 'Reason',
  'deal.reasonNeeded': 'Write a short reason first.',
  'deal.pendingTerms': 'New terms ({rate}) start on {date} unless you accept now.',
  'deal.acceptTerms': 'Accept new terms',
  'deal.promoEdit': 'Change code (once)',
  'deal.promoSave': 'Save code',
  'deal.posts': 'Posts',
  'deal.postAdd': 'Add post link',
  'deal.postPlatform': 'Platform',
  'deal.invites': 'Invites',
  'deal.applications': 'Applications',
  'deal.withdraw': 'Withdraw',
  'deal.approve': 'Approve',
  'deal.decline': 'Decline',
  'deal.seller.title': 'Creators on your deals',
  'deal.seller.contracts': 'Contracts',
  'deal.seller.contractsEmpty': 'No creator has started a deal yet.',
  'deal.seller.requests': 'Applications, invites and samples',
  'deal.seller.applicationsEmpty': 'No applications waiting.',
  'deal.seller.inviteTitle': 'Invite a creator',
  'deal.seller.inviteHandle': 'Creator handle (without @)',
  'deal.seller.inviteDeal': 'Deal',
  'deal.seller.inviteRate': 'Private commission % (optional)',
  'deal.seller.inviteNote': 'Note (optional)',
  'deal.seller.inviteSend': 'Send invite',
  'deal.seller.invitesEmpty': 'No invites sent.',
  'deal.seller.samples': 'Sample requests',
  'deal.seller.samplesEmpty': 'No sample requests.',
  'deal.seller.sampleOrder': 'Order {number} created (free sample).',
  'deal.seller.sendSample': 'Send sample',
  'deal.seller.inbox': 'Creator inbox',
  'deal.seller.overview': 'Contracts, applications and chat',
  'deal.inbox.title': 'Inbox',
  'deal.inbox.empty': 'No conversations yet.',
  'deal.inbox.pick': 'Pick a conversation.',
  'deal.inbox.write': 'Write a message',
  'deal.inbox.send': 'Send',
  'deal.percentWrong': 'Write a percent from {min} to {max}, with at most two decimals. For example: 12.5',
  'deal.inbox.offer': 'Offer %',
  'deal.inbox.makeOffer': 'Make offer',
  'deal.inbox.offerLabel': 'Offer: {rate} per delivered order',
  'deal.inbox.offerHint': 'An offer changes only the commission. The other terms stay as on the deal.',
  'deal.inbox.with.tier': '{rate}% after {n} delivered in a month',
  'deal.inbox.with.discount': 'buyers get {rate}% off with the code',
  'deal.inbox.with.cap': 'at most {amount} an order',
  'deal.inbox.with.bonus': '{amount} more for a new customer',
  'deal.inbox.acceptOffer': 'Accept',
  'deal.inbox.declineOffer': 'Decline',
  'deal.inbox.counter': 'Counter',
  'deal.inbox.offerState.ACCEPTED': 'Accepted',
  'deal.inbox.offerState.DECLINED': 'Declined',
  'deal.inbox.offerState.COUNTERED': 'Countered',
  'deal.inbox.offerState.SUPERSEDED': 'Replaced by a newer offer',
  'deal.inbox.offerState.WITHDRAWN': 'Withdrawn',
  'deal.inbox.offerState.EXPIRED': 'Expired',
  'deal.inbox.system.CONTRACT_STARTED': 'The deal started. Links and code are ready.',
  'deal.inbox.system.OFFER_ACCEPTED': 'Offer accepted.',
  'deal.inbox.system.OFFER_DECLINED': 'Offer declined.',
  'deal.inbox.system.SPONSOR_ACCEPTED': 'Sponsored post accepted.',
  'deal.inbox.system.SPONSOR_DECLINED': 'Sponsored offer declined. The money is back in the wallet.',
  'deal.inbox.system.SPONSOR_WITHDRAWN': 'Sponsored offer withdrawn.',
  'deal.inbox.system.SPONSOR_POST_SUBMITTED': 'Post sent for approval.',
  'deal.inbox.system.SPONSOR_CHANGES_REQUESTED': 'Changes asked for the post.',
  'deal.inbox.system.SPONSOR_APPROVED': 'Post approved. The fee is paid.',
  'deal.inbox.system.SPONSOR_AUTO_APPROVED': 'No answer in 3 days: the post was approved and the fee paid.',
  'deal.inbox.system.SPONSOR_CANCELLED': 'The creator gave the post up. The money is back in the wallet.',
  'deal.inbox.system.SPONSOR_POST_MISSED': 'No post by the due date. The money is back in the wallet.',
  'deal.sponsor.make': 'Sponsored post',
  'deal.sponsor.fee': 'Fee (৳)',
  'deal.sponsor.days': 'Days to post',
  'deal.sponsor.brief': 'What the post must show',
  'deal.sponsor.send': 'Offer and reserve',
  'deal.sponsor.hint': 'The creator’s price and the ecomsbd fee leave your wallet for the reserve now. They come back if the creator declines or does not post; they are paid when you approve the post.',
  'deal.sponsor.label': 'Sponsored post: {fee}',
  'deal.sponsor.creatorNet': 'You receive {net}',
  'deal.sponsor.expires': 'Open until {date}',
  'deal.sponsor.due': 'Post by {date}',
  'deal.sponsor.reviewDue': 'Answer by {date}, or the post is approved and paid',
  'deal.sponsor.changeNote': 'Changes asked: {note}',
  'deal.sponsor.viewPost': 'Open the post',
  'deal.sponsor.postUrl': 'Post link',
  'deal.sponsor.note': 'What to change',
  'deal.sponsor.state.OFFERED': 'Waiting for the creator',
  'deal.sponsor.state.FUNDED': 'Accepted · waiting for the post',
  'deal.sponsor.state.POST_SUBMITTED': 'Post sent · waiting for approval',
  'deal.sponsor.state.DISPUTED': 'On hold: dispute',
  'deal.sponsor.state.RELEASED': 'Fee paid',
  'deal.sponsor.state.REFUNDED': 'Ended · fee back to the seller',
  'deal.sponsor.state.CLOSED': 'Offer closed',
  'deal.sponsor.action.accept': 'Accept',
  'deal.sponsor.action.decline': 'Decline',
  'deal.sponsor.action.withdraw': 'Withdraw',
  'deal.sponsor.action.post': 'Send for approval',
  'deal.sponsor.action.cancel': 'Give up',
  'deal.sponsor.action.approve': 'Approve and pay',
  'deal.sponsor.action.changes': 'Ask for changes',
  'deal.inbox.protection': 'Keep deals and payments on ecomsbd: holds, disputes and verified stats only work here.',
  'deal.badge.seeding': 'Creator sample',
  'deal.settings.whatsapp': 'WhatsApp number for orders from creator links',
  'deal.settings.whatsappSet': 'WhatsApp number for orders (saved; type a new one to change it)',
  'deal.settings.messenger': 'Facebook page username for Messenger orders',
  'oc.creatorCode': 'Creator code',
  'oc.creatorFound': 'Counts for {name}',
  'oc.creatorUnknown': 'No live creator code like that',
  'orders.viaCreator': 'Via creator',
  'earn.subtitle': 'What you earned, what is on hold until returns are safe, and what was paid.',
  'earn.bucket.tracked': 'Tracked',
  'earn.bucket.pending': 'Pending',
  'earn.bucket.on_hold': 'On hold',
  'earn.bucket.due': 'Due from seller',
  'earn.bucket.paid': 'Paid',
  'earn.bucketHint.tracked': 'Orders that count for you, not shipped yet',
  'earn.bucketHint.pending': 'On the way to the customer',
  'earn.bucketHint.on_hold': 'Delivered; released after the return hold',
  'earn.bucketHint.due': 'The seller pays you on the weekly statement',
  'earn.bucketHint.paid': 'Settled',
  'earn.estimate': 'estimate',
  'earn.count': '{n} {n|order|orders}',
  'earn.hires': '{n} {n|hire|hires}',
  'earn.clawbacks': '{amount} from returned sales comes off your next money.',
  'earn.nextReleases': 'Next releases',
  'earn.releaseIn': 'released in {n} {n|day|days}',
  'earn.monthly': 'Delivered earnings by month',
  'earn.orders': 'Orders that count for you',
  'earn.ordersEmpty': 'No orders yet. Share your link and code.',
  'earn.why': 'Why?',
  'earn.estimateWhy': 'An estimate: the final amount is counted on delivered items only.',
  'earn.voidWhy': 'No commission: {reason}',
  'earn.state.TRACKED': 'Tracked',
  'earn.state.PENDING': 'Pending',
  'earn.state.EARNED': 'Earned · on hold',
  'earn.state.RELEASABLE': 'Released',
  'earn.state.RELEASED': 'Available',
  'earn.state.STATEMENTED': 'On statement',
  'earn.state.SETTLED': 'Paid',
  'earn.state.PAID_OUT': 'Paid out',
  'earn.state.VOID': 'No commission',
  'earn.method.CODE': 'code',
  'earn.method.LANDING': 'order form',
  'earn.method.REF_LINK': 'Messenger link',
  'earn.method.SELLER_TAG': 'tagged by the shop',
  'earn.method.CLAIM': 'claim',
  'earn.order.title': 'Creator',
  'earn.order.creator': 'Counts for {who} ({method})',
  'earn.order.cost': 'Cost to the shop {amount} (commission + ecomsbd fee)',
  'earn.order.costEstimate': 'Expected cost {amount} if every item is delivered (estimate)',
  'earn.claim.title': 'Claim an order',
  'earn.claim.hint': 'An order from your post that did not count for you? Ask the seller.',
  'earn.claim.number': "Seller's order number",
  'earn.claim.note': 'A note (optional)',
  'earn.claim.send': 'Send claim',
  'earn.claims.title': 'Claims from creators',
  'earn.claims.empty': 'No claims waiting.',
  'earn.ex.line': '{delivered} of {of} delivered: {base}',
  'earn.ex.rate': '{rate} of {base}',
  'earn.ex.fixed': '{per} × {units} delivered',
  'earn.ex.tier': 'Higher rate: {n} delivered this month',
  'earn.ex.bonus': 'New customer bonus {amount}',
  'earn.ex.cap': 'Capped at {amount} per order',
  'earn.ex.tds': 'Tax withheld {amount}',
  'earn.ex.hold': 'Return hold {days} days',
  'earn.ex.void': 'No delivered item of this deal',
};

export type DealsKey = keyof typeof dealsEn;

export const dealsBn: Record<DealsKey, string> = {
  'notif.cat.MARKET': 'ক্রিয়েটর ডিল',
  'deal.feed.title': 'নতুন ডিল',
  'deal.feed.all': 'সব',
  'deal.feed.empty': 'এখনো কোনো চালু ডিল নেই। নতুন ডিল প্রথমে এখানে আসবে।',
  'deal.feed.more': 'আরও দেখুন',
  'deal.feed.taken': 'প্রচার করছেন',
  'deal.perDelivered': 'প্রতি ডেলিভারি হওয়া অর্ডারে {amount}',
  'deal.by': '{seller}',
  'deal.open': 'ডিল দেখুন',
  'deal.take': 'ডিল নিন',
  'deal.apply': 'আবেদন করুন',
  'deal.applyNote': 'বিক্রেতার জন্য একটি নোট (ঐচ্ছিক)',
  'deal.applied': 'আবেদন পাঠানো হয়েছে। বিক্রেতা শীঘ্রই সিদ্ধান্ত নেবেন।',
  'deal.confirmTitle': 'এই ডিলের প্রচার শুরু করবেন?',
  'deal.confirmBody': 'প্রতি ডেলিভারি হওয়া অর্ডারে আপনি পাবেন {amount}। কমিশন শুধু ডেলিভারি হওয়া অর্ডারে, রিটার্নের জন্য অল্প কিছুদিন হোল্ডের পর।',
  'deal.confirm': 'হ্যাঁ, শুরু করুন',
  'deal.cancel': 'বাতিল',
  'deal.notEligible.min_level': 'এই ডিলের জন্য আরও উঁচু ক্রিয়েটর লেভেল লাগবে।',
  'deal.notEligible.districts': 'এই ডিলটি অন্য জেলার দর্শকদের জন্য।',
  'deal.notReady': 'আগে আপনার ক্রিয়েটর প্রোফাইল শেষ করুন।',
  'deal.share.title': 'শেয়ার করুন, আয় করুন',
  'deal.share.link': 'আপনার লিংক',
  'deal.share.code': 'আপনার কোড',
  'deal.share.files': 'ছবি ও ভিডিও নিন',
  'deal.share.photo': 'ছবি {n} ডাউনলোড',
  'deal.share.video': 'ভিডিও ডাউনলোড',
  'deal.share.noFiles': 'এই ডিলে এখনো ছবি নেই।',
  'deal.share.caption': 'ক্যাপশন',
  'deal.share.copy': 'কপি',
  'deal.share.copied': 'কপি হয়েছে',
  'deal.share.facebook': 'ফেসবুকে শেয়ার',
  'deal.share.whatsapp': 'হোয়াটসঅ্যাপে শেয়ার',
  'deal.sample.title': 'ফ্রি স্যাম্পল চান',
  'deal.sample.name': 'আপনার নাম',
  'deal.sample.phone': 'ফোন',
  'deal.sample.address': 'পূর্ণ ঠিকানা',
  'deal.sample.district': 'জেলা',
  'deal.sample.consent': 'স্যাম্পলের জন্য এই বিক্রেতার সাথে আমার নাম, ফোন ও ঠিকানা শেয়ার করতে সম্মতি দিচ্ছি।',
  'deal.sample.send': 'স্যাম্পল চান',
  'deal.sample.sent': 'স্যাম্পল চাওয়া হয়েছে। বিক্রেতা সিদ্ধান্ত নেবেন।',
  'deal.sample.state': 'স্যাম্পল: {state}',
  'deal.message': 'বিক্রেতাকে মেসেজ দিন',
  'deal.invite.title': 'আপনাকে আমন্ত্রণ জানানো হয়েছে',
  'deal.invite.accept': 'আমন্ত্রণ গ্রহণ',
  'deal.invite.decline': 'না',
  'deal.invite.full': 'এই ডিলে আর জায়গা নেই। জায়গা খালি হলে গ্রহণ করতে পারবেন।',
  'deal.invite.dismiss': 'সরিয়ে দিন',
  'deal.invite.sent': '@{handle}-কে আমন্ত্রণ পাঠানো হয়েছে',
  'deal.sellerCode': 'ক্রিয়েটরের কোড',
  'deal.status.ACTIVE': 'চালু',
  'deal.status.PAUSED': 'থামানো',
  'deal.offAir.CREATOR': 'দোকানের এই ডিল এখন চালু নেই। আবার চালু না হওয়া পর্যন্ত আপনার লিংকের নতুন ক্লিক গোনা হবে না।',
  'deal.offAir.SELLER': 'এই ডিল এখন চালু নেই। আবার চালু না হওয়া পর্যন্ত এই ক্রিয়েটরের লিংকের নতুন ক্লিক গোনা হবে না।',
  'deal.status.ENDED': 'শেষ',
  'deal.state.PENDING': 'অপেক্ষায়',
  'deal.state.APPROVED': 'অনুমোদিত',
  'deal.state.DECLINED': 'বাতিল',
  'deal.state.WITHDRAWN': 'ফিরিয়ে নেওয়া',
  'deal.state.EXPIRED': 'মেয়াদ শেষ',
  'deal.state.ACCEPTED': 'গৃহীত',
  'deal.mine.title': 'আমার ডিল',
  'deal.mine.empty': 'এখনো কোনো ডিল নেই। ফিড থেকে একটি ডিল নিন।',
  'deal.clicks': '{human} ক্লিক',
  'deal.pause': 'থামান',
  'deal.resume': 'আবার চালু',
  'deal.end': 'শেষ করুন',
  'deal.reason': 'কারণ',
  'deal.reasonNeeded': 'আগে একটি ছোট কারণ লিখুন।',
  'deal.pendingTerms': 'নতুন শর্ত ({rate}) {date} থেকে চালু হবে, যদি না আপনি এখনই মেনে নেন।',
  'deal.acceptTerms': 'নতুন শর্ত মেনে নিন',
  'deal.promoEdit': 'কোড বদলান (একবার)',
  'deal.promoSave': 'কোড সংরক্ষণ',
  'deal.posts': 'পোস্ট',
  'deal.postAdd': 'পোস্টের লিংক যোগ করুন',
  'deal.postPlatform': 'প্ল্যাটফর্ম',
  'deal.invites': 'আমন্ত্রণ',
  'deal.applications': 'আবেদন',
  'deal.withdraw': 'ফিরিয়ে নিন',
  'deal.approve': 'অনুমোদন',
  'deal.decline': 'বাতিল',
  'deal.seller.title': 'আপনার ডিলের ক্রিয়েটর',
  'deal.seller.contracts': 'চুক্তি',
  'deal.seller.contractsEmpty': 'এখনো কোনো ক্রিয়েটর ডিল শুরু করেননি।',
  'deal.seller.requests': 'আবেদন, আমন্ত্রণ ও স্যাম্পল',
  'deal.seller.applicationsEmpty': 'কোনো আবেদন অপেক্ষায় নেই।',
  'deal.seller.inviteTitle': 'ক্রিয়েটরকে আমন্ত্রণ',
  'deal.seller.inviteHandle': 'ক্রিয়েটরের হ্যান্ডেল (@ ছাড়া)',
  'deal.seller.inviteDeal': 'ডিল',
  'deal.seller.inviteRate': 'বিশেষ কমিশন % (ঐচ্ছিক)',
  'deal.seller.inviteNote': 'নোট (ঐচ্ছিক)',
  'deal.seller.inviteSend': 'আমন্ত্রণ পাঠান',
  'deal.seller.invitesEmpty': 'কোনো আমন্ত্রণ পাঠানো হয়নি।',
  'deal.seller.samples': 'স্যাম্পল অনুরোধ',
  'deal.seller.samplesEmpty': 'কোনো স্যাম্পল অনুরোধ নেই।',
  'deal.seller.sampleOrder': 'অর্ডার {number} তৈরি হয়েছে (ফ্রি স্যাম্পল)।',
  'deal.seller.sendSample': 'স্যাম্পল পাঠান',
  'deal.seller.inbox': 'ক্রিয়েটর ইনবক্স',
  'deal.seller.overview': 'চুক্তি, আবেদন ও চ্যাট',
  'deal.inbox.title': 'ইনবক্স',
  'deal.inbox.empty': 'এখনো কোনো কথোপকথন নেই।',
  'deal.inbox.pick': 'একটি কথোপকথন বেছে নিন।',
  'deal.inbox.write': 'মেসেজ লিখুন',
  'deal.inbox.send': 'পাঠান',
  'deal.percentWrong': '{min} থেকে {max}-এর মধ্যে শতাংশ লিখুন, দশমিকের পর সর্বোচ্চ দুই ঘর। যেমন: ১২.৫',
  'deal.inbox.offer': 'অফার %',
  'deal.inbox.makeOffer': 'অফার দিন',
  'deal.inbox.offerLabel': 'অফার: প্রতি ডেলিভারি হওয়া অর্ডারে {rate}',
  'deal.inbox.offerHint': 'অফারে শুধু কমিশন বদলায়। বাকি শর্ত ডিলে যেমন আছে তেমনই থাকে।',
  'deal.inbox.with.tier': 'মাসে {n}টি ডেলিভারির পর {rate}%',
  'deal.inbox.with.discount': 'কোডে ক্রেতার ছাড় {rate}%',
  'deal.inbox.with.cap': 'অর্ডারপ্রতি সর্বোচ্চ {amount}',
  'deal.inbox.with.bonus': 'নতুন ক্রেতা হলে আরও {amount}',
  'deal.inbox.acceptOffer': 'গ্রহণ',
  'deal.inbox.declineOffer': 'না',
  'deal.inbox.counter': 'পাল্টা অফার',
  'deal.inbox.offerState.ACCEPTED': 'গৃহীত',
  'deal.inbox.offerState.DECLINED': 'বাতিল',
  'deal.inbox.offerState.COUNTERED': 'পাল্টা অফার দেওয়া হয়েছে',
  'deal.inbox.offerState.SUPERSEDED': 'নতুন অফার এসেছে',
  'deal.inbox.offerState.WITHDRAWN': 'তুলে নেওয়া হয়েছে',
  'deal.inbox.offerState.EXPIRED': 'সময় শেষ',
  'deal.inbox.system.CONTRACT_STARTED': 'ডিল শুরু হয়েছে। লিংক ও কোড তৈরি।',
  'deal.inbox.system.OFFER_ACCEPTED': 'অফার গৃহীত হয়েছে।',
  'deal.inbox.system.OFFER_DECLINED': 'অফার বাতিল হয়েছে।',
  'deal.inbox.system.SPONSOR_ACCEPTED': 'স্পন্সরড পোস্ট গ্রহণ করা হয়েছে।',
  'deal.inbox.system.SPONSOR_DECLINED': 'স্পন্সরড অফার নেওয়া হয়নি। টাকা ওয়ালেটে ফিরে এসেছে।',
  'deal.inbox.system.SPONSOR_WITHDRAWN': 'স্পন্সরড অফার তুলে নেওয়া হয়েছে।',
  'deal.inbox.system.SPONSOR_POST_SUBMITTED': 'পোস্ট অনুমোদনের জন্য পাঠানো হয়েছে।',
  'deal.inbox.system.SPONSOR_CHANGES_REQUESTED': 'পোস্টে পরিবর্তন চাওয়া হয়েছে।',
  'deal.inbox.system.SPONSOR_APPROVED': 'পোস্ট অনুমোদিত। ফি দেওয়া হয়েছে।',
  'deal.inbox.system.SPONSOR_AUTO_APPROVED': '৩ দিনে উত্তর আসেনি: পোস্ট অনুমোদিত, ফি দেওয়া হয়েছে।',
  'deal.inbox.system.SPONSOR_CANCELLED': 'ক্রিয়েটর পোস্টটি করবেন না। টাকা ওয়ালেটে ফিরে এসেছে।',
  'deal.inbox.system.SPONSOR_POST_MISSED': 'নির্ধারিত দিনের মধ্যে পোস্ট আসেনি। টাকা ওয়ালেটে ফিরে এসেছে।',
  'deal.sponsor.make': 'স্পন্সরড পোস্ট',
  'deal.sponsor.fee': 'ফি (৳)',
  'deal.sponsor.days': 'পোস্টের দিন',
  'deal.sponsor.brief': 'পোস্টে কী দেখাতে হবে',
  'deal.sponsor.send': 'অফার দিন ও টাকা রিজার্ভ করুন',
  'deal.sponsor.hint': 'ফি ও প্ল্যাটফর্ম ফি এখনই ওয়ালেট থেকে রিজার্ভে যাবে। ক্রিয়েটর না নিলে বা পোস্ট না করলে ফেরত আসবে; পোস্ট অনুমোদন করলে দেওয়া হবে।',
  'deal.sponsor.label': 'স্পন্সরড পোস্ট: {fee}',
  'deal.sponsor.creatorNet': 'আপনি পাবেন {net}',
  'deal.sponsor.expires': '{date} পর্যন্ত খোলা',
  'deal.sponsor.due': '{date}-এর মধ্যে পোস্ট করুন',
  'deal.sponsor.reviewDue': '{date}-এর মধ্যে উত্তর দিন, নইলে পোস্ট অনুমোদিত হয়ে ফি দেওয়া হবে',
  'deal.sponsor.changeNote': 'চাওয়া পরিবর্তন: {note}',
  'deal.sponsor.viewPost': 'পোস্টটি খুলুন',
  'deal.sponsor.postUrl': 'পোস্টের লিংক',
  'deal.sponsor.note': 'কী বদলাতে হবে',
  'deal.sponsor.state.OFFERED': 'ক্রিয়েটরের উত্তরের অপেক্ষায়',
  'deal.sponsor.state.FUNDED': 'গৃহীত · পোস্টের অপেক্ষায়',
  'deal.sponsor.state.POST_SUBMITTED': 'পোস্ট পাঠানো · অনুমোদনের অপেক্ষায়',
  'deal.sponsor.state.DISPUTED': 'অভিযোগের কারণে আটকে আছে',
  'deal.sponsor.state.RELEASED': 'ফি দেওয়া হয়েছে',
  'deal.sponsor.state.REFUNDED': 'শেষ · ফি বিক্রেতার কাছে ফেরত',
  'deal.sponsor.state.CLOSED': 'অফার বন্ধ',
  'deal.sponsor.action.accept': 'গ্রহণ',
  'deal.sponsor.action.decline': 'না',
  'deal.sponsor.action.withdraw': 'তুলে নিন',
  'deal.sponsor.action.post': 'অনুমোদনের জন্য পাঠান',
  'deal.sponsor.action.cancel': 'বাদ দিন',
  'deal.sponsor.action.approve': 'অনুমোদন ও পেমেন্ট',
  'deal.sponsor.action.changes': 'পরিবর্তন চান',
  'deal.inbox.protection': 'ডিল ও পেমেন্ট ecomsbd-তেই রাখুন: হোল্ড, বিরোধ নিষ্পত্তি ও যাচাই করা পরিসংখ্যান শুধু এখানেই কাজ করে।',
  'deal.badge.seeding': 'ক্রিয়েটর স্যাম্পল',
  'deal.settings.whatsapp': 'ক্রিয়েটর লিংক থেকে অর্ডারের হোয়াটসঅ্যাপ নম্বর',
  'deal.settings.whatsappSet': 'অর্ডারের হোয়াটসঅ্যাপ নম্বর (সংরক্ষিত; বদলাতে নতুন নম্বর লিখুন)',
  'deal.settings.messenger': 'মেসেঞ্জার অর্ডারের জন্য ফেসবুক পেজের ইউজারনেম',
  'oc.creatorCode': 'ক্রিয়েটর কোড',
  'oc.creatorFound': '{name}-এর নামে যাবে',
  'oc.creatorUnknown': 'এমন কোনো চালু ক্রিয়েটর কোড নেই',
  'orders.viaCreator': 'ক্রিয়েটরের মাধ্যমে',
  'earn.subtitle': 'কত আয় হলো, রিটার্ন সুরক্ষার জন্য কত হোল্ডে আছে, আর কত পেলেন।',
  'earn.bucket.tracked': 'ট্র্যাক হচ্ছে',
  'earn.bucket.pending': 'পথে',
  'earn.bucket.on_hold': 'হোল্ডে',
  'earn.bucket.due': 'বিক্রেতার কাছে পাওনা',
  'earn.bucket.paid': 'পরিশোধিত',
  'earn.bucketHint.tracked': 'আপনার নামে অর্ডার, এখনো পাঠানো হয়নি',
  'earn.bucketHint.pending': 'গ্রাহকের কাছে যাচ্ছে',
  'earn.bucketHint.on_hold': 'ডেলিভারি হয়েছে; রিটার্ন হোল্ডের পর release',
  'earn.bucketHint.due': 'সাপ্তাহিক স্টেটমেন্টে বিক্রেতা পরিশোধ করবেন',
  'earn.bucketHint.paid': 'পরিশোধ হয়েছে',
  'earn.estimate': 'আনুমানিক',
  'earn.count': '{n}টি অর্ডার',
  'earn.hires': '{n}টি হায়ার',
  'earn.clawbacks': 'ফেরত আসা বিক্রির {amount} আপনার পরের টাকা থেকে কাটা হবে।',
  'earn.nextReleases': 'পরের release',
  'earn.releaseIn': '{n} দিন পর release',
  'earn.monthly': 'মাসভিত্তিক ডেলিভারি আয়',
  'earn.orders': 'আপনার নামে অর্ডার',
  'earn.ordersEmpty': 'এখনো কোনো অর্ডার নেই। লিংক ও কোড শেয়ার করুন।',
  'earn.why': 'কেন?',
  'earn.estimateWhy': 'আনুমানিক: চূড়ান্ত টাকা শুধু ডেলিভারি হওয়া পণ্যে হিসাব হয়।',
  'earn.voidWhy': 'কমিশন নেই: {reason}',
  'earn.state.TRACKED': 'ট্র্যাক হচ্ছে',
  'earn.state.PENDING': 'পথে',
  'earn.state.EARNED': 'আয় · হোল্ডে',
  'earn.state.RELEASABLE': 'release হয়েছে',
  'earn.state.RELEASED': 'তোলা যাবে',
  'earn.state.STATEMENTED': 'স্টেটমেন্টে',
  'earn.state.SETTLED': 'পরিশোধিত',
  'earn.state.PAID_OUT': 'তোলা হয়েছে',
  'earn.state.VOID': 'কমিশন নেই',
  'earn.method.CODE': 'কোড',
  'earn.method.LANDING': 'অর্ডার ফর্ম',
  'earn.method.REF_LINK': 'মেসেঞ্জার লিংক',
  'earn.method.SELLER_TAG': 'শপ ট্যাগ করেছে',
  'earn.method.CLAIM': 'দাবি',
  'earn.order.title': 'ক্রিয়েটর',
  'earn.order.creator': '{who}-এর নামে ({method})',
  'earn.order.cost': 'শপের খরচ {amount} (কমিশন + প্ল্যাটফর্ম ফি)',
  'earn.order.costEstimate': 'সব পণ্য ডেলিভারি হলে আনুমানিক খরচ {amount}',
  'earn.claim.title': 'অর্ডার দাবি করুন',
  'earn.claim.hint': 'আপনার পোস্ট থেকে আসা অর্ডার আপনার নামে আসেনি? বিক্রেতাকে বলুন।',
  'earn.claim.number': 'বিক্রেতার অর্ডার নম্বর',
  'earn.claim.note': 'নোট (ঐচ্ছিক)',
  'earn.claim.send': 'দাবি পাঠান',
  'earn.claims.title': 'ক্রিয়েটরদের দাবি',
  'earn.claims.empty': 'কোনো দাবি অপেক্ষায় নেই।',
  'earn.ex.line': '{of}টির মধ্যে {delivered}টি ডেলিভারি: {base}',
  'earn.ex.rate': '{base}-এর {rate}',
  'earn.ex.fixed': '{per} × {units}টি ডেলিভারি',
  'earn.ex.tier': 'বেশি রেট: এই মাসে {n}টি ডেলিভারি',
  'earn.ex.bonus': 'নতুন গ্রাহক বোনাস {amount}',
  'earn.ex.cap': 'প্রতি অর্ডারে সর্বোচ্চ {amount}',
  'earn.ex.tds': 'কর কর্তন {amount}',
  'earn.ex.hold': 'রিটার্ন হোল্ড {days} দিন',
  'earn.ex.void': 'এই ডিলের কোনো পণ্য ডেলিভারি হয়নি',
};
