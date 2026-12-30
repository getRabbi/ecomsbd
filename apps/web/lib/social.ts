import type { NetLocale } from './network';

/**
 * A creator's accounts on every platform, connected by signing in there. Types mirror
 * `/v1/social/accounts`. A number that is `null` is one the platform did not give: it is
 * left out or shown as "—", never as 0.
 */

export type SocialCode = 'facebook_page' | 'youtube' | 'instagram' | 'tiktok';

export interface SocialAccount {
  /** The channel's id (not the connection's). */
  id: string;
  state: 'LIVE' | 'EXPIRED' | 'PENDING';
  name: string | null;
  username: string | null;
  avatar_url: string | null;
  url: string | null;
  followers: number | null;
  following: number | null;
  likes_total: number | null;
  video_count: number | null;
  view_count: number | null;
  is_verified: boolean | null;
  read_at: string | null;
  sandbox: boolean;
  missing_scopes: string[];
}

export interface SocialPlatform {
  code: SocialCode;
  name: string;
  /** `login`: sign in there. `code`: a code in the description proves it. `null`: not open. */
  connect: 'login' | 'code' | null;
  accounts: SocialAccount[];
}

export interface SocialAccounts {
  platforms: SocialPlatform[];
}

export interface FinishAnswer {
  outcome: 'connected' | 'expired' | 'claimed' | 'nothing' | 'failed';
  platform: SocialCode | null;
  account_ids: string[];
}

const CODES: readonly string[] = ['facebook_page', 'youtube', 'instagram', 'tiktok'];

export function isSocialCode(value: string | null | undefined): value is SocialCode {
  return CODES.includes(value ?? '');
}

const OUTCOMES = ['connected', 'declined', 'expired', 'failed', 'claimed'] as const;

/** What to say after coming back from a platform's login, and whether it went well. */
export function loginResult(outcome: string | null, platform: string | null): { key: SocialKey; good: boolean } | null {
  if (!outcome || outcome === 'finish') return null;
  if (outcome === 'nothing') {
    const known = isSocialCode(platform) && platform !== 'tiktok';
    return { key: known ? `sc.nothing.${platform}` : 'sc.result.failed', good: false };
  }
  if (outcome === 'connected' && platform === 'tiktok') return { key: 'sc.result.tiktok', good: true };
  const found = OUTCOMES.find((known) => known === outcome);
  return found ? { key: `sc.result.${found}`, good: found === 'connected' } : null;
}

/** "@name", once: some platforms send the @ and some do not. */
export function atName(username: string | null): string | null {
  const bare = username?.replace(/^@+/, '').trim();
  return bare ? `@${bare}` : null;
}

/** The counts worth showing for an account, in reading order; what is not known is left out. */
export function accountNumbers(code: SocialCode, account: SocialAccount): [SocialKey, number][] {
  const all: [SocialKey, number | null][] = [
    [code === 'youtube' ? 'sc.subscribers' : 'sc.followers', account.followers],
    ['sc.following', account.following],
    ['sc.likes', account.likes_total],
    ['sc.views', account.view_count],
    [code === 'instagram' ? 'sc.posts' : 'sc.videos', account.video_count],
  ];
  return all.filter((row): row is [SocialKey, number] => typeof row[1] === 'number');
}

/** "12,345" in the reader's digits. */
export const plainNumber = (value: number, locale: NetLocale) => new Intl.NumberFormat(locale === 'bn' ? 'bn-BD' : 'en-GB').format(value);

