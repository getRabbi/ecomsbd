import type { Offer } from './fees.ts';
import type { HireTerms } from './channel.ts';
import { swarmProblems, swarmShape, type SlotView, type SwarmMoney, type SwarmView } from './hire-growth.ts';
import type { FIT_CHIPS, PredictionView, ValueView } from './hire-intel.ts';
import { placementLine, readPlacement } from './placements.ts';

/**
 * V6 WP-H2.5: campaigns, bids and hires on the web (spec §7). Types mirror
 * `/v1/hire/campaigns`, `/v1/opportunities` and `/v1/hires`; the rules here are
 * pure so the node tests can hold them. The SMS campaigns of V3.3 own
 * `(app)/campaigns`: everything here lives under `/creators` and `/studio`.
 */

export const OBJECTIVES = ['AWARENESS', 'TRAFFIC', 'SALES'] as const;
export type Objective = (typeof OBJECTIVES)[number];
export const SETTLE_DAYS = [7, 14, 30] as const;
export const WIZARD_STEPS = ['product', 'objective', 'formats', 'budget', 'brief'] as const;

/** `HireState` in `backend/app/hires/models.py`, in lifecycle order. */
export const HIRE_STATES = [
  'OFFERED', 'ACCEPTED', 'FUNDED', 'CONFIRMED', 'IN_PROGRESS', 'DRAFT_SUBMITTED', 'REVISION_REQUESTED',
  'DRAFT_APPROVED', 'PUBLISHED', 'MEASURING', 'SETTLED', 'DECLINED', 'EXPIRED', 'CANCELLED', 'DISPUTED',
  'RESOLVED',
] as const;
export type HireState = (typeof HIRE_STATES)[number];
/** Either side may still cancel with everything returned (spec §2.6). */
export const BEFORE_DRAFT: readonly string[] = ['ACCEPTED', 'FUNDED', 'CONFIRMED', 'IN_PROGRESS'];
export const OPEN_BIDS: readonly string[] = ['SUBMITTED', 'SHORTLISTED', 'COUNTERED'];

export interface CampaignView {
  id: string;
  title: string;
  state: string;
  accepting: boolean;
  /** H4: a swarm's slots and where its money is. */
  swarm?: SwarmMoney | null;
  objective: Objective;
  visibility: 'PUBLIC' | 'INVITE_ONLY';
  pricing_mode: 'FIXED' | 'BIDDING' | 'SWARM';
  budget_paisa: number;
  per_creator_max_paisa: number;
  apply_until: string;
  published_at: string | null;
  rejected_reason: string | null;
  brief?: Record<string, unknown>;
  items?: { id: string; format: string; platforms: string[] }[];
}

/** `GET /hire/campaigns/hiring`: whether this shop may hire for paid work now. */
export interface HiringState {
  /** A `hire.w.problem.*` key, or null when it may. */
  problem: string | null;
  /** When the problem ends by itself (a new shop). */
  hire_from: string | null;
}

/** Commission only: the shop pays nothing up front, so no hiring limit applies. */
export function commissionOnly(models: readonly unknown[]): boolean {
  return models.length > 0 && models.every((model) => model === 'CPA');
}

export interface CampaignTemplate {
  key: string;
  name_en: string;
  name_bn: string;
  objective: Objective;
  formats: string[];
  platforms: string[];
  pricing_models: string[];
  key_messages_en: string[];
  key_messages_bn: string[];
}

export interface BidView {
  id: string;
  campaign_id: string;
  item_id: string;
  kind: 'APPLICATION' | 'BID';
  format: string;
  platform: string | null;
  terms: HireTerms;
  funding_paisa: number;
  delivery_date: string;
  revisions: number;
  pitch: string;
  samples: string[];
  state: string;
  can_edit: boolean;
  agreed_at: string | null;
  decline_reason: string | null;
  hire_id: string | null;
  counter: { terms: HireTerms; message: string | null; expires_at: string } | null;
  creator?: {
    handle: string | null;
    display_name: string | null;
    level: number | null;
    rating: string | null;
    rating_avg?: string | null;
    reviews?: number;
    median_views: number | null;
    verified: boolean;
  };
  /** H5: P10–P90 of the placement for this platform and format; `null` without verified videos. */
  prediction?: PredictionView | null;
  /** H5: the Value Score of an open bid; `null` when it cannot be ranked. */
  value?: ValueView | null;
}

export interface OpportunityView {
  id: string;
  state: string;
  accepting: boolean;
  published_at: string | null;
  brief: Record<string, unknown> & { title?: string; timeline?: Record<string, string>; items?: { format: string; platforms: string[] }[] };
  reasons: string[];
  bids: string;
  invited: boolean;
  /** H5: why this brief suits the creator, and whether they bid already (the feed only). */
  fit?: (typeof FIT_CHIPS)[number][];
  answered?: boolean;
  items?: { id: string; format: string; platforms: string[] }[];
  my_bids?: BidView[];
  /** H4: a swarm's slots, and the creator's own place in it. */
  swarm?: SwarmView | null;
  my_slot?: SlotView | null;
}

/** What a brief asks for first. The list has it in the brief, one campaign's page also beside it. */
export function firstAsked(item: Pick<OpportunityView, 'brief' | 'items'>): { format: string; platform: string | null } | null {
  const first = item.brief.items?.[0] ?? item.items?.[0];
  return first ? { format: first.format, platform: first.platforms?.[0] ?? null } : null;
}

export interface MilestoneView {
  id: string;
  kind: 'ADVANCE' | 'FINAL' | 'RETURN';
  amount_paisa: number;
  state: 'DUE' | 'MARKED' | 'CONFIRMED' | 'VOID';
  due_at: string;
  /** How it was sent and the TrxID (`paidRef`), for the payee to check. */
  trx_ref: string | null;
  /** The payee said it had not arrived. */
  refused_at?: string | null;
  i_pay: boolean;
}

