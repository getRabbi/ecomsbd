/**
 * Seller Home (seller final, D4 to D7): `GET /market/seller-home` answers the first screen
 * in one read. The API sends facts; the words, the addresses and the order of the first
 * steps are here, as pure functions.
 */
import { jobTitle } from './channel.ts';
import type { ExploreCard } from './hire-explore';
import type { ShopSetup } from './shop-setup';

/** Seller features the site shows as early access (`POST /v1/early-access`). */
export const ACCESS_FEATURES = [
  'commission',
  'campaign',
  'direct',
  'swarm',
  'flat',
  'cpm',
  'cpc',
  'delivered',
  'views_youtube',
] as const;
export type AccessFeature = (typeof ACCESS_FEATURES)[number];

/** `?access=` from the site's "Request access" link; anything else is ignored. */
export function accessFeature(search: string): AccessFeature | null {
  const value = new URLSearchParams(search).get('access');
  return (ACCESS_FEATURES as readonly string[]).includes(value ?? '') ? (value as AccessFeature) : null;
}

export type NeedKind =
  | 'DRAFT' | 'POST' | 'PROBLEM' | 'PAY' | 'PAY_JOB' | 'PAY_JOBS' | 'BILL' | 'CHECK'
  | 'CALL' | 'SEND' | 'REQUEST' | 'SAMPLE' | 'BID' | 'MESSAGE' | 'REVIEW';

export interface SellerNeed {
  kind: NeedKind;
  count: number;
  title_en: string | null;
  title_bn: string | null;
  amount_paisa: number | null;
  due_at: string | null;
  days_late: number | null;
  name: string | null;
  handle: string | null;
  avatar_url: string | null;
  views: number | null;
  id: string | null;
}

export type FirstStep = 'account' | 'shop_page' | 'product' | 'invites';

export interface HomeTotals {
  days: number;
  delivered: number;
  delivery_rate_bps: number | null;
  sales_paisa: number;
  commission_paisa: number;
  back_per_taka_x100: number | null;
  series: { day: string; sales_paisa: number }[];
}

export interface SellerHomeAnswer {
  shop_name: string;
  category: string | null;
  in_market: boolean;
  setup: ShopSetup;
  start: { new_shop: boolean; steps: { key: FirstStep; done: boolean }[]; invited: number; invites_wanted: number };
  /** What creators can sell today, counted by state (absent from an older API). */
  selling?: { live: number; paused: number; review: number; drafts: number };
  needs: SellerNeed[];
  /** `null` before the first order through a creator. */
  totals: HomeTotals | null;
  creators: (ExploreCard & { invited: boolean })[];
}

/** D5: five rows, the rest behind "See all". */
export const NEEDS_SHOWN = 5;

/** Where a need is dealt with. */
export function needHref(need: Pick<SellerNeed, 'kind' | 'id'>): string {
  switch (need.kind) {
    case 'DRAFT':
    case 'POST':
    case 'PAY_JOB':
      return `/creators/hires/${need.id}`;
    case 'PAY':
      return need.id ? `/creators/money?pay=${need.id}` : '/creators/money';
    case 'PAY_JOBS':
      return '/creators/money';
    case 'BILL':
      return '/creators/money?tab=fees';
    case 'PROBLEM':
      return need.id ? `/creators/money?pay=${need.id}` : '/creators/money?tab=problems';
    case 'CHECK':
      return '/inbox';
    case 'CALL':
      return '/creators/orders?status=confirm&range=all';
    case 'SEND':
      return '/creators/orders?status=ship&range=all';
    case 'REQUEST':
    case 'SAMPLE':
      return '/creators/work?tab=requests';
    case 'BID':
      return '/creators/work?tab=jobs&show=briefs';
    case 'MESSAGE':
      return '/creators/inbox';
    case 'REVIEW':
      return '/creators/shop-profile?show=reviews';
  }
}

type Say = (key: string, vars?: Record<string, string | number>) => string;

export interface NeedSay {
  t: Say;
  locale: string;
  money: (paisa: number) => string;
  /** 41K, ৪১ হাজার. */
  short: (n: number) => string;
  /** "2 January". */
  day: (iso: string) => string;
  /** "Friday 1 January". */
  weekday: (iso: string) => string;
  /** "2 Jan, 6:00 pm": for a deadline inside a day. */
  time: (iso: string) => string;
}

const DAY = 86_400_000;

