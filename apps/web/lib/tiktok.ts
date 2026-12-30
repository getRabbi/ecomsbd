import type { NetLocale } from './network';

/**
 * TikTok in the workstation: a creator's connected accounts, choosing videos, and how one
 * video is doing. Types mirror `/v1/social/tiktok*`, `/v1/portfolio/{id}/performance` and
 * `/v1/hires/{id}/performance`. A number that is `null` is one TikTok did not give: it is
 * shown as "—", never as 0.
 */

export interface TikTokProfile {
  channel_row_id: string;
  display_name: string | null;
  username: string | null;
  avatar_url: string | null;
  bio: string | null;
  is_verified: boolean | null;
  followers: number | null;
  following: number | null;
  likes_total: number | null;
  video_count: number | null;
  profile_url: string | null;
  read_at: string | null;
}

export interface TikTokAccount {
  id: string;
  status: 'LIVE' | 'EXPIRED';
  sandbox: boolean;
  scopes: string[];
  missing_scopes: string[];
  last_synced_at: string | null;
  last_error: string | null;
  connected_at: string;
  profile: TikTokProfile | null;
}

export interface TikTokOverview {
  available: boolean;
  reason: string | null;
  sandbox: boolean;
  scopes: string[];
  accounts: TikTokAccount[];
}

export interface TikTokVideo {
  video_id: string;
  url: string;
  title: string | null;
  cover_url: string | null;
  published_at: string | null;
  duration_seconds: number | null;
  views: number | null;
  likes: number | null;
  comments: number | null;
  shares: number | null;
  read_at: string;
  /** Already in the portfolio. */
  item_id: string | null;
}

export interface ViewPoint {
  read_at: string;
  views: number | null;
  likes: number | null;
  comments: number | null;
  shares: number | null;
}

export type HealthStatus = 'FRESH' | 'STALE' | 'WAITING' | 'UNAVAILABLE' | 'DISCONNECTED';

export interface TikTokSales {
  clicks: number;
  clicks_human: number;
  orders: number;
  orders_confirmed: number;
  conversion_bps: number | null;
  revenue_paisa: number;
  commission_paisa: number;
  spent_paisa: number;
  committed_paisa: number;
  roi_bps: number | null;
}

export interface Performance {
  video: {
    content_id: string | null;
    url: string | null;
    title: string | null;
    published_at: string | null;
    duration_seconds: number | null;
    cover_url: string | null;
    available: boolean;
  };
  tiktok: (ViewPoint & { sandbox: boolean }) | null;
  derived: {
    engagement_bps: number | null;
    views_since_previous: number | null;
    previous_read_at: string | null;
    views_24h: number | null;
    views_7d: number | null;
  };
  series: ViewPoint[];
  health: { status: HealthStatus; followed: boolean; every_minutes: number | null; next_read_at: string | null };
  /** Only for the shop of a hire: why TikTok's numbers are not shown to it. */
  withheld?: string | null;
  /** Only on a hire: why its money waits for a person. */
  money_held?: string | null;
  /** Only for the shop, and only when a link, code or commission could count a sale. */
  sales?: TikTokSales | null;
}

const lang = (locale: NetLocale) => (locale === 'bn' ? 'bn-BD' : 'en-GB');

/** A number TikTok gave, or a dash. */
export function given(value: number | null | undefined, locale: NetLocale): string {
  return typeof value === 'number' ? new Intl.NumberFormat(lang(locale)).format(value) : '—';
}

export function signed(value: number | null, locale: NetLocale): string {
  if (value === null) return '—';
  return `${value > 0 ? '+' : ''}${new Intl.NumberFormat(lang(locale)).format(value)}`;
}

export function percentOf(bps: number | null, locale: NetLocale): string {
  if (bps === null) return '—';
  return `${new Intl.NumberFormat(lang(locale), { maximumFractionDigits: 2 }).format(bps / 100)}%`;
}

/** "29 Dec, 3:05 pm", Dhaka time: a reading is only as good as its time. */
export function whenLine(iso: string | null, locale: NetLocale): string {
  if (!iso) return '—';
  return new Intl.DateTimeFormat(lang(locale), {
    day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', hour12: true, timeZone: 'Asia/Dhaka',
  }).format(new Date(iso));
}

