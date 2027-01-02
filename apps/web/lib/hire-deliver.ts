/**
 * V6 WP-H3.1: what a creator hands in for a hire (spec §2.4-§2.6, §2.9, §2.10.6):
 * drafts, the seller's review, the live link with the disclosure tick, the live
 * check, UGC files. Rules mirror `backend/app/hires/deliverables.py`; the API decides.
 */

import type { HireReview } from './hire-review';
import type { HireView } from './hire-work';

/** `HireDeliverable.state` in the API. */
export const DELIVERABLE_STATES = [
  'DRAFTING', 'IN_REVIEW', 'CHANGES_REQUESTED', 'APPROVED', 'FILES_DELIVERED', 'PUBLISHED', 'LIVE', 'FIX_NEEDED', 'FAILED',
  'REJECTED',
] as const;
export type DeliverableState = (typeof DELIVERABLE_STATES)[number];

/** Formats whose proof needs timestamps (`formats.yaml`: TIMESTAMPS / SEGMENT_TIMESTAMPS). */
export const TIMED_FORMATS: readonly string[] = [
  'MIDROLL_SEGMENT', 'OVERLAY_LOWER_THIRD', 'OVERLAY_CORNER', 'OVERLAY_TOP_BANNER', 'END_CARD', 'LIVE_SHOUTOUT',
];
/** Formats with nothing to publish: the approved files are handed over. */
export const FILE_FORMATS: readonly string[] = ['UGC_ASSET'];
/** Platforms an API can check; the rest are confirmed by the seller (§2.10.6). */
export const API_PLATFORMS: readonly string[] = ['youtube', 'facebook_page', 'instagram', 'tiktok'];
export const MAX_IMAGES = 3;
export const MAX_UPLOAD_BYTES = 20_000_000;

export interface Stamp {
  start_s: number;
  end_s: number;
  label?: string | null;
}

export interface ImageRef {
  key: string;
  url: string;
}

export interface DeliverableView {
  id: string;
  state: DeliverableState;
  format: string;
  platform: string | null;
  draft_url: string | null;
  draft_images: ImageRef[];
  draft_note: string | null;
  draft_submitted_at: string | null;
  review_due_at: string | null;
  revision_count: number;
  revisions_left: number;
  revision_note: string | null;
  timestamps: Stamp[];
  approved_at: string | null;
  approved_by: string | null;
  publish_due_at: string | null;
  late_cancel_from: string | null;
  files_url: string | null;
  published_url: string | null;
  published_at: string | null;
  published_late: boolean;
  keep_live_until: string | null;
  live_check: 'API' | 'SELLER' | null;
  live_check_due_at: string | null;
  fix_by: string | null;
  seller_confirm_due_at: string | null;
  seller_confirmed_at: string | null;
  seller_confirmed_by: string | null;
  evidence: ImageRef[];
}

/** The post's newest API reading (WP-H3.3). */
export interface MetricsView {
  readings: number;
  latest: {
    read_at: string; views: number | null; likes: number | null; comments: number | null; shares?: number | null;
    available: boolean; verified: boolean;
  } | null;
  missing_since: string | null;
  removed_at: string | null;
  under_review: boolean;
}

/** What `settle()` decided, as this side sees it (WP-H3.4). */
export interface SettlementView {
  kind: 'SETTLED' | 'KILL_FEE';
  settled_at: string;
  gross_paisa: number;
  holdback_paisa: number;
  kill_fee_paisa: number;
  views_settle: number | null;
  clicks_verified: number | null;
  recheck_due_at: string | null;
  recheck_state: string | null;
  released_holdback_paisa: number;
  fee_paisa: number;
  refund_paisa?: number;
  net_now_paisa?: number;
}

/** A hire as the detail route answers it: with its deliverable and readings. */
export type HireWithWork = HireView & {
  /** H6.1: both sides' reviews (`lib/hire-review.ts`). */
  review?: HireReview | null;
  deliverable?: DeliverableView | null;
  deliverable_state?: DeliverableState | null;
  metrics?: MetricsView | null;
  settlement?: SettlementView | null;
  dispute?: HireDisputeView | null;
};

export type DeliverAction = 'draft' | 'files' | 'publish' | 'approve' | 'revise' | 'reject' | 'confirm' | 'lateCancel';