/** What a need says: the thing, why now, and its button. */
export function needWords(need: SellerNeed, say: NeedSay, now = Date.now()): { title: string; detail: string; action: string; late: boolean } {
  const { t } = say;
  const one = need.count === 1 && Boolean(need.name);
  const thing = jobTitle((say.locale === 'bn' ? need.title_bn : null) ?? need.title_en ?? '', say.locale);
  const sum = need.amount_paisa === null ? '' : say.money(need.amount_paisa);
  const vars = { name: need.name ?? '', n: need.count, sum, thing };
  const late = (need.days_late ?? 0) > 0;
  const soon = need.due_at !== null && new Date(need.due_at).getTime() - now < DAY;
  const by = need.due_at ? t('s.need.by', { by: soon ? say.time(need.due_at) : say.day(need.due_at) }) : '';
  const title = t(`s.need.${need.kind}${one && MANY.has(need.kind) ? '.one' : ''}`, vars);
  let detail: string;
  if (need.kind === 'DRAFT' || need.kind === 'POST' || need.kind === 'PROBLEM') detail = [thing, by].filter(Boolean).join('. ');
  else if (need.kind === 'PAY' || need.kind === 'PAY_JOB' || need.kind === 'PAY_JOBS' || need.kind === 'BILL') {
    detail = late ? t('s.need.late', { n: need.days_late ?? 0 }) : need.due_at ? t('s.need.due', { day: say.weekday(need.due_at) }) : '';
  } else if (need.kind === 'REQUEST' || need.kind === 'SAMPLE') {
    detail = !one ? (need.name ? t('s.need.others', vars) : '') : need.views ? t('s.need.views', { views: say.short(need.views) }) : t('s.need.waits');
  } else if (need.kind === 'MESSAGE') detail = need.name ? t('s.need.from', vars) : '';
  else detail = t(`s.need.${need.kind}.why`);
  const several = need.kind === 'PAY' && need.count > 1;
  return { title, detail, action: t(several ? 's.need.PAY.list' : `s.need.${need.kind}.go`), late };
}

/** These say something else for one person ("Pay Samira ৳456") than for several. */
const MANY = new Set<NeedKind>(['PROBLEM', 'PAY', 'REQUEST', 'SAMPLE']);

/** Sales as they grow over the days: the line on Home's card. */
export function running(series: { sales_paisa: number }[]): number[] {
  let sum = 0;
  return series.map((point) => (sum += point.sales_paisa));
}

/** An SVG path through `values` in a box; flat at the bottom when nothing was sold. */
export function sparkPath(values: number[], width: number, height: number, pad = 3): string {
  const top = Math.max(1, ...values);
  const step = values.length > 1 ? (width - 2 * pad) / (values.length - 1) : 0;
  return values
    .map((value, i) => `${i ? 'L' : 'M'}${(pad + i * step).toFixed(1)} ${(height - pad - (value / top) * (height - 2 * pad)).toFixed(1)}`)
    .join(' ');
}

export const PRODUCTS = '/creators/work?tab=products';

/** What to do so that a creator can be invited; `live`: nothing, a product is on. */
export type SellingState = 'live' | 'resume' | 'review' | 'draft' | 'post';

/**
 * Whether the shop has a product to invite creators to now. A step that was done once stays
 * done; a product that ended or is paused cannot be sold. An older API does not say: `live`.
 */
export function sellingNow({ selling }: Pick<SellerHomeAnswer, 'selling'>): SellingState {
  if (!selling || selling.live) return 'live';
  return selling.paused ? 'resume' : selling.review ? 'review' : selling.drafts ? 'draft' : 'post';
}

export const SELLING_GO: Record<Exclude<SellingState, 'live'>, { href: string; label: string }> = {
  resume: { href: PRODUCTS, label: 's.prod.resume' },
  review: { href: PRODUCTS, label: 's.ready.see' },
  draft: { href: PRODUCTS, label: 's.ready.draftGo' },
  post: { href: '/creators/deals/new', label: 's.home.post' },
};

/** D4: which of the four steps has the one strong button: the first the shop can do now. */
export function mainStep(home: Pick<SellerHomeAnswer, 'start' | 'setup' | 'selling'>): FirstStep | null {
  const step = firstOpen(home);
  const now = sellingNow(home);
  // Nobody can be invited while no product is live, whatever was posted before.
  return step !== 'invites' || now === 'live' ? step : now === 'review' ? null : 'product';
}

function firstOpen(home: Pick<SellerHomeAnswer, 'start' | 'setup'>): FirstStep | null {
  const tick = home.setup.steps.find((step) => step.key === 'blue_tick');
  const pageWaits = Boolean(tick && !tick.done && tick.waiting);
  const pageDone = pageOf(home) === 'done';
  return home.start.steps.find((step) => (step.key === 'shop_page' ? !pageDone && !pageWaits : !step.done))?.key ?? null;
}

/** The shop page step ends with the blue tick: without it nothing can be posted. */
export function pageOf(home: Pick<SellerHomeAnswer, 'start' | 'setup'>): 'todo' | 'ask' | 'waiting' | 'change' | 'done' {
  const tick = home.setup.steps.find((step) => step.key === 'blue_tick');
  if (!tick || tick.done) return home.start.steps.find((step) => step.key === 'shop_page')?.done ? 'done' : 'todo';
  if (tick.waiting) return 'waiting';
  if (tick.locked) return 'todo';
  return home.setup.status === 'DECLINED' ? 'change' : 'ask';
}

/** The example of a new shop: a bag, what its creator gets, our fee, what is left. */
export const EXAMPLE = { price_paisa: 180_000, rate_bps: 1_200 } as const;
export const EXAMPLE_EARNS = (EXAMPLE.price_paisa * EXAMPLE.rate_bps) / 10_000;