export const socialEn = {
  'sc.title': 'Your accounts',
  'sc.lead': 'Sign in on the platform’s own page to connect. Followers, likes, views and new posts then update by themselves, usually about once an hour.',
  'sc.connect': 'Connect',
  'sc.connectName': 'Connect {name}',
  'sc.another': 'Add another',
  'sc.post': 'Post',
  'sc.soon': 'Opens soon',
  'sc.soonNote': '{name} opens here once the platform has approved ecomsbd. Until then you can type your link in your Profile.',
  'sc.byCode': 'With a code, below',
  'sc.live': 'Connected',
  'sc.expired': 'Connect again',
  'sc.pending': 'Waiting for the code',
  'sc.expiredNote': '{name} ended this connection. Connect again to go on reading new numbers. The last ones are kept.',
  'sc.sandbox': 'Test mode',
  'sc.followers': 'Followers',
  'sc.subscribers': 'Subscribers',
  'sc.following': 'Following',
  'sc.likes': 'Likes',
  'sc.views': 'Views',
  'sc.videos': 'Videos',
  'sc.posts': 'Posts',
  'sc.read': 'Last read: {time}',
  'sc.refresh': 'Refresh',
  'sc.refreshed': 'Read again just now.',
  'sc.open': 'Open',
  'sc.manage': 'Manage accounts',
  'sc.disconnect': 'Disconnect',
  'sc.sure': 'Disconnect this account? It and its posts leave your ecomsbd profile, and their numbers are deleted here.',
  'sc.yes': 'Yes, disconnect',
  'sc.no': 'Keep it',
  'sc.missing': 'You left out a permission, so some numbers are missing. Connect again and leave everything ticked.',
  'sc.what': 'What is read, and what is not',
  'sc.what.facebook_page': 'Your Pages that you may see insights for: name, picture, followers, newest videos and Reels with their views, likes and comments. It works for a Page, not a personal profile.',
  'sc.what.youtube': 'Which channel is yours. After that only its public numbers: subscribers, videos, views, likes and comments. We keep no access to your Google account.',
  'sc.what.instagram': 'Your name, picture, followers and newest posts with their views, likes and comments. It needs a professional account (Creator or Business): you can switch for free in the Instagram app.',
  'sc.what.tiktok': 'Your name, picture, followers and likes, and the public videos you choose.',
  'sc.never': 'We only read. We never post, comment or send messages, and we never see your password. Your newest posts show on your ecomsbd profile and you can hide any of them; on TikTok only the videos you choose. You can disconnect here at any time.',
  'sc.privacy': 'Privacy Policy',
  'sc.finishing': 'Finishing the connection…',
  'sc.next': 'Go on with your profile',
  'sc.byHand': 'Or type a link to your channel yourself. Shops see it as not verified.',
  'sc.byHandHint': 'Links you typed in. Shops see their follower counts as your own word, not verified.',
  'sc.linkFirst': 'Connect an account above. Its newest posts then come here by themselves, and you can add an older one by its link.',
  'sc.linkHint': 'A link to your own video, from an account you connected above.',
  'sc.result.connected': 'Connected. Your numbers are being read now.',
  'sc.result.tiktok': 'TikTok is connected. Now choose the videos you want in your portfolio.',
  'sc.result.declined': 'You did not allow the connection. Nothing changed.',
  'sc.result.expired': 'That login is no longer valid. Start again.',
  'sc.result.failed': 'The connection did not work. Try again in a few minutes.',
  'sc.result.claimed': 'This account is already connected to another ecomsbd workspace. Disconnect it there first.',
  'sc.nothing.facebook_page': 'We found no Page whose insights you may see. Connect again and tick your Page, or ask its owner to give you access.',
  'sc.nothing.youtube': 'We found no YouTube channel. Connect again with the Google account of your channel and leave the YouTube permission ticked.',
  'sc.nothing.instagram': 'This is not a professional Instagram account. Switch to Creator or Business in the Instagram app (free), then connect again.',
};

export type SocialKey = keyof typeof socialEn;

