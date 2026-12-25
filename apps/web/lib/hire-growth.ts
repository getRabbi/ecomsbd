/**
 * V6 WP-H4 on the web: swarm campaigns, badges, Spotlight, niche leaderboards and
 * result cards (spec §5, H12). Rules mirror `backend/app/hire_campaigns/swarm.py`,
 * `backend/app/creator_profiles/growth.py` and `backend/app/hires/result_card.py`;
 * the tests read those files.
 */

/** `backend/app/creator_profiles/growth.py` BADGES, in that order. */
export const BADGES = ['VERIFIED_VIEWS', 'TOP_RATED', 'ON_TIME_PRO', 'RISING', 'LIVE_SELLER'] as const;
export const BOARD_METRICS = ['VIEWS', 'SALES'] as const;
export const BOARD_ALL = 'ALL';
/** `backend/app/hire_campaigns/brief.py` MAX_SLOTS. */
export const MAX_SLOTS = 200;
export const CARD_STATES = ['REQUESTED', 'ALLOWED', 'REFUSED'] as const;

export interface SwarmView {
  slots: number;
  slots_filled: number;
  slots_left: number;
  slot_price_paisa: number;
}

/** The seller's view adds where the money is. */
export interface SwarmMoney extends SwarmView {
  fee_bps: number | null;
  funded_paisa: number;
  unassigned_paisa: number;
  refunded_paisa: number;
}

export interface SlotView {
  id: string;
  position: number;
  platform: string | null;
  state: 'FILLED' | 'RELEASED';
  hire_id: string;
  joined_at: string;
  released_at: string | null;
  handle: string | null;
}

export interface BoardEntry {
  rank: number;
  handle: string;
  display_name: string | null;
  views?: number;
  orders_band?: string | null;
}

export interface BoardView {
  month: string;
  metric: (typeof BOARD_METRICS)[number];
  niche: string;
  niches: string[];
  entries: BoardEntry[];
  count: number;
  updated_at: string | null;
}

export interface ResultCardView {
  state: (typeof CARD_STATES)[number] | null;
  hire_id: string;
  title?: string;
  format?: string;
  platform?: string | null;
  views?: number | null;
  clicks?: number;
  orders?: number;
  shop?: string;
  creator?: string;
}

/** The swarm part of a brief: one FLAT price × slots (H12); budget and cap follow. */
export function swarmShape(slots: number, pricePaisa: number, settleDays: number): Record<string, unknown> {
  return {
    pricing_mode: 'SWARM',
    pricing_models: ['FLAT'],
    fixed_terms: { model: 'FLAT', price_paisa: pricePaisa, settle_days: settleDays },
    slots,
    budget_paisa: slots * pricePaisa,
    per_creator_max_paisa: pricePaisa,
  };
}

/** What stops a swarm's price step (`hire.w.problem.*`). */
export function swarmProblems(slots: string, pricePaisa: number | null): string[] {
  const out: string[] = [];
  const n = Number(slots.trim());
  if (!Number.isInteger(n) || n < 2 || n > MAX_SLOTS) out.push('slots');
  if (!pricePaisa || pricePaisa <= 0) out.push('swarmPrice');
  return out;
}

/** A creator may join: a swarm with a free slot, open, eligible, not in it yet. */
export function canJoin(
  o: { swarm?: SwarmView | null; accepting: boolean; reasons: string[] },
  joined: boolean,
): boolean {
  return Boolean(o.swarm) && o.accepting && o.reasons.length === 0 && !joined && (o.swarm?.slots_left ?? 0) > 0;
}

/** Each side's result-card buttons (`app/hires/result_card.py`). */
export function cardActions(
  hire: { side: 'SELLER' | 'CREATOR'; state: string; result_card: string | null },
): ('ask' | 'allow' | 'refuse')[] {
  const measured = hire.state === 'MEASURING' || hire.state === 'SETTLED';
  if (hire.side === 'CREATOR') return measured && (hire.result_card === null) ? ['ask'] : [];
  if (hire.result_card === 'REQUESTED') return ['allow', 'refuse'];
  if (hire.result_card === 'ALLOWED') return ['refuse'];
  return [];
}

/** The headline: orders first (the spec's "sold 47 orders"), else verified views. */
export function cardHeadline(card: ResultCardView): { key: string; n: number } | null {
  if (card.state !== 'ALLOWED') return null;
  if ((card.orders ?? 0) > 0) return { key: 'hire.g.card.orders', n: card.orders ?? 0 };
  if (card.views) return { key: 'hire.g.card.views', n: card.views };
  if ((card.clicks ?? 0) > 0) return { key: 'hire.g.card.clicks', n: card.clicks ?? 0 };
  return null;
}

export const CARD_SIZE = { width: 1080, height: 1350 } as const;