export interface HireView {
  id: string;
  state: HireState;
  source: string;
  campaign_id: string | null;
  /** H4: REQUESTED → ALLOWED | REFUSED. */
  result_card?: string | null;
  title: string;
  format: string;
  platform: string | null;
  brief: Record<string, unknown>;
  terms: HireTerms;
  pricing_model: string;
  funding_paisa: number;
  protection: 'ESCROW' | 'DIRECT_UNPROTECTED' | 'COMMISSION_ONLY';
  unprotected: boolean;
  advance_paisa: number;
  respond_by: string | null;
  fund_by: string | null;
  draft_due_at: string;
  /** The brief's publishing days; none on a direct offer. */
  publish_from?: string | null;
  publish_by?: string | null;
  ended_by: string | null;
  end_reason: string | null;
  link_code: string | null;
  promo_code: string | null;
  thread_id: string | null;
  counterpart: { name?: string; handle?: string | null; display_name?: string };
  side: 'SELLER' | 'CREATOR';
  seller_fee_paisa?: number;
  /** Already off the seller fee. */
  fee_discount_paisa?: number;
  promotion_id?: string | null;
  total_paisa?: number;
  reserved_paisa?: number;
  net_max_paisa?: number;
  timeline?: { event: string; actor: string; to: string; at: string }[];
  milestones?: MilestoneView[];
  /** A shop that owes money now, and may pay: where to send it (`null`: no number yet). */
  pay_to?: Record<string, string> | null;
}

export interface QuoteView {
  funding_paisa: number;
  fee_bps: number;
  fee_gross_paisa: number;
  /** Already off `fee_paisa`. */
  discount_paisa: number;
  fee_paisa: number;
  promotion: (Offer & { up_to_paisa: number }) | null;
  /** An offer that waits for a proved phone. */
  locked: Offer | null;
  total_paisa: number;
  max_advance_paisa: number;
  protection: HireView['protection'] | null;
  problem: string | null;
  /** How long a creator has to answer, and the shop to look at a draft (absent from an older API). */
  accept_hours?: number;
  review_hours?: number;
}

// --------------------------------------------------------------- wizard ---

export interface WizardState {
  template: string | null;
  title: string;
  category: string;
  productId: string;
  objective: Objective;
  format: string;
  /** Where in the video the segment sits (`PlacementPosition`); empty: the creator decides. */
  position: string;
  platforms: string[];
  pricingMode: 'FIXED' | 'BIDDING' | 'SWARM';
  /** SWARM only (H4): how many creators may join. */
  slots: string;
  pricingModels: string[];
  fixedTerms: HireTerms | null;
  budget: string;
  perCreator: string;
  settleDays: 7 | 14 | 30;
  applyUntil: string;
  draftDue: string;
  publishFrom: string;
  publishUntil: string;
  keyMessages: string;
  dos: string;
  donts: string;
  visibility: 'PUBLIC' | 'INVITE_ONLY';
  minLevel: number;
}