const FIRST_DRAFT: readonly string[] = ['FUNDED', 'CONFIRMED', 'IN_PROGRESS', 'REVISION_REQUESTED'];

/** The deliverable buttons a side gets (the hire's own buttons are `hireActions`). */
export function deliverActions(
  hire: Pick<HireView, 'state' | 'side' | 'format'>,
  work: Pick<DeliverableView, 'state' | 'revisions_left' | 'seller_confirm_due_at' | 'seller_confirmed_at' | 'late_cancel_from'> | null,
  now = new Date(),
): DeliverAction[] {
  const files = FILE_FORMATS.includes(hire.format);
  if (hire.side === 'CREATOR') {
    if (FIRST_DRAFT.includes(hire.state)) return ['draft'];
    if (hire.state === 'DRAFT_APPROVED' && work) {
      if (files) return work.state === 'APPROVED' || work.state === 'FILES_DELIVERED' ? ['files'] : [];
      return work.state === 'APPROVED' ? ['publish'] : [];
    }
    if (hire.state === 'PUBLISHED' && work?.state === 'FIX_NEEDED') return ['publish'];
    return [];
  }
  if (!work) return [];
  const out: DeliverAction[] = [];
  if (hire.state === 'DRAFT_SUBMITTED' && work.state === 'IN_REVIEW') {
    out.push('approve');
    out.push(work.revisions_left > 0 ? 'revise' : 'reject');
  }
  if (work.seller_confirm_due_at && !work.seller_confirmed_at && (work.state === 'PUBLISHED' || work.state === 'LIVE')) {
    out.push('confirm');
  }
  if (
    hire.state === 'DRAFT_APPROVED' && work.state === 'APPROVED' && work.late_cancel_from &&
    new Date(work.late_cancel_from).getTime() <= now.getTime()
  ) {
    out.push('lateCancel');
  }
  return out;
}

/** The hire's dispute, as both sides see it (WP-H3.5). */
export interface HireDisputeView {
  id: string;
  kind: string;
  state: string;
  opened_by_side: 'SELLER' | 'CREATOR';
  support_opened: boolean;
  summary: string;
  respond_by: string;
  outcome: string | null;
  resolution_note: string | null;
}

/** What a side may dispute from the hire now (`app/hires/disputes.py` `_PARTY_KINDS`). */
export function disputeKinds(hire: Pick<HireView, 'state' | 'side'>, open: boolean): string[] {
  if (open) return [];
  const measuring = hire.state === 'MEASURING' || hire.state === 'SETTLED';
  if (hire.side === 'SELLER') {
    return [
      ...(measuring || hire.state === 'PUBLISHED' ? ['DELIVERABLE_QUALITY'] : []),
      ...(measuring ? ['METRICS'] : []),
    ];
  }
  return measuring ? ['METRICS'] : [];
}

/** The creator may ask the AI for a script while the work is still to be done. */
export const SCRIPT_STATES: readonly string[] = ['FUNDED', 'CONFIRMED', 'IN_PROGRESS', 'REVISION_REQUESTED'];

/** What the API refuses about timestamps, as its reason codes (`check_timestamps`). */
export function stampProblems(
  format: { proofs: readonly string[]; min_on_screen_seconds: number | null; segment_seconds: readonly [number, number] | null },
  stamps: readonly Stamp[],
): string[] {
  const timed = format.proofs.some((p) => p === 'TIMESTAMPS' || p === 'SEGMENT_TIMESTAMPS');
  if (!stamps.length) return timed ? ['timestamps_required'] : [];
  const problems: string[] = [];
  let total = 0;
  for (const s of stamps) {
    if (s.start_s < 0 || s.end_s <= s.start_s) problems.push('timestamps_order');
    total += Math.max(0, s.end_s - s.start_s);
  }
  if (!timed) return problems;
  if (format.min_on_screen_seconds && total < format.min_on_screen_seconds) problems.push('on_screen_too_short');
  if (format.segment_seconds && (total < format.segment_seconds[0] || total > format.segment_seconds[1])) {
    problems.push('segment_length');
  }
  return problems;
}