/** Draws the card (portrait 4:5) on a canvas; the page downloads the PNG. */
export function drawResultCard(
  ctx: CanvasRenderingContext2D,
  lines: { headline: string; sub: string; who: string; brand: string },
): void {
  const { width, height } = CARD_SIZE;
  const bg = ctx.createLinearGradient(0, 0, width, height);
  bg.addColorStop(0, '#0f766e');
  bg.addColorStop(1, '#134e4a');
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, width, height);
  ctx.fillStyle = '#ffffff';
  ctx.textBaseline = 'top';
  ctx.font = '600 44px "Hind Siliguri", "Noto Sans Bengali", sans-serif';
  ctx.fillText(lines.brand, 80, 80);
  ctx.font = '700 110px "Hind Siliguri", "Noto Sans Bengali", sans-serif';
  wrap(ctx, lines.headline, 80, 420, width - 160, 128);
  ctx.font = '500 52px "Hind Siliguri", "Noto Sans Bengali", sans-serif';
  wrap(ctx, lines.sub, 80, 820, width - 160, 66);
  ctx.font = '600 48px "Hind Siliguri", "Noto Sans Bengali", sans-serif';
  ctx.fillText(lines.who, 80, height - 150);
}

function wrap(ctx: CanvasRenderingContext2D, text: string, x: number, y: number, max: number, step: number): void {
  let line = '';
  let row = y;
  for (const word of text.split(' ')) {
    const next = line ? `${line} ${word}` : word;
    if (ctx.measureText(next).width > max && line) {
      ctx.fillText(line, x, row);
      line = word;
      row += step;
    } else {
      line = next;
    }
  }
  if (line) ctx.fillText(line, x, row);
}

// -------------------------------------------------------------- strings ---

export const hireGrowthEn = {
  'hire.w.mode.SWARM': 'Swarm: one price, many creators',
  'hire.g.swarmHint': 'Creators who meet your requirements join at this price and start at once. The money for every slot is held when you publish; empty slots come back when applications close.',
  'hire.g.slots': 'Slots',
  'hire.g.slotPrice': 'Price per slot (৳)',
  'hire.g.swarmTotal': 'Held at publish: {total} (price and fee for every slot)',
  'hire.g.slotsLeft': '{left} of {slots} slots left',
  'hire.g.full': 'Every slot is taken',
  'hire.g.join': 'Join at {price}',
  'hire.g.joinHint': 'You are hired and the money is already held. Make the draft by the brief’s date.',
  'hire.g.joined': 'You are in: open the hire',
  'hire.g.slotsTitle': 'Who joined',
  'hire.g.slotState.FILLED': 'Working',
  'hire.g.slotState.RELEASED': 'Gave the slot back',
  'hire.g.money.funded': 'Held at publish',
  'hire.g.money.unassigned': 'For open slots',
  'hire.g.money.refunded': 'Back to your wallet',
  'hire.g.badge.VERIFIED_VIEWS': 'Verified views',
  'hire.g.badge.TOP_RATED': 'Top rated',
  'hire.g.badge.ON_TIME_PRO': 'On-time pro',
  'hire.g.badge.RISING': 'Rising',
  'hire.g.badge.LIVE_SELLER': 'Live seller',
  'hire.g.spotlight': 'Spotlight: rising creators this week',
  'hire.g.spotlightHint': 'New and rising creators with a proven channel. The list changes every week.',
  'hire.g.boards': 'Leaderboards',
  'hire.g.boardsHint': 'This month’s top creators by niche. Only creators who opted in are shown.',
  'hire.g.metric.VIEWS': 'Verified sponsored views',
  'hire.g.metric.SALES': 'Delivered sales',
  'hire.g.niche': 'Niche',
  'hire.g.nicheAll': 'All niches',
  'hire.g.boardEmpty': 'Nobody on this board yet this month.',
  'hire.g.optIn': 'Show me on the leaderboards',
  'hire.g.views': '{n} {n|view|views}',
  'hire.g.card': 'Result card',
  'hire.g.cardHint': 'An image of this hire’s results to share. The seller must agree first.',
  'hire.g.cardAsk': 'Ask the seller',
  'hire.g.cardAllow': 'Allow the result card',
  'hire.g.cardRefuse': 'Do not allow',
  'hire.g.cardState.REQUESTED': 'Waiting for the seller',
  'hire.g.cardState.ALLOWED': 'The seller agreed',
  'hire.g.cardState.REFUSED': 'The seller said no',
  'hire.g.cardDownload': 'Download the image',
  'hire.g.cardNothing': 'There are no verified results to show yet.',
  'hire.g.card.orders': 'This {format} sold {n} {n|order|orders}',
  'hire.g.card.views': 'This {format} got {n} verified views',
  'hire.g.card.clicks': 'This {format} brought {n} {n|click|clicks}',
  'hire.g.cardSub': 'For {shop}, on ecomsbd',
  'hire.w.problem.slots': 'Choose 2 to 200 slots.',
  'hire.w.problem.swarmPrice': 'Set the price per slot.',
};