/** Seconds as "0:21" or "1:02:05". TikTok sends 0 for a photo post: that has no length. */
export function lengthLine(seconds: number | null): string | null {
  if (seconds === null || seconds <= 0) return null;
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = String(seconds % 60).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${s}` : `${m}:${s}`;
}

/** TikTok's counts are TikTok's word, read through its API: ecomsbd does not verify them. */
export function viewsLabel(platform: string, level: string): 'tt.testViews' | 'tt.views' | 'hire.pf.views' {
  if (level === 'T2') return 'tt.testViews';
  return platform === 'tiktok' ? 'tt.views' : 'hire.pf.views';
}

const HOSTS = ['tiktok.com', 'www.tiktok.com', 'm.tiktok.com', 'vm.tiktok.com', 'vt.tiktok.com'];

/** Which platform a pasted video link is for. Only the host decides; the API checks the rest. */
export function linkPlatform(link: string): 'tiktok' | 'youtube' {
  try {
    const url = new URL(/^https?:\/\//i.test(link.trim()) ? link.trim() : `https://${link.trim()}`);
    return HOSTS.includes(url.hostname.toLowerCase()) ? 'tiktok' : 'youtube';
  } catch {
    return 'youtube';
  }
}

/** TikTok's own player page for a video id. */
export function playerUrl(contentId: string | null): string | null {
  return contentId && /^\d{8,25}$/.test(contentId) ? `https://www.tiktok.com/player/v1/${contentId}?rel=0` : null;
}

/** Only an https link from TikTok is ever put in an `src` or `href`. */
export function safeUrl(url: string | null | undefined): string | null {
  return url && url.startsWith('https://') ? url : null;
}

/** The string for a refusal that has a clear next step; `null` leaves it to the API's words. */
export function tiktokProblem(error: unknown): TikTokKey | null {
  const details = (error as { details?: { reason?: unknown } | null } | null)?.details;
  const reason = details?.reason;
  if (reason === 'SOCIAL_SCOPE_MISSING') return 'tt.err.scope';
  if (reason === 'SOCIAL_TOKEN_EXPIRED' || reason === 'CONNECTION_NOT_LIVE' || reason === 'NOT_CONNECTED') return 'tt.err.again';
  if (reason === 'RATE_LIMITED' || reason === 'NETWORK' || String(reason ?? '').startsWith('HTTP_')) return 'tt.err.later';
  return null;
}

export interface ChartPoint {
  x: number;
  y: number;
  point: ViewPoint & { views: number };
}

/** The views line in a `width` × `height` box: time across, views up from the lowest reading. */
export function plot(series: readonly ViewPoint[], width: number, height: number): { points: ChartPoint[]; low: number; high: number } {
  const known = series.filter((p): p is ViewPoint & { views: number } => p.views !== null);
  if (!known.length) return { points: [], low: 0, high: 0 };
  const times = known.map((p) => new Date(p.read_at).getTime());
  const views = known.map((p) => p.views);
  const [from, to] = [Math.min(...times), Math.max(...times)];
  const [low, high] = [Math.min(...views), Math.max(...views)];
  return {
    low,
    high,
    points: known.map((point, i) => ({
      x: to === from ? width / 2 : (((times[i] ?? from) - from) / (to - from)) * width,
      y: high === low ? height / 2 : height - ((point.views - low) / (high - low)) * height,
      point,
    })),
  };
}