export const socialBn: typeof socialEn = {
  'sc.title': 'আপনার অ্যাকাউন্ট',
  'sc.lead': 'প্ল্যাটফর্মের নিজের পেজে লগইন করে কানেক্ট করুন। এরপর ফলোয়ার, লাইক, ভিউ ও নতুন পোস্ট নিজে নিজেই আপডেট হবে, সাধারণত প্রায় প্রতি ঘণ্টায়।',
  'sc.connect': 'কানেক্ট করুন',
  'sc.connectName': '{name} কানেক্ট করুন',
  'sc.another': 'আরেকটি যোগ করুন',
  'sc.post': 'পোস্ট',
  'sc.soon': 'শিগগিরই চালু হবে',
  'sc.soonNote': 'প্ল্যাটফর্ম ecomsbd-কে অনুমোদন দিলে {name} এখানে চালু হবে। ততদিন প্রোফাইল পেজে নিজের লিংক লিখে দিতে পারেন।',
  'sc.byCode': 'কোড দিয়ে, নিচে',
  'sc.live': 'কানেক্টেড',
  'sc.expired': 'আবার কানেক্ট করুন',
  'sc.pending': 'কোডের অপেক্ষায়',
  'sc.expiredNote': '{name} এই কানেকশন বন্ধ করে দিয়েছে। নতুন সংখ্যা পেতে আবার কানেক্ট করুন। আগের সংখ্যা রাখা আছে।',
  'sc.sandbox': 'টেস্ট মোড',
  'sc.followers': 'ফলোয়ার',
  'sc.subscribers': 'সাবস্ক্রাইবার',
  'sc.following': 'ফলোয়িং',
  'sc.likes': 'লাইক',
  'sc.views': 'ভিউ',
  'sc.videos': 'ভিডিও',
  'sc.posts': 'পোস্ট',
  'sc.read': 'শেষ পড়া হয়েছে: {time}',
  'sc.refresh': 'রিফ্রেশ',
  'sc.refreshed': 'এইমাত্র আবার পড়া হয়েছে।',
  'sc.open': 'খুলুন',
  'sc.manage': 'অ্যাকাউন্ট ম্যানেজ করুন',
  'sc.disconnect': 'ডিসকানেক্ট করুন',
  'sc.sure': 'অ্যাকাউন্টটি ডিসকানেক্ট করবেন? এটি ও এর পোস্ট আপনার ecomsbd প্রোফাইল থেকে চলে যাবে, আর এখান থেকে সংখ্যাগুলো মুছে যাবে।',
  'sc.yes': 'হ্যাঁ, ডিসকানেক্ট করুন',
  'sc.no': 'থাকুক',
  'sc.missing': 'একটি অনুমতি বাদ দিয়েছেন, তাই কিছু সংখ্যা নেই। আবার কানেক্ট করুন এবং সব টিক রেখে দিন।',
  'sc.what': 'কী পড়া হয়, কী হয় না',
  'sc.what.facebook_page': 'যেসব পেজের ইনসাইট দেখার অনুমতি আপনার আছে: নাম, ছবি, ফলোয়ার, আর নতুন ভিডিও ও রিলের ভিউ, লাইক ও কমেন্ট। এটি পেজের জন্য, ব্যক্তিগত প্রোফাইলের জন্য নয়।',
  'sc.what.youtube': 'কোন চ্যানেলটি আপনার। এরপর শুধু চ্যানেলের পাবলিক সংখ্যা: সাবস্ক্রাইবার, ভিডিও, ভিউ, লাইক ও কমেন্ট। আপনার Google অ্যাকাউন্টের কোনো অনুমতি আমরা রেখে দিই না।',
  'sc.what.instagram': 'আপনার নাম, ছবি, ফলোয়ার, আর নতুন পোস্টের ভিউ, লাইক ও কমেন্ট। প্রফেশনাল অ্যাকাউন্ট (Creator বা Business) লাগবে: Instagram অ্যাপে বিনা খরচে বদলানো যায়।',
  'sc.what.tiktok': 'আপনার নাম, ছবি, ফলোয়ার ও লাইক, আর আপনার বেছে নেওয়া পাবলিক ভিডিও।',
  'sc.never': 'আমরা শুধু পড়ি। কখনো পোস্ট, কমেন্ট বা মেসেজ করি না, পাসওয়ার্ডও দেখি না। আপনার নতুন পোস্ট ecomsbd প্রোফাইলে দেখা যায়, চাইলে যেকোনোটি লুকাতে পারবেন; TikTok-এ শুধু আপনার বেছে নেওয়া ভিডিও। যেকোনো সময় এখান থেকে ডিসকানেক্ট করতে পারবেন।',
  'sc.privacy': 'গোপনীয়তা নীতি',
  'sc.finishing': 'কানেকশন শেষ করা হচ্ছে…',
  'sc.next': 'প্রোফাইলের বাকি অংশ পূরণ করুন',
  'sc.byHand': 'অথবা নিজে চ্যানেলের লিংক লিখুন। দোকান এটিকে যাচাই না করা হিসেবে দেখবে।',
  'sc.byHandHint': 'নিজে লেখা লিংক। দোকান এগুলোর ফলোয়ার সংখ্যাকে আপনার নিজের কথা হিসেবে দেখে, যাচাই করা নয়।',
  'sc.linkFirst': 'উপরে একটি অ্যাকাউন্ট কানেক্ট করুন। তখন নতুন পোস্ট নিজে থেকেই এখানে আসবে, আর পুরোনো কোনোটি লিংক দিয়ে যোগ করতে পারবেন।',
  'sc.linkHint': 'উপরে কানেক্ট করা অ্যাকাউন্টের, আপনার নিজের ভিডিওর লিংক।',
  'sc.result.connected': 'কানেক্ট হয়েছে। এখন আপনার সংখ্যাগুলো পড়া হচ্ছে।',
  'sc.result.tiktok': 'TikTok কানেক্ট হয়েছে। এবার পোর্টফোলিওতে যে ভিডিও চান সেগুলো বেছে নিন।',
  'sc.result.declined': 'আপনি অনুমতি দেননি। কিছু বদলায়নি।',
  'sc.result.expired': 'এই লগইনের মেয়াদ শেষ। আবার শুরু করুন।',
  'sc.result.failed': 'কানেক্ট হয়নি। কয়েক মিনিট পরে আবার চেষ্টা করুন।',
  'sc.result.claimed': 'এই অ্যাকাউন্ট আরেকটি ecomsbd ওয়ার্কস্পেসে কানেক্ট করা আছে। আগে সেখান থেকে ডিসকানেক্ট করুন।',
  'sc.nothing.facebook_page': 'এমন কোনো পেজ পাইনি যার ইনসাইট আপনি দেখতে পারেন। আবার কানেক্ট করে নিজের পেজে টিক দিন, অথবা পেজের মালিকের কাছে অনুমতি চান।',
  'sc.nothing.youtube': 'কোনো YouTube চ্যানেল পাইনি। চ্যানেলের Google অ্যাকাউন্ট দিয়ে আবার কানেক্ট করুন এবং YouTube-এর অনুমতিতে টিক রেখে দিন।',
  'sc.nothing.instagram': 'এটি প্রফেশনাল Instagram অ্যাকাউন্ট নয়। Instagram অ্যাপে Creator বা Business করে নিন (বিনা খরচে), তারপর আবার কানেক্ট করুন।',
};