export const hireGrowthBn: typeof hireGrowthEn = {
  'hire.w.mode.SWARM': 'সোয়ার্ম: এক দামে অনেক ক্রিয়েটর',
  'hire.g.swarmHint': 'শর্ত মেলে এমন ক্রিয়েটররা এই দামে যোগ দেবেন আর সঙ্গে সঙ্গে কাজ শুরু করবেন। পাবলিশ করার সময় সব স্লটের টাকা জমা থাকে; আবেদন বন্ধ হলে খালি স্লটের টাকা ফেরত আসে।',
  'hire.g.slots': 'স্লট',
  'hire.g.slotPrice': 'প্রতি স্লটের দাম (৳)',
  'hire.g.swarmTotal': 'পাবলিশের সময় জমা থাকবে: {total} (সব স্লটের দাম ও ফি)',
  'hire.g.slotsLeft': '{slots}টির মধ্যে {left}টি স্লট খালি',
  'hire.g.full': 'সব স্লট পূর্ণ',
  'hire.g.join': '{price}-এ যোগ দিন',
  'hire.g.joinHint': 'আপনাকে হায়ার করা হবে, টাকা আগেই জমা আছে। ব্রিফের তারিখের মধ্যে ড্রাফট দিন।',
  'hire.g.joined': 'আপনি যোগ দিয়েছেন: হায়ারটি খুলুন',
  'hire.g.slotsTitle': 'কারা যোগ দিয়েছেন',
  'hire.g.slotState.FILLED': 'কাজ করছেন',
  'hire.g.slotState.RELEASED': 'স্লট ছেড়ে দিয়েছেন',
  'hire.g.money.funded': 'পাবলিশের সময় জমা',
  'hire.g.money.unassigned': 'খালি স্লটের জন্য',
  'hire.g.money.refunded': 'আপনার ওয়ালেটে ফেরত',
  'hire.g.badge.VERIFIED_VIEWS': 'যাচাই করা ভিউ',
  'hire.g.badge.TOP_RATED': 'সেরা রেটিং',
  'hire.g.badge.ON_TIME_PRO': 'সময়মতো কাজ',
  'hire.g.badge.RISING': 'উঠতি',
  'hire.g.badge.LIVE_SELLER': 'লাইভ বিক্রেতা',
  'hire.g.spotlight': 'স্পটলাইট: এই সপ্তাহের উঠতি ক্রিয়েটর',
  'hire.g.spotlightHint': 'যাচাই করা চ্যানেলসহ নতুন ও উঠতি ক্রিয়েটর। তালিকা প্রতি সপ্তাহে বদলায়।',
  'hire.g.boards': 'লিডারবোর্ড',
  'hire.g.boardsHint': 'এই মাসে বিষয়ভিত্তিক সেরা ক্রিয়েটর। শুধু যাঁরা রাজি হয়েছেন তাঁরাই দেখাবেন।',
  'hire.g.metric.VIEWS': 'যাচাই করা স্পনসরড ভিউ',
  'hire.g.metric.SALES': 'ডেলিভারি হওয়া বিক্রি',
  'hire.g.niche': 'বিষয়',
  'hire.g.nicheAll': 'সব বিষয়',
  'hire.g.boardEmpty': 'এই মাসে বোর্ডে এখনো কেউ নেই।',
  'hire.g.optIn': 'আমাকে লিডারবোর্ডে দেখান',
  'hire.g.views': '{n} ভিউ',
  'hire.g.card': 'রেজাল্ট কার্ড',
  'hire.g.cardHint': 'শেয়ার করার জন্য এই হায়ারের ফলাফলের ছবি। আগে সেলারের সম্মতি লাগবে।',
  'hire.g.cardAsk': 'সেলারকে জিজ্ঞেস করুন',
  'hire.g.cardAllow': 'রেজাল্ট কার্ডে সম্মতি দিন',
  'hire.g.cardRefuse': 'সম্মতি দেবেন না',
  'hire.g.cardState.REQUESTED': 'সেলারের উত্তরের অপেক্ষায়',
  'hire.g.cardState.ALLOWED': 'সেলার রাজি হয়েছেন',
  'hire.g.cardState.REFUSED': 'সেলার রাজি নন',
  'hire.g.cardDownload': 'ছবি ডাউনলোড করুন',
  'hire.g.cardNothing': 'দেখানোর মতো যাচাই করা ফলাফল এখনো নেই।',
  'hire.g.card.orders': 'এই {format} থেকে {n}টি অর্ডার',
  'hire.g.card.views': 'এই {format} পেয়েছে {n} যাচাই করা ভিউ',
  'hire.g.card.clicks': 'এই {format} থেকে {n}টি ক্লিক',
  'hire.g.cardSub': '{shop}-এর জন্য, ecomsbd-তে',
  'hire.w.problem.slots': '২ থেকে ২০০টি স্লট বেছে নিন।',
  'hire.w.problem.swarmPrice': 'প্রতি স্লটের দাম দিন।',
};