export const tiktokEn = {
  'tt.title': 'TikTok',
  'tt.sandbox': 'Test mode (TikTok Sandbox)',
  'tt.sandboxNote': 'This workspace uses TikTok’s Sandbox. Its numbers are for testing: they never move money and nobody outside sees them.',
  'tt.off': 'We are opening TikTok to creators step by step, and it is not open for this workspace yet. You can still work with fixed prices there.',
  'tt.lead': 'Connect your TikTok account to show your own videos and their numbers here.',
  'tt.connect': 'Connect TikTok',
  'tt.another': 'Connect another TikTok account',
  'tt.reads': 'What TikTok will ask you to allow',
  'tt.scope.user.info.basic': 'Your name and profile picture, to show which account is connected',
  'tt.scope.user.info.profile': 'Your @username, bio, verified badge and profile link',
  'tt.scope.user.info.stats': 'Your follower, following, like and video counts',
  'tt.scope.video.list': 'Your public videos and their views, likes, comments and shares',
  'tt.use': 'We only read. We never post, comment or send messages, and we cannot see private videos or your password.',
  'tt.store': 'Only the videos you choose are kept here. They show on your ecomsbd profile with their views, next to your account’s name, link and follower count; you can hide or remove them. If you hand in a TikTok video for a paid job, that shop gets its link; TikTok’s numbers are not shown to the shop.',
  'tt.leave': 'You can disconnect here at any time. Then ecomsbd gives up its access at TikTok and deletes this account’s data.',
  'tt.privacy': 'Privacy Policy',
  'tt.verified': 'Verified by TikTok',
  'tt.live': 'Connected',
  'tt.expired': 'Connect again',
  'tt.expiredNote': 'TikTok no longer accepts this connection. Connect again to go on reading new numbers. The old numbers are kept.',
  'tt.missing': 'You left these out, so they are not shown:',
  'tt.followers': 'Followers',
  'tt.following': 'Following',
  'tt.likesTotal': 'Total likes',
  'tt.videosTotal': 'Videos',
  'tt.profile': 'Open TikTok profile',
  'tt.synced': 'Last read from TikTok: {time}',
  'tt.refresh': 'Refresh',
  'tt.refreshed': 'Read again from TikTok.',
  'tt.reconnect': 'Connect again',
  'tt.disconnect': 'Disconnect',
  'tt.sure': 'Disconnect this TikTok account? Its videos leave your portfolio, and paid posts that are still being measured stop getting new numbers.',
  'tt.yes': 'Yes, disconnect',
  'tt.no': 'Keep it',
  'tt.finishing': 'Finishing the connection…',
  'tt.result.connected': 'TikTok is connected. Now choose the videos you want in your portfolio.',
  'tt.result.claimed': 'This TikTok account is already connected to another ecomsbd workspace. Disconnect it there first.',
  'tt.choose': 'Choose videos',
  'tt.pick.title': 'Your public TikTok videos',
  'tt.pick.hint': 'Tick the ones you want in your portfolio. The others are not saved.',
  'tt.pick.add': 'Add {n} to portfolio',
  'tt.pick.more': 'Show more',
  'tt.pick.have': 'In your portfolio',
  'tt.pick.empty': 'No public videos on this account yet.',
  'tt.pick.added': '{n} added to your portfolio.',
  'tt.pick.missing': '{n} could not be added: no longer public.',
  'tt.linkHint': 'A YouTube or TikTok link to your own video.',
  'tt.linkHintTiktok': 'A link to a public video of the TikTok account you connected.',
  'tt.linkHintYoutube': 'TikTok videos: connect your account above first.',
  'tt.remove': 'Remove',
  'tt.numbers': 'Numbers',
  'tt.testViews': 'test views',
  'tt.views': 'views',
  'tt.post': 'Post without a caption',
  'tt.perf.title': 'TikTok numbers',
  'tt.perf.from': 'From TikTok, read {time}.',
  'tt.perf.none': 'No reading yet. The first numbers come within a few minutes.',
  'tt.perf.withheld': 'TikTok’s numbers are not shown to shops: TikTok has not agreed to it. Open the post on TikTok to see it.',
  'tt.perf.views': 'Views',
  'tt.perf.likes': 'Likes',
  'tt.perf.comments': 'Comments',
  'tt.perf.shares': 'Shares',
  'tt.perf.derived': 'Worked out by ecomsbd from these numbers',
  'tt.perf.rate': 'Engagement',
  'tt.perf.engagement': 'Engagement (likes + comments + shares ÷ views)',
  'tt.perf.previous': 'Views since the reading before',
  'tt.perf.day': 'Views in the last 24 hours',
  'tt.perf.week': 'Views in the last 7 days',
  'tt.perf.every': 'Read about every {n} minutes. TikTok’s own counts can be behind.',
  'tt.perf.nightly': 'This video is read once a night.',
  'tt.perf.open': 'Open on TikTok',
  'tt.perf.play': 'Play here',
  'tt.perf.published': 'Published {time}',
  'tt.perf.chart': 'Views over time',
  'tt.perf.table': 'Show as a table',
  'tt.perf.time': 'Read at',
  'tt.health.STALE': 'These numbers are old: the last reading worked at {time}.',
  'tt.health.UNAVAILABLE': 'TikTok no longer returns this video. It may be private or deleted. The last numbers are kept.',
  'tt.health.DISCONNECTED': 'The TikTok account is not connected now, so no new numbers come.',
  'tt.sales.title': 'Sales from this job’s link and code',
  'tt.sales.note': 'Counted from your own orders, not from TikTok views.',
  'tt.sales.clicks': 'Clicks on the link',
  'tt.sales.orders': 'Orders',
  'tt.sales.confirmed': 'Completed',
  'tt.sales.conversion': 'Orders per click',
  'tt.sales.revenue': 'Order value',
  'tt.sales.commission': 'Creator commission',
  'tt.sales.cost': 'Paid or committed for the job',
  'tt.sales.roi': 'Order value over cost (not profit)',
  'tt.held.SANDBOX': 'Test mode: this job does not settle by itself, so no money moves.',
  'tt.held.TIKTOK_APP_APPROVAL_REQUIRED': 'Paying by TikTok views is not open yet. This job waits for support.',
  'tt.handIn': 'Hand in a video from the TikTok account you connected. The shop gets this link; TikTok’s numbers are not shown to the shop.',
  'tt.err.scope': 'You did not allow this on TikTok. Connect again and leave that permission on.',
  'tt.err.again': 'TikTok ended this connection. Connect again.',
  'tt.err.later': 'TikTok did not answer just now. Your last numbers are kept. Try again in a few minutes.',
};