/** "1:05" → 65 seconds; "" or nonsense → null. */
export function parseClock(text: string): number | null {
  const parts = text.trim().split(':');
  if (parts.length > 3 || parts.some((p) => !/^\d+$/.test(p))) return null;
  return parts.reduce((total, part) => total * 60 + Number(part), 0);
}

export function clock(seconds: number): string {
  const m = Math.floor(seconds / 60);
  const s = String(seconds % 60).padStart(2, '0');
  return `${m}:${s}`;
}

/** Each platform's own help page on its paid-partnership label (§2.9); WhatsApp has none. */
export const DISCLOSURE_HELP: Record<string, string> = {
  youtube: 'https://support.google.com/youtube/answer/154235',
  facebook_page: 'https://www.facebook.com/business/help/213764212711862',
  facebook_profile: 'https://www.facebook.com/business/help/213764212711862',
  facebook_group: 'https://www.facebook.com/business/help/213764212711862',
  instagram: 'https://help.instagram.com/1109894795810258',
  tiktok: 'https://support.tiktok.com/en/business-and-creator/creator-and-business-accounts/promoting-a-brand-product-or-service',
};

/**
 * Which how-to text a platform gets (`hire.d.disclosureSteps.*`): its own label
 * switch, or a line written into the post where it has none (groups, WhatsApp).
 */
export function disclosureSteps(platform: string | null | undefined): string {
  if (platform === 'facebook_page' || platform === 'facebook_profile') return 'facebook';
  return platform === 'youtube' || platform === 'instagram' || platform === 'tiktok' ? platform : 'text';
}

// -------------------------------------------------------------- strings ---