export function addDays(day: string, days: number): string {
  const date = new Date(`${day}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

/** Today in Dhaka, `YYYY-MM-DD`. */
export function dhakaToday(now = new Date()): string {
  return new Date(now.getTime() + 6 * 3_600_000).toISOString().slice(0, 10);
}

export function emptyWizard(today: string): WizardState {
  return {
    template: null, title: '', category: '', productId: '', objective: 'AWARENESS', format: '', position: '', platforms: [],
    pricingMode: 'BIDDING', pricingModels: ['FLAT'], fixedTerms: null, slots: '', budget: '', perCreator: '', settleDays: 7,
    applyUntil: addDays(today, 7), draftDue: addDays(today, 14), publishFrom: addDays(today, 15),
    publishUntil: addDays(today, 25), keyMessages: '', dos: '', donts: '', visibility: 'PUBLIC', minLevel: 1,
  };
}

/** A template fills the words and the shape, never a price. */
export function fromTemplate(state: WizardState, template: CampaignTemplate, locale: 'en' | 'bn'): WizardState {
  return {
    ...state,
    template: template.key,
    title: state.title || (locale === 'bn' ? template.name_bn : template.name_en),
    objective: template.objective,
    format: template.formats[0] ?? state.format,
    position: '',
    platforms: template.platforms.slice(0, 1),
    pricingModels: template.pricing_models.slice(0, 2),
    keyMessages: (locale === 'bn' ? template.key_messages_bn : template.key_messages_en).join('\n'),
  };
}

function lines(text: string): string[] {
  return text.split('\n').map((line) => line.trim()).filter(Boolean).slice(0, 10);
}

function taka(text: string): number | null {
  const match = /^(\d{1,9})$/.exec(text.trim().replace(/,/g, ''));
  return match ? Number(match[1]) * 100 : null;
}

/** End of a Dhaka day (the last minute counts), or its start. */
export function dhakaTime(day: string, end: boolean): string {
  return `${day}T${end ? '23:59:00' : '00:00:00'}+06:00`;
}

/**
 * What still stops a step (``hire.w.problem.*`` keys); empty when it may move on.
 * ``platformsRequired``: the chosen format is posted on a platform (UGC is not).
 */
export function stepProblems(state: WizardState, step: number, today: string, platformsRequired = true): string[] {
  const out: string[] = [];
  if (step === 0) {
    if (state.title.trim().length < 5) out.push('title');
    if (!state.category) out.push('category');
  } else if (step === 2) {
    if (!state.format) out.push('format');
    else if (platformsRequired && state.platforms.length === 0) out.push('platforms');
  } else if (step === 3 && state.pricingMode === 'SWARM') {
    const price = state.fixedTerms?.model === 'FLAT' ? Number(state.fixedTerms.price_paisa) : null;
    out.push(...swarmProblems(state.slots, price));
  } else if (step === 3) {
    const budget = taka(state.budget);
    const each = taka(state.perCreator);
    if (!budget) out.push('budget');
    if (!each || (budget !== null && each > budget)) out.push('perCreator');
    if (state.pricingModels.length === 0) out.push('models');
    if (state.pricingMode === 'FIXED' && !state.fixedTerms) out.push('fixedTerms');
  } else if (step === 4) {
    if (lines(state.keyMessages).length === 0) out.push('keyMessages');
    const ordered =
      addDays(today, 1) <= state.applyUntil &&
      state.applyUntil < state.draftDue &&
      state.draftDue <= state.publishUntil &&
      state.publishFrom <= state.publishUntil;
    if (!ordered) out.push('timeline');
  }
  return out;
}

/** The draft would be due before this shop may hire for paid work: every bid would run out. */
export function draftTooEarly(draftDue: string, hiring: HiringState | null): boolean {
  return Boolean(hiring?.hire_from) && draftDue <= dhakaToday(new Date(hiring!.hire_from!));
}

/** The brief `POST /v1/hire/campaigns` takes (`backend/app/hire_campaigns/brief.py`). */
export function briefOf(state: WizardState, locale: 'en' | 'bn' = 'bn'): Record<string, unknown> {
  // The API has no position field: an agreed one is the brief's first message (`readPlacement` draws it back).
  const spot = state.position ? placementLine(state.format, state.position, locale) : null;
  const fixed = state.pricingMode !== 'BIDDING' && state.fixedTerms
    ? { ...state.fixedTerms, settle_days: state.settleDays }
    : null;
  return {
    title: state.title.trim(),
    category: state.category,
    objective: state.objective,
    items: [{ format: state.format, platforms: state.platforms, ...(state.productId ? { product_id: state.productId } : {}) }],
    pricing_mode: state.pricingMode,
    pricing_models: state.pricingMode === 'FIXED' && fixed ? [String(fixed.model)] : state.pricingModels,
    ...(fixed ? { fixed_terms: fixed } : {}),
    budget_paisa: taka(state.budget) ?? 0,
    per_creator_max_paisa: taka(state.perCreator) ?? 0,
    settle_days: state.settleDays,
    requirements: { min_level: state.minLevel },
    key_messages: [...(spot ? [spot] : []), ...lines(state.keyMessages)].slice(0, 10),
    dos: lines(state.dos),
    donts: lines(state.donts),
    timeline: {
      apply_until: dhakaTime(state.applyUntil, true),
      draft_due: dhakaTime(state.draftDue, true),
      publish_from: dhakaTime(state.publishFrom, false),
      publish_until: dhakaTime(state.publishUntil, true),
    },
    visibility: state.visibility,
    ...(state.template ? { template_key: state.template } : {}),
    ...(state.pricingMode === 'SWARM' && state.fixedTerms
      ? swarmShape(Number(state.slots), Number(state.fixedTerms.price_paisa), state.settleDays)
      : {}),
  };
}

/** What the shop asked for, from either kind of hire. */
export interface BriefText {
  lines: string[];
  dos: string[];
  donts: string[];
  references: string[];
}

/**
 * A direct offer's brief is one text (`instructions`), a campaign's is lists. `placed`:
 * the page draws the placement already, so its line is left out. `null`: nothing written.
 */
export function briefText(brief: Record<string, unknown> | null | undefined, placed = false): BriefText | null {
  const list = (value: unknown) => (Array.isArray(value) ? value : []).map((v) => String(v).trim()).filter(Boolean);
  const written = typeof brief?.instructions === 'string' ? list(brief.instructions.split('\n')) : [];
  const out: BriefText = {
    lines: [...written, ...list(brief?.key_messages)].filter((line) => !(placed && readPlacement([line]))),
    dos: list(brief?.dos),
    donts: list(brief?.donts),
    references: list(brief?.references).filter((url) => /^https?:\/\//i.test(url)),
  };
  return Object.values(out).some((part) => part.length) ? out : null;
}

// ----------------------------------------------------------------- bids ---

export type BidAction = 'shortlist' | 'unshortlist' | 'counter' | 'decline' | 'hire';

/** The seller's buttons on one bid. An agreed counter cannot be un-shortlisted. */
export function bidActions(bid: Pick<BidView, 'state' | 'kind' | 'agreed_at'>): BidAction[] {
  const out: BidAction[] = [];
  if (bid.state === 'SUBMITTED') out.push('shortlist');
  if (bid.state === 'SHORTLISTED' && !bid.agreed_at) out.push('unshortlist');
  if (bid.kind === 'BID' && OPEN_BIDS.includes(bid.state)) out.push('counter');
  if (bid.state === 'SUBMITTED' || bid.state === 'SHORTLISTED') out.push('hire');
  if (OPEN_BIDS.includes(bid.state)) out.push('decline');
  return out;
}

export type MyBidAction = 'edit' | 'withdraw' | 'acceptCounter' | 'declineCounter';

export function myBidActions(bid: Pick<BidView, 'state' | 'can_edit' | 'counter'>, accepting: boolean): MyBidAction[] {
  const out: MyBidAction[] = [];
  if (bid.state === 'COUNTERED' && bid.counter) out.push('acceptCounter', 'declineCounter');
  if (accepting && bid.can_edit && (bid.state === 'SUBMITTED' || bid.state === 'SHORTLISTED')) out.push('edit');
  if (OPEN_BIDS.includes(bid.state)) out.push('withdraw');
  return out;
}

// ---------------------------------------------------------------- hires ---

export type HireAction = 'accept' | 'decline' | 'fund' | 'cancel' | 'withdraw';

/** The buttons a side gets on a hire (milestones have their own). */
export function hireActions(hire: Pick<HireView, 'state' | 'side' | 'protection'>): HireAction[] {
  const seller = hire.side === 'SELLER';
  if (hire.state === 'OFFERED') return seller ? ['withdraw'] : ['accept', 'decline'];
  const out: HireAction[] = [];
  if (seller && hire.state === 'ACCEPTED' && hire.protection === 'ESCROW') out.push('fund');
  if (BEFORE_DRAFT.includes(hire.state)) out.push('cancel');
  return out;
}

export type MilestoneAction = 'paid' | 'received' | 'notReceived';

export function milestoneActions(m: Pick<MilestoneView, 'state' | 'i_pay'>): MilestoneAction[] {
  if (m.i_pay) return m.state === 'DUE' ? ['paid'] : [];
  return m.state === 'MARKED' ? ['received', 'notReceived'] : [];
}

export const HIRE_GROUPS = ['offers', 'starting', 'working', 'live', 'ended'] as const;
export type HireGroup = (typeof HIRE_GROUPS)[number];

export function hireGroup(state: string): HireGroup {
  if (state === 'OFFERED') return 'offers';
  if (state === 'ACCEPTED') return 'starting';
  if (['FUNDED', 'CONFIRMED', 'IN_PROGRESS', 'DRAFT_SUBMITTED', 'REVISION_REQUESTED', 'DRAFT_APPROVED'].includes(state)) {
    return 'working';
  }
  if (['PUBLISHED', 'MEASURING', 'DISPUTED'].includes(state)) return 'live';
  return 'ended';
}

/** "2 days left" / "5 hours left" / over: the key and the number for the strings. */
export function timeLeft(iso: string, now = new Date()): { key: 'hire.w.leftDays' | 'hire.w.leftHours' | 'hire.w.over'; n: number } {
  const ms = new Date(iso).getTime() - now.getTime();
  if (ms <= 0) return { key: 'hire.w.over', n: 0 };
  const hours = Math.ceil(ms / 3_600_000);
  return hours >= 48 ? { key: 'hire.w.leftDays', n: Math.floor(hours / 24) } : { key: 'hire.w.leftHours', n: hours };
}

/** A share link for a hire's own code (`ecomsbd.com/go/{code}`). */
export function goLink(site: string, code: string | null): string | null {
  return code ? `${site.replace(/\/$/, '')}/go/${code}` : null;
}

// -------------------------------------------------------------- strings ---

export const workEn = {
  'nav.studioOpportunities': 'Opportunities',
  'nav.studioHires': 'My hires',
  'hire.w.campaigns': 'Campaigns',
  'hire.w.campaignsHint': 'Post a brief, compare bids, hire creators for paid content.',
  'hire.w.newCampaign': 'New campaign',
  'hire.w.hires': 'Hires',
  'hire.w.hiresHint': 'Every paid job with its money and next step.',
  'hire.w.noCampaigns': 'No campaign yet. Start one from a template.',
  'hire.w.noHires': 'No hires yet.',
  'hire.w.state.DRAFT': 'Draft',
  'hire.w.state.PENDING_REVIEW': 'Being reviewed',
  'hire.w.state.REJECTED': 'Needs changes',
  'hire.w.state.OPEN': 'Open for bids',
  'hire.w.state.REVIEWING': 'Choosing creators',
  'hire.w.state.RUNNING': 'Running',
  'hire.w.state.CLOSED': 'Closed',
  'hire.w.state.CANCELLED': 'Cancelled',
  'hire.w.step.product': 'Product',
  'hire.w.step.objective': 'Goal',
  'hire.w.step.formats': 'Format',
  'hire.w.step.budget': 'Budget',
  'hire.w.step.brief': 'Brief',
  'hire.w.template': 'Start from a template',
  'hire.w.noTemplate': 'Blank brief',
  'hire.w.title': 'Campaign title',
  'hire.w.category': 'Category',
  'hire.w.product': 'Product (optional)',
  'hire.w.objective.AWARENESS': 'Views: many people see it',
  'hire.w.objective.TRAFFIC': 'Clicks: people visit the shop',
  'hire.w.objective.SALES': 'Sales: delivered orders',
  'hire.w.platforms': 'Platforms',
  'hire.w.pricingMode': 'How creators are paid',
  'hire.w.mode.BIDDING': 'Creators bid their price',
  'hire.w.mode.FIXED': 'One fixed price; creators apply',
  'hire.w.models': 'Price models creators may use',
  'hire.w.fixedPrice': 'Fixed price per creator (৳)',
  'hire.w.budget': 'Total budget (৳)',
  'hire.w.perCreator': 'Most per creator (৳)',
  'hire.w.settleDays': 'Views counted on day',
  'hire.w.keyMessages': 'Key messages (one per line)',
  'hire.w.dos': 'Do (one per line)',
  'hire.w.donts': "Don't (one per line)",
  'hire.w.applyUntil': 'Bids until',
  'hire.w.draftDue': 'Draft due',
  'hire.w.publishFrom': 'Publish from',
  'hire.w.publishUntil': 'Publish until',
  'hire.w.visibility': 'Who sees it',
  'hire.w.visibility.PUBLIC': 'Every matching creator',
  'hire.w.visibility.INVITE_ONLY': 'Only creators I invite',
  'hire.w.minLevel': 'Creator level at least',
  'hire.w.aiBrief': 'Write it with AI',
  'hire.w.aiOff': 'AI drafts are not available right now; write it yourself.',
  'hire.w.disclosure': 'Creators must turn on the paid-partnership label.',
  'hire.w.back': 'Back',
  'hire.w.next': 'Next',
  'hire.w.saveDraft': 'Save draft',
  'hire.w.publish': 'Publish',
  'hire.w.close': 'Stop taking bids',
  'hire.w.cancel': 'Cancel',
  'hire.w.problem.title': 'Give it a title of at least 5 letters.',
  'hire.w.problem.category': 'Pick a category.',
  'hire.w.problem.format': 'Pick a format.',
  'hire.w.problem.platforms': 'Pick at least one platform.',
  'hire.w.problem.budget': 'Enter the total budget in taka.',
  'hire.w.problem.perCreator': 'Enter the most per creator; it cannot be above the budget.',
  'hire.w.problem.models': 'Pick at least one price model.',
  'hire.w.problem.fixedTerms': 'Enter the fixed price.',
  'hire.w.problem.keyMessages': 'Write at least one key message.',
  'hire.w.problem.timeline': 'Dates go in order: bids end from tomorrow, before the draft, before publishing ends.',
  'hire.w.bids': 'Bids',
  'hire.w.noBids': 'No bids yet.',
  'hire.w.bidsUntil': 'Bids until {date}',
  'hire.w.invite': 'Invite creators',
  'hire.w.inviteHandles': 'Handles, one per line',
  'hire.w.inviteSend': 'Send invites',
  'hire.w.invited': 'Invited {n}',
  'hire.w.skipped': 'Skipped: {list}',
  'hire.w.delivery': 'Draft by {date}',
  'hire.w.revisions': '{n} {n|revision|revisions}',
  'hire.w.prediction': 'No prediction yet: no verified videos here',
  'hire.w.verified': 'Verified views',
  'hire.w.unverified': 'Not verified yet',
  'hire.w.action.shortlist': 'Shortlist',
  'hire.w.action.unshortlist': 'Remove from shortlist',
  'hire.w.action.counter': 'Offer other terms',
  'hire.w.action.decline': 'Decline',
  'hire.w.action.hire': 'Hire',
  'hire.w.bidState.SUBMITTED': 'New',
  'hire.w.bidState.SHORTLISTED': 'Shortlisted',
  'hire.w.bidState.COUNTERED': 'Waiting for the creator',
  'hire.w.bidState.ACCEPTED': 'Hired',
  'hire.w.bidState.DECLINED': 'Declined',
  'hire.w.bidState.WITHDRAWN': 'Withdrawn',
  'hire.w.bidState.EXPIRED': 'Closed',
  'hire.w.agreed': 'Terms agreed',
  'hire.w.counterPrice': 'Your price (৳)',
  'hire.w.counterMessage': 'Message (optional)',
  'hire.w.send': 'Send',
  'hire.w.quote': 'You pay',
  'hire.w.fee': 'ecomsbd fee',
  'hire.w.total': 'Total',
  'hire.w.protection.ESCROW': 'Protected: our licensed payment partner holds the money until the work is done.',
  'hire.w.protection.DIRECT_UNPROTECTED': 'Unprotected — ecomsbd cannot recover money paid directly.',
  'hire.w.protection.COMMISSION_ONLY': 'Commission on delivered orders only: nothing to pay now.',
  'hire.w.unprotectedOk': 'I understand this hire is unprotected.',
  'hire.w.advance': 'Advance before the work (%)',
  'hire.w.problem.direct_off': 'Protected payment is not available yet.',
  'hire.w.problem.above_direct_max': 'Too large for a hire without protected payment.',
  'hire.w.problem.seller_new': 'Shops can hire without protected payment after 30 days.',
  'hire.w.problem.seller_overdue': 'Pay your overdue creator statements first.',
  'hire.w.problem.creator_level': 'This creator can be hired with protected payment only.',
  'hire.w.confirmHire': 'Hire now',
  'hire.w.hireState.OFFERED': 'Offer sent',
  'hire.w.hireState.ACCEPTED': 'Waiting for the money',
  'hire.w.hireState.FUNDED': 'Paid — work can start',
  'hire.w.hireState.CONFIRMED': 'Work can start',
  'hire.w.hireState.IN_PROGRESS': 'In progress',
  'hire.w.hireState.DRAFT_SUBMITTED': 'Draft sent',
  'hire.w.hireState.REVISION_REQUESTED': 'Changes asked',
  'hire.w.hireState.DRAFT_APPROVED': 'Draft approved',
  'hire.w.hireState.PUBLISHED': 'Live',
  'hire.w.hireState.MEASURING': 'Counting views',
  'hire.w.hireState.SETTLED': 'Settled',
  'hire.w.hireState.DECLINED': 'Declined',
  'hire.w.hireState.EXPIRED': 'Ran out of time',
  'hire.w.hireState.CANCELLED': 'Cancelled',
  'hire.w.hireState.DISPUTED': 'In dispute',
  'hire.w.hireState.RESOLVED': 'Resolved',
  'hire.w.group.offers': 'Offers',
  'hire.w.group.starting': 'Starting',
  'hire.w.group.working': 'Working',
  'hire.w.group.live': 'Live',
  'hire.w.group.ended': 'Ended',
  'hire.w.with': 'With {name}',
  'hire.w.respondBy': 'Answer by {date}',
  'hire.w.fundBy': 'Pay by {date}',
  'hire.w.draftDueAt': 'Draft due {date}',
  'hire.w.leftDays': '{n} {n|day|days} left',
  'hire.w.leftHours': '{n} {n|hour|hours} left',
  'hire.w.over': 'Time is up',
  'hire.w.youGet': 'You receive up to',
  'hire.w.link': 'Your link',
  'hire.w.code': 'Your code',
  'hire.w.chat': 'Open chat',
  'hire.w.timeline': 'Timeline',
  'hire.w.milestones': 'Payments between you',
  'hire.w.milestone.ADVANCE': 'Advance',
  'hire.w.milestone.FINAL': 'Final payment',
  'hire.w.milestone.RETURN': 'Advance returned',
  'hire.w.mState.DUE': 'Due',
  'hire.w.mState.MARKED': 'Sent, waiting for confirmation',
  'hire.w.mState.CONFIRMED': 'Received',
  'hire.w.mState.VOID': 'Not needed',
  'hire.w.action.accept': 'Accept',
  'hire.w.action.fund': 'Pay from wallet',
  'hire.w.action.cancel': 'Cancel the hire',
  'hire.w.action.withdraw': 'Take the offer back',
  'hire.w.action.paid': 'I sent it',
  'hire.w.action.received': 'It arrived',
  'hire.w.action.notReceived': 'Not received',
  'hire.w.reason': 'Reason (optional)',
  'hire.w.opportunities': 'Opportunities',
  'hire.w.opportunitiesHint': 'Paid briefs from shops. Bids are private: only the shop sees your price.',
  'hire.w.noOpportunities': 'No open brief matches you now. Fill in your channels and rate card.',
  'hire.w.bidsBand': '{band} bids',
  'hire.w.invitedChip': 'Invited',
  'hire.w.reason.ONBOARDING': 'Finish your profile',
  'hire.w.reason.ADULT_ATTESTATION': 'Confirm you are 18+',
  'hire.w.reason.NOT_AVAILABLE': 'You are not taking work',
  'hire.w.reason.LEVEL': 'Level too low',
  'hire.w.reason.PROTECTED_ONLY': 'From level 2 at this shop',
  'hire.w.notYet': 'You cannot hire for paid work yet, so a paid job stays a draft.',
  'hire.w.notYetFrom': 'You can publish it after {date}.',
  'hire.w.notYetCommission': 'Commission-only work is open now.',
  'hire.w.draftTooEarly': 'The draft is due before you can hire for paid work. Pick a draft date after {date}.',
  'hire.w.protectedOnly': 'This shop pays creators directly, without protected payment. ecomsbd allows that from level 2, so you cannot be hired here yet. Commission deals take you to level 2.',
  'hire.w.seeLevel': 'See my level',
  'hire.w.reason.NICHE': 'Other niche',
  'hire.w.reason.DISTRICT': 'Other district',
  'hire.w.reason.LANGUAGE': 'Other language',
  'hire.w.reason.FOLLOWERS': 'Too few verified followers',
  'hire.w.reason.MEDIAN_VIEWS': 'Too few typical views',
  'hire.w.bidSheet': 'Your bid',
  'hire.w.applySheet': 'Apply at the fixed price',
  'hire.w.item': 'What to make',
  'hire.w.model': 'Price model',
  'hire.w.deliveryDate': 'Draft ready by',
  'hire.w.pitch': 'Why you (10 to 1000 letters)',
  'hire.w.samples': 'Sample links (one per line)',
  'hire.w.aiPitch': 'Draft my pitch with AI',
  'hire.w.submitBid': 'Send bid',
  'hire.w.submitApply': 'Apply',
  'hire.w.myBids': 'My bids here',
  'hire.w.action.edit': 'Change once',
  'hire.w.action.acceptCounter': 'Accept these terms',
  'hire.w.action.declineCounter': 'Keep my bid',
  'hire.w.counterFrom': 'The shop offers: {terms}',
  'hire.w.myHires': 'My hires',
  'hire.w.myHiresHint': 'Offers to answer, work to deliver, money to confirm.',
  'hire.w.rush': 'Rush delivery',
  'hire.w.instructions': 'What you want made',
  'hire.w.brief': 'What to make',
  'hire.w.briefDo': 'Do',
  'hire.w.briefDont': 'Do not',
  'hire.w.briefRefs': 'Examples to look at',
  'hire.w.publishWindow': 'Publish between {from} and {to}',
  'hire.w.notArrived': 'The other side says this has not arrived. Check the number and the TrxID with them before you pay again.',
  'hire.w.returnTo': 'Ask the shop in the chat which number to send it to.',
  'hire.w.perCreatorMax': 'Up to {amount} per creator',
  'hire.w.fixedAt': 'Fixed price: {terms}',
};

export const workBn: typeof workEn = {
  'nav.studioOpportunities': 'কাজের সুযোগ',
  'nav.studioHires': 'আমার হায়ার',
  'hire.w.campaigns': 'ক্যাম্পেইন',
  'hire.w.campaignsHint': 'ব্রিফ দিন, বিড মিলিয়ে দেখুন, পেইড কনটেন্টের জন্য ক্রিয়েটর হায়ার করুন।',
  'hire.w.newCampaign': 'নতুন ক্যাম্পেইন',
  'hire.w.hires': 'হায়ার',
  'hire.w.hiresHint': 'প্রতিটি পেইড কাজ, তার টাকা আর পরের ধাপ।',
  'hire.w.noCampaigns': 'এখনো কোনো ক্যাম্পেইন নেই। একটি টেমপ্লেট দিয়ে শুরু করুন।',
  'hire.w.noHires': 'এখনো কোনো হায়ার নেই।',
  'hire.w.state.DRAFT': 'খসড়া',
  'hire.w.state.PENDING_REVIEW': 'যাচাই হচ্ছে',
  'hire.w.state.REJECTED': 'বদলাতে হবে',
  'hire.w.state.OPEN': 'বিড চলছে',
  'hire.w.state.REVIEWING': 'ক্রিয়েটর বাছাই চলছে',
  'hire.w.state.RUNNING': 'চলছে',
  'hire.w.state.CLOSED': 'বন্ধ',
  'hire.w.state.CANCELLED': 'বাতিল',
  'hire.w.step.product': 'প্রোডাক্ট',
  'hire.w.step.objective': 'লক্ষ্য',
  'hire.w.step.formats': 'ফরম্যাট',
  'hire.w.step.budget': 'বাজেট',
  'hire.w.step.brief': 'ব্রিফ',
  'hire.w.template': 'টেমপ্লেট দিয়ে শুরু করুন',
  'hire.w.noTemplate': 'ফাঁকা ব্রিফ',
  'hire.w.title': 'ক্যাম্পেইনের নাম',
  'hire.w.category': 'ক্যাটাগরি',
  'hire.w.product': 'প্রোডাক্ট (ঐচ্ছিক)',
  'hire.w.objective.AWARENESS': 'ভিউ: অনেক মানুষ দেখবে',
  'hire.w.objective.TRAFFIC': 'ক্লিক: মানুষ দোকানে আসবে',
  'hire.w.objective.SALES': 'বিক্রি: ডেলিভারি হওয়া অর্ডার',
  'hire.w.platforms': 'প্ল্যাটফর্ম',
  'hire.w.pricingMode': 'ক্রিয়েটর কীভাবে টাকা পাবেন',
  'hire.w.mode.BIDDING': 'ক্রিয়েটর নিজের দাম বলবেন',
  'hire.w.mode.FIXED': 'একটি নির্দিষ্ট দাম; ক্রিয়েটর আবেদন করবেন',
  'hire.w.models': 'ক্রিয়েটর যে দামের মডেল নিতে পারবেন',
  'hire.w.fixedPrice': 'প্রতি ক্রিয়েটরের নির্দিষ্ট দাম (৳)',
  'hire.w.budget': 'মোট বাজেট (৳)',
  'hire.w.perCreator': 'প্রতি ক্রিয়েটর সর্বোচ্চ (৳)',
  'hire.w.settleDays': 'যতদিন পরে ভিউ গোনা হবে',
  'hire.w.keyMessages': 'মূল কথা (প্রতি লাইনে একটি)',
  'hire.w.dos': 'যা করবেন (প্রতি লাইনে একটি)',
  'hire.w.donts': 'যা করবেন না (প্রতি লাইনে একটি)',
  'hire.w.applyUntil': 'বিডের শেষ দিন',
  'hire.w.draftDue': 'ড্রাফট দেওয়ার শেষ দিন',
  'hire.w.publishFrom': 'পোস্ট শুরু',
  'hire.w.publishUntil': 'পোস্টের শেষ দিন',
  'hire.w.visibility': 'কারা দেখবেন',
  'hire.w.visibility.PUBLIC': 'মানানসই সব ক্রিয়েটর',
  'hire.w.visibility.INVITE_ONLY': 'শুধু যাঁদের আমি আমন্ত্রণ জানাই',
  'hire.w.minLevel': 'ক্রিয়েটরের কমপক্ষে লেভেল',
  'hire.w.aiBrief': 'AI দিয়ে লিখুন',
  'hire.w.aiOff': 'এখন AI খসড়া পাওয়া যাচ্ছে না; নিজে লিখুন।',
  'hire.w.disclosure': 'ক্রিয়েটরকে পেইড পার্টনারশিপ লেবেল চালু রাখতে হবে।',
  'hire.w.back': 'আগের ধাপ',
  'hire.w.next': 'পরের ধাপ',
  'hire.w.saveDraft': 'খসড়া সেভ করুন',
  'hire.w.publish': 'প্রকাশ করুন',
  'hire.w.close': 'বিড নেওয়া বন্ধ করুন',
  'hire.w.cancel': 'বাতিল করুন',
  'hire.w.problem.title': 'কমপক্ষে ৫ অক্ষরের একটি নাম দিন।',
  'hire.w.problem.category': 'একটি ক্যাটাগরি বেছে নিন।',
  'hire.w.problem.format': 'একটি ফরম্যাট বেছে নিন।',
  'hire.w.problem.platforms': 'কমপক্ষে একটি প্ল্যাটফর্ম বেছে নিন।',
  'hire.w.problem.budget': 'মোট বাজেট টাকায় লিখুন।',
  'hire.w.problem.perCreator': 'প্রতি ক্রিয়েটরের সর্বোচ্চ দিন; এটি বাজেটের বেশি হবে না।',
  'hire.w.problem.models': 'কমপক্ষে একটি দামের মডেল বেছে নিন।',
  'hire.w.problem.fixedTerms': 'নির্দিষ্ট দামটি লিখুন।',
  'hire.w.problem.keyMessages': 'কমপক্ষে একটি মূল কথা লিখুন।',
  'hire.w.problem.timeline': 'তারিখগুলো ক্রমে দিন: বিড শেষ আগামীকাল থেকে, ড্রাফটের আগে, পোস্ট শেষের আগে।',
  'hire.w.bids': 'বিড',
  'hire.w.noBids': 'এখনো কোনো বিড আসেনি।',
  'hire.w.bidsUntil': '{date} পর্যন্ত বিড',
  'hire.w.invite': 'ক্রিয়েটরদের আমন্ত্রণ জানান',
  'hire.w.inviteHandles': 'হ্যান্ডেল, প্রতি লাইনে একটি',
  'hire.w.inviteSend': 'আমন্ত্রণ পাঠান',
  'hire.w.invited': '{n} জনকে আমন্ত্রণ',
  'hire.w.skipped': 'বাদ পড়েছে: {list}',
  'hire.w.delivery': '{date}-এর মধ্যে ড্রাফট',
  'hire.w.revisions': '{n} বার সংশোধন',
  'hire.w.prediction': 'এখনো অনুমান নেই: এখানে যাচাই করা ভিডিও নেই',
  'hire.w.verified': 'যাচাই করা ভিউ',
  'hire.w.unverified': 'এখনো যাচাই হয়নি',
  'hire.w.action.shortlist': 'শর্টলিস্ট করুন',
  'hire.w.action.unshortlist': 'শর্টলিস্ট থেকে সরান',
  'hire.w.action.counter': 'অন্য শর্ত দিন',
  'hire.w.action.decline': 'না বলুন',
  'hire.w.action.hire': 'হায়ার করুন',
  'hire.w.bidState.SUBMITTED': 'নতুন',
  'hire.w.bidState.SHORTLISTED': 'শর্টলিস্টে',
  'hire.w.bidState.COUNTERED': 'ক্রিয়েটরের উত্তরের অপেক্ষা',
  'hire.w.bidState.ACCEPTED': 'হায়ার হয়েছে',
  'hire.w.bidState.DECLINED': 'বাদ',
  'hire.w.bidState.WITHDRAWN': 'ফিরিয়ে নেওয়া',
  'hire.w.bidState.EXPIRED': 'বন্ধ',
  'hire.w.agreed': 'শর্তে দুজনেই রাজি',
  'hire.w.counterPrice': 'আপনার দাম (৳)',
  'hire.w.counterMessage': 'বার্তা (ঐচ্ছিক)',
  'hire.w.send': 'পাঠান',
  'hire.w.quote': 'আপনি দেবেন',
  'hire.w.fee': 'ecomsbd ফি',
  'hire.w.total': 'মোট',
  'hire.w.protection.ESCROW': 'সুরক্ষিত: কাজ শেষ না হওয়া পর্যন্ত টাকা আমাদের লাইসেন্সপ্রাপ্ত পেমেন্ট পার্টনারের কাছে থাকবে।',
  'hire.w.protection.DIRECT_UNPROTECTED': 'সুরক্ষা নেই — সরাসরি দেওয়া টাকা ecomsbd ফেরত আনতে পারবে না।',
  'hire.w.protection.COMMISSION_ONLY': 'শুধু ডেলিভারি হওয়া অর্ডারে কমিশন: এখন কিছু দিতে হবে না।',
  'hire.w.unprotectedOk': 'আমি বুঝেছি এই হায়ারে সুরক্ষা নেই।',
  'hire.w.advance': 'কাজের আগে অগ্রিম (%)',
  'hire.w.problem.direct_off': 'সুরক্ষিত পেমেন্ট এখনো চালু হয়নি।',
  'hire.w.problem.above_direct_max': 'সুরক্ষিত পেমেন্ট ছাড়া এত বড় অঙ্কের হায়ার করা যায় না।',
  'hire.w.problem.seller_new': 'ecomsbd-এ ৩০ দিন হলে সুরক্ষা ছাড়া হায়ার করা যায়।',
  'hire.w.problem.seller_overdue': 'আগে ক্রিয়েটরের বকেয়া স্টেটমেন্ট পরিশোধ করুন।',
  'hire.w.problem.creator_level': 'এই ক্রিয়েটরকে শুধু সুরক্ষিত পেমেন্টে হায়ার করা যায়।',
  'hire.w.confirmHire': 'এখনই হায়ার করুন',
  'hire.w.hireState.OFFERED': 'অফার পাঠানো হয়েছে',
  'hire.w.hireState.ACCEPTED': 'টাকার অপেক্ষা',
  'hire.w.hireState.FUNDED': 'টাকা দেওয়া হয়েছে — কাজ শুরু করা যায়',
  'hire.w.hireState.CONFIRMED': 'কাজ শুরু করা যায়',
  'hire.w.hireState.IN_PROGRESS': 'কাজ চলছে',
  'hire.w.hireState.DRAFT_SUBMITTED': 'ড্রাফট পাঠানো হয়েছে',
  'hire.w.hireState.REVISION_REQUESTED': 'সংশোধন চাওয়া হয়েছে',
  'hire.w.hireState.DRAFT_APPROVED': 'ড্রাফট অনুমোদিত',
  'hire.w.hireState.PUBLISHED': 'লাইভ',
  'hire.w.hireState.MEASURING': 'ভিউ গোনা চলছে',
  'hire.w.hireState.SETTLED': 'হিসাব মিটেছে',
  'hire.w.hireState.DECLINED': 'না বলেছেন',
  'hire.w.hireState.EXPIRED': 'সময় শেষ',
  'hire.w.hireState.CANCELLED': 'বাতিল',
  'hire.w.hireState.DISPUTED': 'অভিযোগ চলছে',
  'hire.w.hireState.RESOLVED': 'মীমাংসা হয়েছে',
  'hire.w.group.offers': 'অফার',
  'hire.w.group.starting': 'শুরুর অপেক্ষা',
  'hire.w.group.working': 'কাজ চলছে',
  'hire.w.group.live': 'লাইভ',
  'hire.w.group.ended': 'শেষ',
  'hire.w.with': '{name}-এর সাথে',
  'hire.w.respondBy': '{date}-এর মধ্যে উত্তর দিন',
  'hire.w.fundBy': '{date}-এর মধ্যে টাকা দিন',
  'hire.w.draftDueAt': 'ড্রাফট {date}',
  'hire.w.leftDays': 'আর {n} দিন',
  'hire.w.leftHours': 'আর {n} ঘণ্টা',
  'hire.w.over': 'সময় শেষ',
  'hire.w.youGet': 'আপনি পাবেন সর্বোচ্চ',
  'hire.w.link': 'আপনার লিংক',
  'hire.w.code': 'আপনার কোড',
  'hire.w.chat': 'চ্যাট খুলুন',
  'hire.w.timeline': 'কী কী হয়েছে',
  'hire.w.milestones': 'আপনাদের মধ্যে লেনদেন',
  'hire.w.milestone.ADVANCE': 'অগ্রিম',
  'hire.w.milestone.FINAL': 'শেষ পেমেন্ট',
  'hire.w.milestone.RETURN': 'অগ্রিম ফেরত',
  'hire.w.mState.DUE': 'বাকি',
  'hire.w.mState.MARKED': 'পাঠানো হয়েছে, নিশ্চিতের অপেক্ষা',
  'hire.w.mState.CONFIRMED': 'পৌঁছেছে',
  'hire.w.mState.VOID': 'লাগবে না',
  'hire.w.action.accept': 'রাজি',
  'hire.w.action.fund': 'ওয়ালেট থেকে দিন',
  'hire.w.action.cancel': 'হায়ার বাতিল করুন',
  'hire.w.action.withdraw': 'অফার ফিরিয়ে নিন',
  'hire.w.action.paid': 'আমি পাঠিয়েছি',
  'hire.w.action.received': 'পেয়েছি',
  'hire.w.action.notReceived': 'পাইনি',
  'hire.w.reason': 'কারণ (ঐচ্ছিক)',
  'hire.w.opportunities': 'কাজের সুযোগ',
  'hire.w.opportunitiesHint': 'দোকানের পেইড ব্রিফ। বিড গোপন: আপনার দাম শুধু দোকান দেখবে।',
  'hire.w.noOpportunities': 'এখন আপনার সাথে মেলে এমন ব্রিফ নেই। চ্যানেল আর রেট কার্ড পূরণ করুন।',
  'hire.w.bidsBand': '{band}টি বিড',
  'hire.w.invitedChip': 'আমন্ত্রিত',
  'hire.w.reason.ONBOARDING': 'প্রোফাইল শেষ করুন',
  'hire.w.reason.ADULT_ATTESTATION': 'বয়স ১৮+ নিশ্চিত করুন',
  'hire.w.reason.NOT_AVAILABLE': 'আপনি কাজ নিচ্ছেন না',
  'hire.w.reason.LEVEL': 'লেভেল কম',
  'hire.w.reason.PROTECTED_ONLY': 'এই শপে লেভেল ২ থেকে',
  'hire.w.notYet': 'পেইড কাজে এখনো হায়ার করতে পারবেন না, তাই পেইড কাজটি ড্রাফট থাকবে।',
  'hire.w.notYetFrom': '{date}-এর পরে প্রকাশ করতে পারবেন।',
  'hire.w.notYetCommission': 'শুধু কমিশনের কাজ এখনই করানো যায়।',
  'hire.w.draftTooEarly': 'পেইড কাজে হায়ার করার আগেই ড্রাফটের দিন শেষ হয়ে যাবে। {date}-এর পরের একটি তারিখ বেছে নিন।',
  'hire.w.protectedOnly': 'এই শপ সরাসরি টাকা দেয়, সুরক্ষিত পেমেন্ট নেই। ecomsbd-এ এমন কাজ লেভেল ২ থেকে নেওয়া যায়, তাই এখনই এখানে আপনাকে হায়ার করা যাবে না। কমিশন ডিল করলে লেভেল ২-এ পৌঁছাবেন।',
  'hire.w.seeLevel': 'আমার লেভেল দেখুন',
  'hire.w.reason.NICHE': 'অন্য বিষয়',
  'hire.w.reason.DISTRICT': 'অন্য জেলা',
  'hire.w.reason.LANGUAGE': 'অন্য ভাষা',
  'hire.w.reason.FOLLOWERS': 'যাচাই করা ফলোয়ার কম',
  'hire.w.reason.MEDIAN_VIEWS': 'সাধারণ ভিউ কম',
  'hire.w.bidSheet': 'আপনার বিড',
  'hire.w.applySheet': 'নির্দিষ্ট দামে আবেদন',
  'hire.w.item': 'কী বানাতে হবে',
  'hire.w.model': 'দামের মডেল',
  'hire.w.deliveryDate': 'ড্রাফট তৈরি হবে',
  'hire.w.pitch': 'কেন আপনি (১০ থেকে ১০০০ অক্ষর)',
  'hire.w.samples': 'নমুনা লিংক (প্রতি লাইনে একটি)',
  'hire.w.aiPitch': 'AI দিয়ে পিচ লিখুন',
  'hire.w.submitBid': 'বিড পাঠান',
  'hire.w.submitApply': 'আবেদন করুন',
  'hire.w.myBids': 'এখানে আমার বিড',
  'hire.w.action.edit': 'একবার বদলান',
  'hire.w.action.acceptCounter': 'এই শর্তে রাজি',
  'hire.w.action.declineCounter': 'আমার বিডই থাকুক',
  'hire.w.counterFrom': 'দোকানের প্রস্তাব: {terms}',
  'hire.w.myHires': 'আমার হায়ার',
  'hire.w.myHiresHint': 'উত্তর দেওয়ার অফার, জমা দেওয়ার কাজ, নিশ্চিত করার টাকা।',
  'hire.w.rush': 'দ্রুত ডেলিভারি',
  'hire.w.instructions': 'কী বানাতে চান',
  'hire.w.brief': 'কী বানাতে হবে',
  'hire.w.briefDo': 'যা করবেন',
  'hire.w.briefDont': 'যা করবেন না',
  'hire.w.briefRefs': 'যেগুলো দেখে নেবেন',
  'hire.w.publishWindow': '{from} থেকে {to}-এর মধ্যে পোস্ট করুন',
  'hire.w.notArrived': 'অপর পক্ষ বলেছেন টাকা পৌঁছায়নি। আবার টাকা দেওয়ার আগে নম্বর ও TrxID মিলিয়ে নিন।',
  'hire.w.returnTo': 'কোন নম্বরে পাঠাবেন, চ্যাটে শপকে জিজ্ঞেস করুন।',
  'hire.w.perCreatorMax': 'প্রতি ক্রিয়েটর সর্বোচ্চ {amount}',
  'hire.w.fixedAt': 'নির্দিষ্ট দাম: {terms}',
};