export type TikTokKey = keyof typeof tiktokEn;

export const tiktokBn: typeof tiktokEn = {
  'tt.title': 'TikTok',
  'tt.sandbox': 'টেস্ট মোড (TikTok Sandbox)',
  'tt.sandboxNote': 'এই ওয়ার্কস্পেস TikTok-এর Sandbox ব্যবহার করছে। এর সংখ্যা শুধু পরীক্ষার জন্য: এতে কোনো টাকা নড়ে না, বাইরের কেউ দেখেও না।',
  'tt.off': 'TikTok ক্রিয়েটরদের জন্য ধাপে ধাপে চালু হচ্ছে, এই ওয়ার্কস্পেসে এখনো চালু হয়নি। ততদিন সেখানে নির্দিষ্ট দামে কাজ করতে পারবেন।',
  'tt.lead': 'আপনার TikTok অ্যাকাউন্ট কানেক্ট করুন, তাহলে নিজের ভিডিও ও তার সংখ্যা এখানে দেখাতে পারবেন।',
  'tt.connect': 'TikTok কানেক্ট করুন',
  'tt.another': 'আরেকটি TikTok অ্যাকাউন্ট কানেক্ট করুন',
  'tt.reads': 'TikTok আপনার কাছে যেসব অনুমতি চাইবে',
  'tt.scope.user.info.basic': 'আপনার নাম ও প্রোফাইল ছবি, কোন অ্যাকাউন্ট কানেক্ট হলো তা দেখাতে',
  'tt.scope.user.info.profile': 'আপনার @username, বায়ো, ভেরিফায়েড ব্যাজ ও প্রোফাইল লিংক',
  'tt.scope.user.info.stats': 'আপনার ফলোয়ার, ফলোয়িং, লাইক ও ভিডিওর সংখ্যা',
  'tt.scope.video.list': 'আপনার পাবলিক ভিডিও এবং সেগুলোর ভিউ, লাইক, কমেন্ট ও শেয়ার',
  'tt.use': 'আমরা শুধু পড়ি। কখনো পোস্ট, কমেন্ট বা মেসেজ করি না। প্রাইভেট ভিডিও বা পাসওয়ার্ড দেখতে পাই না।',
  'tt.store': 'আপনি যে ভিডিও বেছে নেন, শুধু সেগুলোই এখানে থাকে। সেগুলো ভিউসহ আপনার ecomsbd প্রোফাইলে দেখা যায়, সাথে থাকে অ্যাকাউন্টের নাম, লিংক ও ফলোয়ার সংখ্যা; চাইলে লুকাতে বা সরাতে পারবেন। পেইড কাজের জন্য TikTok ভিডিও জমা দিলে ওই শপ তার লিংক পায়; TikTok-এর সংখ্যা শপকে দেখানো হয় না।',
  'tt.leave': 'যেকোনো সময় এখান থেকে ডিসকানেক্ট করতে পারবেন। তখন ecomsbd TikTok-এ নিজের অনুমতি ছেড়ে দেয় এবং এই অ্যাকাউন্টের ডেটা মুছে ফেলে।',
  'tt.privacy': 'গোপনীয়তা নীতি',
  'tt.verified': 'TikTok-এ ভেরিফায়েড',
  'tt.live': 'কানেক্টেড',
  'tt.expired': 'আবার কানেক্ট করুন',
  'tt.expiredNote': 'TikTok এই কানেকশন আর নিচ্ছে না। নতুন সংখ্যা পেতে আবার কানেক্ট করুন। আগের সংখ্যা রাখা আছে।',
  'tt.missing': 'এগুলোর অনুমতি দেননি, তাই দেখানো হচ্ছে না:',
  'tt.followers': 'ফলোয়ার',
  'tt.following': 'ফলোয়িং',
  'tt.likesTotal': 'মোট লাইক',
  'tt.videosTotal': 'ভিডিও',
  'tt.profile': 'TikTok প্রোফাইল খুলুন',
  'tt.synced': 'TikTok থেকে শেষ পড়া হয়েছে: {time}',
  'tt.refresh': 'রিফ্রেশ করুন',
  'tt.refreshed': 'TikTok থেকে আবার পড়া হয়েছে।',
  'tt.reconnect': 'আবার কানেক্ট করুন',
  'tt.disconnect': 'ডিসকানেক্ট করুন',
  'tt.sure': 'এই TikTok অ্যাকাউন্ট ডিসকানেক্ট করবেন? এর ভিডিওগুলো পোর্টফোলিও থেকে চলে যাবে, আর যেসব পেইড পোস্টের হিসাব চলছে সেগুলোতে নতুন সংখ্যা আসবে না।',
  'tt.yes': 'হ্যাঁ, ডিসকানেক্ট করুন',
  'tt.no': 'থাক',
  'tt.finishing': 'কানেকশন শেষ করা হচ্ছে…',
  'tt.result.connected': 'TikTok কানেক্ট হয়েছে। এবার পোর্টফোলিওতে যে ভিডিওগুলো চান সেগুলো বাছুন।',
  'tt.result.claimed': 'এই TikTok অ্যাকাউন্ট আরেকটি ecomsbd ওয়ার্কস্পেসে কানেক্ট করা আছে। আগে সেখান থেকে ডিসকানেক্ট করুন।',
  'tt.choose': 'ভিডিও বাছুন',
  'tt.pick.title': 'আপনার পাবলিক TikTok ভিডিও',
  'tt.pick.hint': 'পোর্টফোলিওতে যেগুলো চান সেগুলোতে টিক দিন। বাকিগুলো সেভ হয় না।',
  'tt.pick.add': '{n}টি পোর্টফোলিওতে যোগ করুন',
  'tt.pick.more': 'আরও দেখুন',
  'tt.pick.have': 'পোর্টফোলিওতে আছে',
  'tt.pick.empty': 'এই অ্যাকাউন্টে এখনো কোনো পাবলিক ভিডিও নেই।',
  'tt.pick.added': '{n}টি পোর্টফোলিওতে যোগ হয়েছে।',
  'tt.pick.missing': '{n}টি যোগ করা যায়নি: এখন আর পাবলিক নয়।',
  'tt.linkHint': 'আপনার নিজের ভিডিওর YouTube বা TikTok লিংক।',
  'tt.linkHintTiktok': 'আপনার কানেক্ট করা TikTok অ্যাকাউন্টের কোনো পাবলিক ভিডিওর লিংক।',
  'tt.linkHintYoutube': 'TikTok ভিডিওর জন্য আগে উপরে অ্যাকাউন্ট কানেক্ট করুন।',
  'tt.remove': 'সরান',
  'tt.numbers': 'সংখ্যা',
  'tt.testViews': 'টেস্ট ভিউ',
  'tt.views': 'ভিউ',
  'tt.post': 'ক্যাপশন ছাড়া পোস্ট',
  'tt.perf.title': 'TikTok-এর সংখ্যা',
  'tt.perf.from': 'TikTok থেকে, পড়া হয়েছে {time}।',
  'tt.perf.none': 'এখনো পড়া হয়নি। কয়েক মিনিটের মধ্যে প্রথম সংখ্যা আসবে।',
  'tt.perf.withheld': 'TikTok-এর সংখ্যা শপকে দেখানো হয় না: এতে TikTok-এর সম্মতি এখনো নেই। পোস্টটি দেখতে TikTok-এ খুলুন।',
  'tt.perf.views': 'ভিউ',
  'tt.perf.likes': 'লাইক',
  'tt.perf.comments': 'কমেন্ট',
  'tt.perf.shares': 'শেয়ার',
  'tt.perf.derived': 'এই সংখ্যাগুলো থেকে ecomsbd-এর হিসাব',
  'tt.perf.rate': 'এনগেজমেন্ট',
  'tt.perf.engagement': 'এনগেজমেন্ট (লাইক + কমেন্ট + শেয়ার ÷ ভিউ)',
  'tt.perf.previous': 'আগের বার পড়ার পর থেকে ভিউ',
  'tt.perf.day': 'গত ২৪ ঘণ্টায় ভিউ',
  'tt.perf.week': 'গত ৭ দিনে ভিউ',
  'tt.perf.every': 'প্রায় {n} মিনিট পর পর পড়া হয়। TikTok-এর নিজের গণনা একটু পিছিয়ে থাকতে পারে।',
  'tt.perf.nightly': 'এই ভিডিও প্রতি রাতে একবার পড়া হয়।',
  'tt.perf.open': 'TikTok-এ খুলুন',
  'tt.perf.play': 'এখানে চালান',
  'tt.perf.published': 'প্রকাশ: {time}',
  'tt.perf.chart': 'সময়ের সাথে ভিউ',
  'tt.perf.table': 'টেবিলে দেখুন',
  'tt.perf.time': 'পড়ার সময়',
  'tt.health.STALE': 'সংখ্যাগুলো পুরোনো: শেষ সফলভাবে পড়া হয়েছে {time}।',
  'tt.health.UNAVAILABLE': 'TikTok ভিডিওটি আর দেখাচ্ছে না। হয়তো প্রাইভেট বা মুছে ফেলা হয়েছে। শেষ সংখ্যা রাখা আছে।',
  'tt.health.DISCONNECTED': 'TikTok অ্যাকাউন্টটি এখন কানেক্ট করা নেই, তাই নতুন সংখ্যা আসছে না।',
  'tt.sales.title': 'এই কাজের লিংক ও কোড থেকে বিক্রি',
  'tt.sales.note': 'আপনার নিজের অর্ডার থেকে গোনা, TikTok ভিউ থেকে নয়।',
  'tt.sales.clicks': 'লিংকে ক্লিক',
  'tt.sales.orders': 'অর্ডার',
  'tt.sales.confirmed': 'সম্পন্ন',
  'tt.sales.conversion': 'ক্লিক প্রতি অর্ডার',
  'tt.sales.revenue': 'অর্ডারের মূল্য',
  'tt.sales.commission': 'ক্রিয়েটরের কমিশন',
  'tt.sales.cost': 'কাজের জন্য দেওয়া বা বরাদ্দ',
  'tt.sales.roi': 'খরচের তুলনায় অর্ডারের মূল্য (লাভ নয়)',
  'tt.held.SANDBOX': 'টেস্ট মোড: এই কাজের হিসাব নিজে থেকে মেটে না, তাই কোনো টাকা নড়ে না।',
  'tt.held.TIKTOK_APP_APPROVAL_REQUIRED': 'TikTok ভিউ অনুযায়ী পেমেন্ট এখনো চালু হয়নি। এই কাজটি সাপোর্টের অপেক্ষায় আছে।',
  'tt.handIn': 'আপনার কানেক্ট করা TikTok অ্যাকাউন্টের ভিডিও দিন। শপ এই লিংক পাবে; TikTok-এর সংখ্যা শপকে দেখানো হয় না।',
  'tt.err.scope': 'TikTok-এ এই অনুমতি দেননি। আবার কানেক্ট করে অনুমতিটি চালু রাখুন।',
  'tt.err.again': 'TikTok এই কানেকশন শেষ করে দিয়েছে। আবার কানেক্ট করুন।',
  'tt.err.later': 'TikTok এখন উত্তর দিচ্ছে না। শেষ সংখ্যা রাখা আছে। কয়েক মিনিট পরে আবার চেষ্টা করুন।',
};