export const deliverEn = {
  'hire.d.title': 'The work',
  'hire.d.dState.DRAFTING': 'Waiting for the draft',
  'hire.d.dState.IN_REVIEW': 'Draft waiting for review',
  'hire.d.dState.CHANGES_REQUESTED': 'Changes asked for',
  'hire.d.dState.APPROVED': 'Draft approved',
  'hire.d.dState.FILES_DELIVERED': 'Files handed over',
  'hire.d.dState.PUBLISHED': 'Published — being checked',
  'hire.d.dState.LIVE': 'Live',
  'hire.d.dState.FIX_NEEDED': 'Cannot be seen — fix it',
  'hire.d.dState.FAILED': 'Not fixed — in dispute',
  'hire.d.draftLink': 'Draft link (unlisted video, Drive, preview)',
  'hire.d.draftHint': 'A link or up to 3 images. ecomsbd does not keep videos.',
  'hire.d.images': 'Images (up to 3, 20 MB each)',
  'hire.d.addImage': 'Add an image',
  'hire.d.note': 'Note for the seller',
  'hire.d.stamps': 'Where it sits in the video',
  'hire.d.stampsHint': 'Start and end as m:ss, e.g. 1:05 to 1:50.',
  'hire.d.from': 'From',
  'hire.d.to': 'To',
  'hire.d.label': 'What',
  'hire.d.addStamp': 'Add a time',
  'hire.d.removeStamp': 'Remove',
  'hire.d.sendDraft': 'Send the draft',
  'hire.d.round': 'Round {n}',
  'hire.d.revisionsLeft': '{n} change rounds left',
  'hire.d.reviewBy': 'The seller answers by {date}; if not, the draft is approved.',
  'hire.d.askChanges': 'What should change?',
  'hire.d.changesAsked': 'The seller asked:',
  'hire.d.publishFrom': 'Publish from {date}',
  'hire.d.publishBy': 'Publish by {date}',
  'hire.d.lateFrom': 'From {date} the seller may cancel with a full refund.',
  'hire.d.liveLink': 'Link to the live post',
  'hire.d.disclosure': 'The paid partnership / paid promotion label is on.',
  'hire.d.disclosureHelp': 'How to turn the label on',
  'hire.d.disclosureSteps.youtube': 'YouTube Studio → Content → the video → Paid promotion: tick that the video has paid promotion, then Save. In the YouTube Studio app: Content → the video → Edit → Paid promotion → turn it on → Save.',
  'hire.d.disclosureSteps.facebook': 'Post from your Page or professional-mode profile, add the "Paid partnership" label and tag the shop\'s Page as the business partner. No such option? Turn on Meta\'s branded content tools for your Page first.',
  'hire.d.disclosureSteps.instagram': 'Once: your profile → Menu → Business or Creator tools → Branded content → set up the tools. Then, on the screen where you share, turn on "Add paid partnership label" and pick the shop.',
  'hire.d.disclosureSteps.tiktok': 'Before you post: More options → turn on "Disclose post content" → choose "Branded content", so the post shows "Paid partnership".',
  'hire.d.disclosureSteps.text': 'This place has no label switch: write "Paid partnership" (or #ad) at the start of the post, where viewers see it first.',
  'hire.d.disclosureNote': 'Menu names can differ between app versions; the help page has the latest steps.',
  'hire.d.screenshots': 'Screenshots (up to 3)',
  'hire.d.screenshotsHint': 'This platform has no API: the seller checks the post, so add screenshots.',
  'hire.d.publishNow': 'Publish',
  'hire.d.fixBy': 'Fix it by {date}, or it goes to a dispute.',
  'hire.d.checkApi': 'An API reading checks the post one hour after you publish.',
  'hire.d.checkSeller': 'The seller confirms the post by {date}; if not, it counts as confirmed.',
  'hire.d.keepLive': 'Keep it up until {date}.',
  'hire.d.late': 'Published late',
  'hire.d.filesLink': 'Link to the final files',
  'hire.d.sendFiles': 'Hand over the files',
  'hire.d.action.approve': 'Approve the draft',
  'hire.d.action.revise': 'Ask for changes',
  'hire.d.action.confirm': 'The post is up as agreed',
  'hire.d.action.lateCancel': 'Cancel: not published in time',
  'hire.d.views': '{n} {n|view|views}',
  'hire.d.likes': '{n} {n|like|likes}',
  'hire.d.readAt': 'read {date}',
  'hire.d.verified': 'Verified views ✓',
  'hire.d.testViews': 'Test mode (TikTok Sandbox)',
  'hire.d.counts': 'Likes {likes} · Comments {comments} · Shares {shares}',
  'hire.d.underReview': 'Views are being checked by support',
  'hire.d.missingSince': 'The post cannot be seen since {date}',
  'hire.d.dState.REJECTED': 'Rejected — kill fee paid',
  'hire.d.action.reject': 'Reject (pays the kill fee)',
  'hire.d.rejectHint': 'Every change round is used. Rejecting pays the creator 30 % of the flat price and returns the rest.',
  'hire.d.settled': 'Settlement',
  'hire.d.gross': 'Earned',
  'hire.d.held': 'Held until the recheck',
  'hire.d.paidNow': 'Paid now (after fees)',
  'hire.d.fee': 'Fee',
  'hire.d.refund': 'Back to your wallet',
  'hire.d.killFee': 'Kill fee',
  'hire.d.recheckOn': 'Recheck on {date}',
  'hire.d.recheck.RELEASED': 'Held part paid',
  'hire.d.recheck.REDUCED': 'Held part reduced (views fell)',
  'hire.d.recheck.REFUNDED': 'Held part returned to the seller',
  'hire.d.recheck.HELD_FOR_DISPUTE': 'Held part waits for a dispute',
  'hire.d.recheck.NOTHING_HELD': 'Nothing held',
  'hire.d.dispute': 'Dispute',
  'hire.d.disputeOpen': 'Open a dispute',
  'hire.d.disputeHint': 'The hire’s money stays held until support decides.',
  'hire.d.disputeHintDirect': 'ecomsbd does not hold this money. Support decides what is owed, and you settle it between you.',
  'hire.d.disputeWhat': 'What went wrong?',
  'hire.d.disputeSend': 'Send to support',
  'hire.d.disputeBy': 'The other side answers by {date}.',
  'hire.d.disputeOutcome': 'Decided: {outcome}',
  'hire.d.aiScript': 'Write a script with AI',
  'hire.d.aiScriptLength': 'Length',
  'hire.d.aiReview': 'Make my notes clear with AI',
  'hire.d.aiOff': 'AI help is not available now; write it yourself.',
  'hire.d.dash.title': 'Results',
  'hire.d.dash.hint': 'Verified views, clicks on each hire’s link, orders and spend.',
  'hire.d.dash.views': 'Views',
  'hire.d.dash.clicks': 'Clicks',
  'hire.d.dash.orders': 'Orders',
  'hire.d.dash.spent': 'Spent',
  'hire.d.dash.committed': 'Committed',
  'hire.d.dash.perThousand': 'Per 1,000 views',
  'hire.d.dash.perClick': 'Per click',
  'hire.d.dash.perOrder': 'Per order',
  'hire.d.dash.total': 'All hires',
  'hire.d.dash.none': 'Results show here once a hire is paid for.',
  'hire.d.reason.timestamps_required': 'Add where the segment or overlay sits.',
  'hire.d.reason.on_screen_too_short': 'It is on screen too briefly for this format.',
  'hire.d.reason.segment_length': 'The segment is too short or too long for this format.',
  'hire.d.reason.timestamps_order': 'Each time must end after it starts.',
  'hire.d.reason.not_your_channel': 'This post is not on a channel you have proven.',
  'hire.d.reason.window_not_open': 'The brief’s publish window has not opened yet.',
  'hire.d.reason.revisions_used': 'Every change round is used.',
};

