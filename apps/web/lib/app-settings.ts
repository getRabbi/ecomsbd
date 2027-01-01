/**
 * R2 F5: the Studio's Settings as one page with a section list (a side list on a desktop,
 * the list then the section on a phone). The shop's Settings are `lib/seller-settings.ts`.
 */

export const SETTINGS_SECTIONS = ['account', 'language', 'notifications', 'verification', 'receive', 'visibility', 'dealprefs', 'privacy', 'display'] as const;
export type SettingsSection = (typeof SETTINGS_SECTIONS)[number];

/** `?s=` → a section; anything else is none (the four groups). */
export function settingsSection(value: string | null | undefined): SettingsSection | null {
  return SETTINGS_SECTIONS.find((section) => section === value) ?? null;
}

/** "12" or "12.5" (percent) → basis points; null when out of 1–100. */
export function percentToBps(text: string): number | null {
  const value = Number.parseFloat(text.replace(',', '.'));
  if (!Number.isFinite(value) || value < 1 || value > 100) return null;
  return Math.round(value * 100);
}

export const appSettingsEn = {
  'set.sec.account': 'Account',
  'set.sec.language': 'Language',
  'set.sec.notifications': 'Notifications',
  'set.sec.verification': 'Verification',
  'set.sec.receive': 'Receive method',
  'set.sec.visibility': 'Profile visibility',
  'set.sec.dealprefs': 'Deal preferences',
  'set.sec.privacy': 'Privacy and data',
  'set.sec.display': 'Display',
  'set.back': '← Settings',
  'set.notif.channels': 'Channels',
  'set.notif.push': 'Push on your phone',
  'set.notif.pushOff': 'Push is not available yet.',
  'set.notif.sms': 'SMS for urgent notices',
  'set.notif.inApp': 'What you are told about (in the app and by push)',
  'set.notif.quiet': 'Quiet hours (no push)',
  'set.notif.from': 'From',
  'set.notif.to': 'To',
  'set.notif.none': 'Off',
  'set.notif.perEvent': 'A channel per kind of notice is not offered yet: Push and SMS apply to all kinds you receive.',
  'set.saved': 'Saved',
  'set.save': 'Save',
  'set.profile.title': 'Your name and contacts',
  'set.profile.name': 'Your name',
  'set.profile.phone': 'Mobile number',
  'set.profile.phoneNow': 'Now',
  'set.profile.phoneNone': 'Not added',
  'set.profile.phoneHint': 'A Bangladeshi mobile number, e.g. 01712345678. Shops and support use it to reach you.',
  'set.profile.email': 'Email',
  'set.profile.newEmail': 'New email',
  'set.profile.sendLink': 'Send confirmation link',
  'set.profile.emailSent': 'Check your inbox. Open the link we sent to finish the change (your current address may get one too).',
  'set.profile.emailSame': 'That is already your email.',
  'set.profile.emailBad': 'Write a full email address.',
  'set.visibility.stats': 'Numbers on your public page',
  'set.visibility.followers': 'Show follower counts',
  'set.visibility.views': 'Show median views',
} as const;

export type AppSettingsKey = keyof typeof appSettingsEn;

export const appSettingsBn: Record<AppSettingsKey, string> = {
  'set.sec.account': 'অ্যাকাউন্ট',
  'set.sec.language': 'ভাষা',
  'set.sec.notifications': 'নোটিফিকেশন',
  'set.sec.verification': 'ভেরিফিকেশন',
  'set.sec.receive': 'টাকা নেওয়ার মাধ্যম',
  'set.sec.visibility': 'প্রোফাইল কে দেখবে',
  'set.sec.dealprefs': 'ডিলের পছন্দ',
  'set.sec.privacy': 'প্রাইভেসি ও ডেটা',
  'set.sec.display': 'ডিসপ্লে',
  'set.back': '← সেটিংস',
  'set.notif.channels': 'মাধ্যম',
  'set.notif.push': 'ফোনে পুশ',
  'set.notif.pushOff': 'পুশ এখনো চালু হয়নি।',
  'set.notif.sms': 'জরুরি বিষয়ে SMS',
  'set.notif.inApp': 'কী কী বিষয়ে জানানো হবে (অ্যাপে ও পুশে)',
  'set.notif.quiet': 'চুপ থাকার সময় (পুশ নয়)',
  'set.notif.from': 'থেকে',
  'set.notif.to': 'পর্যন্ত',
  'set.notif.none': 'বন্ধ',
  'set.notif.perEvent': 'প্রতিটি বিষয়ের জন্য আলাদা মাধ্যম এখনো নেই: পুশ ও SMS আপনার পাওয়া সব বিষয়ে প্রযোজ্য।',
  'set.saved': 'সেভ হয়েছে',
  'set.save': 'সেভ করুন',
  'set.profile.title': 'আপনার নাম ও যোগাযোগ',
  'set.profile.name': 'আপনার নাম',
  'set.profile.phone': 'মোবাইল নম্বর',
  'set.profile.phoneNow': 'এখন',
  'set.profile.phoneNone': 'দেওয়া হয়নি',
  'set.profile.phoneHint': 'বাংলাদেশি মোবাইল নম্বর, যেমন 01712345678। শপ ও সাপোর্ট এতে আপনার সঙ্গে যোগাযোগ করবে।',
  'set.profile.email': 'ইমেইল',
  'set.profile.newEmail': 'নতুন ইমেইল',
  'set.profile.sendLink': 'নিশ্চিত করার লিংক পাঠান',
  'set.profile.emailSent': 'ইনবক্স দেখুন। পরিবর্তন শেষ করতে আমাদের পাঠানো লিংকটি খুলুন (বর্তমান ঠিকানাতেও একটি লিংক যেতে পারে)।',
  'set.profile.emailSame': 'এটি আগে থেকেই আপনার ইমেইল।',
  'set.profile.emailBad': 'পুরো ইমেইল ঠিকানা লিখুন।',
  'set.visibility.stats': 'পাবলিক পেজে কোন সংখ্যা দেখাবে',
  'set.visibility.followers': 'ফলোয়ার সংখ্যা দেখান',
  'set.visibility.views': 'মিডিয়ান ভিউ দেখান',
};