export const deliverBn: typeof deliverEn = {
  'hire.d.title': 'কাজ',
  'hire.d.dState.DRAFTING': 'ড্রাফটের অপেক্ষায়',
  'hire.d.dState.IN_REVIEW': 'ড্রাফট দেখার অপেক্ষায়',
  'hire.d.dState.CHANGES_REQUESTED': 'বদল চাওয়া হয়েছে',
  'hire.d.dState.APPROVED': 'ড্রাফট অনুমোদিত',
  'hire.d.dState.FILES_DELIVERED': 'ফাইল দেওয়া হয়েছে',
  'hire.d.dState.PUBLISHED': 'পোস্ট হয়েছে — যাচাই হচ্ছে',
  'hire.d.dState.LIVE': 'লাইভ',
  'hire.d.dState.FIX_NEEDED': 'দেখা যাচ্ছে না — ঠিক করুন',
  'hire.d.dState.FAILED': 'ঠিক হয়নি — অভিযোগ খোলা হয়েছে',
  'hire.d.draftLink': 'ড্রাফটের লিংক (আনলিস্টেড ভিডিও, ড্রাইভ, প্রিভিউ)',
  'hire.d.draftHint': 'একটি লিংক বা সর্বোচ্চ ৩টি ছবি। ecomsbd ভিডিও রাখে না।',
  'hire.d.images': 'ছবি (সর্বোচ্চ ৩টি, প্রতিটি ২০ MB)',
  'hire.d.addImage': 'ছবি যোগ করুন',
  'hire.d.note': 'সেলারের জন্য নোট',
  'hire.d.stamps': 'ভিডিওর কোথায় আছে',
  'hire.d.stampsHint': 'শুরু ও শেষ m:ss হিসেবে, যেমন 1:05 থেকে 1:50।',
  'hire.d.from': 'থেকে',
  'hire.d.to': 'পর্যন্ত',
  'hire.d.label': 'কী',
  'hire.d.addStamp': 'সময় যোগ করুন',
  'hire.d.removeStamp': 'বাদ দিন',
  'hire.d.sendDraft': 'ড্রাফট পাঠান',
  'hire.d.round': 'রাউন্ড {n}',
  'hire.d.revisionsLeft': 'আরও {n} বার বদল চাওয়া যাবে',
  'hire.d.reviewBy': 'সেলার {date}-এর মধ্যে জানাবেন; না জানালে অনুমোদিত হবে।',
  'hire.d.askChanges': 'কী বদলাতে হবে?',
  'hire.d.changesAsked': 'সেলার চেয়েছেন:',
  'hire.d.publishFrom': '{date} থেকে পোস্ট করুন',
  'hire.d.publishBy': '{date}-এর মধ্যে পোস্ট করুন',
  'hire.d.lateFrom': '{date} থেকে সেলার পুরো টাকা ফেরত নিয়ে বাতিল করতে পারবেন।',
  'hire.d.liveLink': 'লাইভ পোস্টের লিংক',
  'hire.d.disclosure': 'পেইড পার্টনারশিপ / পেইড প্রোমোশন লেবেল চালু আছে।',
  'hire.d.disclosureHelp': 'লেবেল কীভাবে চালু করবেন',
  'hire.d.disclosureSteps.youtube': 'YouTube Studio → Content → ভিডিওটি → Paid promotion: ভিডিওতে পেইড প্রোমোশন আছে, এই বক্সে টিক দিয়ে Save করুন। YouTube Studio অ্যাপে: Content → ভিডিও → Edit → Paid promotion → চালু করুন → Save।',
  'hire.d.disclosureSteps.facebook': 'পেজ বা প্রফেশনাল মোডের প্রোফাইল থেকে পোস্ট করুন, "Paid partnership" লেবেল যোগ করে শপের পেজকে বিজনেস পার্টনার হিসেবে ট্যাগ করুন। অপশনটি না দেখলে আগে পেজে Meta-র branded content টুল চালু করুন।',
  'hire.d.disclosureSteps.instagram': 'একবারই: প্রোফাইল → Menu → Business বা Creator tools → Branded content → টুল সেটআপ করুন। তারপর শেয়ার করার স্ক্রিনে "Add paid partnership label" চালু করে শপকে বেছে নিন।',
  'hire.d.disclosureSteps.tiktok': 'পোস্ট করার আগে: More options → "Disclose post content" চালু করুন → "Branded content" বেছে নিন, তাহলে পোস্টে "Paid partnership" দেখাবে।',
  'hire.d.disclosureSteps.text': 'এখানে লেবেলের সুইচ নেই: পোস্টের শুরুতেই "পেইড পার্টনারশিপ" (বা #ad) লিখে দিন, যাতে দর্শক প্রথমেই দেখেন।',
  'hire.d.disclosureNote': 'অ্যাপের ভার্সন ভেদে মেনুর নাম আলাদা হতে পারে; সর্বশেষ ধাপ হেল্প পেজে আছে।',
  'hire.d.screenshots': 'স্ক্রিনশট (সর্বোচ্চ ৩টি)',
  'hire.d.screenshotsHint': 'এই প্ল্যাটফর্মে API নেই: সেলার পোস্ট দেখবেন, তাই স্ক্রিনশট দিন।',
  'hire.d.publishNow': 'পোস্ট জমা দিন',
  'hire.d.fixBy': '{date}-এর মধ্যে ঠিক করুন, নইলে অভিযোগ খোলা হবে।',
  'hire.d.checkApi': 'পোস্ট করার এক ঘণ্টা পর API দিয়ে যাচাই হবে।',
  'hire.d.checkSeller': 'সেলার {date}-এর মধ্যে নিশ্চিত করবেন; না করলে নিশ্চিত ধরা হবে।',
  'hire.d.keepLive': '{date} পর্যন্ত পোস্ট রেখে দিন।',
  'hire.d.late': 'দেরিতে পোস্ট হয়েছে',
  'hire.d.filesLink': 'চূড়ান্ত ফাইলের লিংক',
  'hire.d.sendFiles': 'ফাইল দিন',
  'hire.d.action.approve': 'ড্রাফট অনুমোদন করুন',
  'hire.d.action.revise': 'বদল চান',
  'hire.d.action.confirm': 'পোস্ট কথামতো আছে',
  'hire.d.action.lateCancel': 'বাতিল: সময়মতো পোস্ট হয়নি',
  'hire.d.views': '{n} ভিউ',
  'hire.d.likes': '{n}টি লাইক',
  'hire.d.readAt': '{date}-এ পড়া',
  'hire.d.verified': 'যাচাই করা ভিউ ✓',
  'hire.d.testViews': 'টেস্ট মোড (TikTok Sandbox)',
  'hire.d.counts': 'লাইক {likes} · কমেন্ট {comments} · শেয়ার {shares}',
  'hire.d.underReview': 'সাপোর্ট ভিউ যাচাই করছে',
  'hire.d.missingSince': '{date} থেকে পোস্টটি দেখা যাচ্ছে না',
  'hire.d.dState.REJECTED': 'বাতিল — কিল ফি দেওয়া হয়েছে',
  'hire.d.action.reject': 'বাতিল করুন (কিল ফি দিতে হবে)',
  'hire.d.rejectHint': 'সব বদলের রাউন্ড শেষ। বাতিল করলে ক্রিয়েটর ফ্ল্যাট দামের ৩০% পাবেন, বাকিটা আপনার ওয়ালেটে ফেরত আসবে।',
  'hire.d.settled': 'হিসাব',
  'hire.d.gross': 'আয়',
  'hire.d.held': 'পুনর্যাচাই পর্যন্ত রাখা',
  'hire.d.paidNow': 'এখন দেওয়া হলো (ফি বাদে)',
  'hire.d.fee': 'ফি',
  'hire.d.refund': 'আপনার ওয়ালেটে ফেরত',
  'hire.d.killFee': 'কিল ফি',
  'hire.d.recheckOn': '{date}-এ পুনর্যাচাই',
  'hire.d.recheck.RELEASED': 'রাখা অংশ দেওয়া হয়েছে',
  'hire.d.recheck.REDUCED': 'রাখা অংশ কমেছে (ভিউ কমেছে)',
  'hire.d.recheck.REFUNDED': 'রাখা অংশ সেলারকে ফেরত',
  'hire.d.recheck.HELD_FOR_DISPUTE': 'রাখা অংশ অভিযোগের সিদ্ধান্তের অপেক্ষায়',
  'hire.d.recheck.NOTHING_HELD': 'কিছু রাখা হয়নি',
  'hire.d.dispute': 'অভিযোগ',
  'hire.d.disputeOpen': 'অভিযোগ করুন',
  'hire.d.disputeHint': 'সাপোর্টের সিদ্ধান্ত পর্যন্ত হায়ারের টাকা আটকে থাকবে।',
  'hire.d.disputeHintDirect': 'এই টাকা ecomsbd-এর কাছে নেই। কার কত পাওনা সাপোর্ট ঠিক করে দেবে, লেনদেন আপনারা নিজেরা করবেন।',
  'hire.d.disputeWhat': 'কী সমস্যা হয়েছে?',
  'hire.d.disputeSend': 'সাপোর্টে পাঠান',
  'hire.d.disputeBy': 'অন্য পক্ষ {date}-এর মধ্যে উত্তর দেবেন।',
  'hire.d.disputeOutcome': 'সিদ্ধান্ত: {outcome}',
  'hire.d.aiScript': 'AI দিয়ে স্ক্রিপ্ট লিখুন',
  'hire.d.aiScriptLength': 'দৈর্ঘ্য',
  'hire.d.aiReview': 'AI দিয়ে নোট পরিষ্কার করুন',
  'hire.d.aiOff': 'এখন AI সাহায্য নেই; নিজে লিখুন।',
  'hire.d.dash.title': 'ফলাফল',
  'hire.d.dash.hint': 'যাচাই করা ভিউ, প্রতিটি হায়ারের লিংকে ক্লিক, অর্ডার ও খরচ।',
  'hire.d.dash.views': 'ভিউ',
  'hire.d.dash.clicks': 'ক্লিক',
  'hire.d.dash.orders': 'অর্ডার',
  'hire.d.dash.spent': 'খরচ',
  'hire.d.dash.committed': 'আটকে রাখা',
  'hire.d.dash.perThousand': 'প্রতি ১,০০০ ভিউ',
  'hire.d.dash.perClick': 'প্রতি ক্লিক',
  'hire.d.dash.perOrder': 'প্রতি অর্ডার',
  'hire.d.dash.total': 'সব হায়ার',
  'hire.d.dash.none': 'টাকা দেওয়া হলে এখানে ফলাফল দেখাবে।',
  'hire.d.reason.timestamps_required': 'সেগমেন্ট বা ওভারলে কোথায় আছে লিখুন।',
  'hire.d.reason.on_screen_too_short': 'এই ফরম্যাটের জন্য স্ক্রিনে খুব কম সময় আছে।',
  'hire.d.reason.segment_length': 'এই ফরম্যাটের জন্য সেগমেন্ট খুব ছোট বা বড়।',
  'hire.d.reason.timestamps_order': 'প্রতিটি সময় শুরুর পরে শেষ হতে হবে।',
  'hire.d.reason.not_your_channel': 'এই পোস্ট আপনার যাচাই করা চ্যানেলে নেই।',
  'hire.d.reason.window_not_open': 'ব্রিফের পোস্ট করার সময় এখনো শুরু হয়নি।',
  'hire.d.reason.revisions_used': 'সব বদলের রাউন্ড শেষ।',
};
