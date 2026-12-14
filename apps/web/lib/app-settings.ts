/**
 * R2 F5: Settings of the Network and the Studio as one page with a section list
 * (a side list on a desktop, the list then the section on a phone). Each section
 * uses an existing API; a section whose API is missing says "Contact support".
 */

export type SettingsApp = 'network' | 'studio';

export type SettingsSection =
  | 'account'
  | 'language'
  | 'notifications'
  | 'verification'
  | 'team'
  | 'deals'
  | 'paying'
  | 'plan'
  | 'receive'
  | 'visibility'
  | 'dealprefs'
  | 'privacy'
  | 'display'
  | 'workstation';

export const SETTINGS_SECTIONS: Record<SettingsApp, readonly SettingsSection[]> = {
  network: ['account', 'language', 'notifications', 'verification', 'team', 'deals', 'paying', 'plan', 'privacy', 'display', 'workstation'],
  studio: ['account', 'language', 'notifications', 'verification', 'receive', 'visibility', 'dealprefs', 'privacy', 'display'],
};

/** `?s=` → a section of this app; anything else is none (the phone shows the list). */
export function settingsSection(app: SettingsApp, value: string | null | undefined): SettingsSection | null {
  return SETTINGS_SECTIONS[app].find((section) => section === value) ?? null;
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
  'set.sec.team': 'Team and roles',
  'set.sec.deals': 'Deal defaults',
  'set.sec.paying': 'Paying creators',
  'set.sec.plan': 'Plan and billing',
  'set.sec.receive': 'Receive method',
  'set.sec.visibility': 'Profile visibility',
  'set.sec.dealprefs': 'Deal preferences',
  'set.sec.privacy': 'Privacy and data',
  'set.sec.display': 'Display',
  'set.sec.workstation': 'Workstation',
  'set.back': '← Settings',
  'set.support': 'To change this, contact ecomsbd support.',
  'set.supportLink': 'Contact support',
  'set.nameSupport': 'To change your name, email or phone, contact ecomsbd support.',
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
  'set.team.body': 'Invite people to the shop and choose what each role may do.',
  'set.team.open': 'Open team',
  'set.deals.commission': 'Default commission for new deals (%)',
  'set.deals.commissionHint': 'New deals start with this; you can change it per deal.',
  'set.deals.invalid': 'Use a number from 1 to 100.',
  'set.deals.approves': 'Who approves applications',
  'set.deals.approvesBody': 'The owner and members whose role may manage deals. A deal set to "Open" lets creators take it without approval.',
  'set.deals.publicPage': 'Public shop page and where creator links send shoppers',
  'set.paying.body': 'A note on every weekly statement (how and when you pay creators) is not available yet.',
  'set.plan.body': 'Your plan, invoices and limits.',
  'set.plan.open': 'Open plans',
  'set.visibility.stats': 'Numbers on your public page',
  'set.visibility.followers': 'Show follower counts',
  'set.visibility.views': 'Show median views',
  'set.ws.body': 'Orders, stock, couriers and COD money live in the Workstation, with its own settings.',
  'set.ws.open': 'Open Workstation',
  'set.ws.settings': 'Workstation settings',
} as const;

export type AppSettingsKey = keyof typeof appSettingsEn;

export const appSettingsBn: Record<AppSettingsKey, string> = {
  'set.sec.account': 'অ্যাকাউন্ট',
  'set.sec.language': 'ভাষা',
  'set.sec.notifications': 'নোটিফিকেশন',
  'set.sec.verification': 'ভেরিফিকেশন',
  'set.sec.team': 'টিম ও ভূমিকা',
  'set.sec.deals': 'ডিলের ডিফল্ট',
  'set.sec.paying': 'ক্রিয়েটরদের পেমেন্ট',
  'set.sec.plan': 'প্ল্যান ও বিল',
  'set.sec.receive': 'টাকা নেওয়ার মাধ্যম',
  'set.sec.visibility': 'প্রোফাইল কে দেখবে',
  'set.sec.dealprefs': 'ডিলের পছন্দ',
  'set.sec.privacy': 'প্রাইভেসি ও ডেটা',
  'set.sec.display': 'ডিসপ্লে',
  'set.sec.workstation': 'ওয়ার্কস্টেশন',
  'set.back': '← সেটিংস',
  'set.support': 'এটি বদলাতে ecomsbd সাপোর্টে যোগাযোগ করুন।',
  'set.supportLink': 'সাপোর্টে যোগাযোগ',
  'set.nameSupport': 'নাম, ইমেইল বা ফোন বদলাতে ecomsbd সাপোর্টে যোগাযোগ করুন।',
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
  'set.team.body': 'শপে লোক যোগ করুন আর কোন ভূমিকা কী করতে পারবে ঠিক করুন।',
  'set.team.open': 'টিম খুলুন',
  'set.deals.commission': 'নতুন ডিলের ডিফল্ট কমিশন (%)',
  'set.deals.commissionHint': 'নতুন ডিল এটি দিয়ে শুরু হবে; প্রতিটি ডিলে বদলাতে পারবেন।',
  'set.deals.invalid': '১ থেকে ১০০-এর মধ্যে একটি সংখ্যা দিন।',
  'set.deals.approves': 'আবেদন কে অনুমোদন করবেন',
  'set.deals.approvesBody': 'মালিক আর যাঁদের ভূমিকায় ডিল পরিচালনার অনুমতি আছে। "ওপেন" ডিল ক্রিয়েটররা অনুমোদন ছাড়াই নিতে পারেন।',
  'set.deals.publicPage': 'শপের পাবলিক পেজ আর ক্রিয়েটরের লিংক ক্রেতাদের কোথায় পাঠাবে',
  'set.paying.body': 'প্রতিটি সাপ্তাহিক স্টেটমেন্টে একটি নোট (কীভাবে ও কবে ক্রিয়েটরদের টাকা দেন) এখনো চালু হয়নি।',
  'set.plan.body': 'আপনার প্ল্যান, ইনভয়েস আর সীমা।',
  'set.plan.open': 'প্ল্যান খুলুন',
  'set.visibility.stats': 'পাবলিক পেজে কোন সংখ্যা দেখাবে',
  'set.visibility.followers': 'ফলোয়ার সংখ্যা দেখান',
  'set.visibility.views': 'মিডিয়ান ভিউ দেখান',
  'set.ws.body': 'অর্ডার, স্টক, কুরিয়ার আর COD টাকা ওয়ার্কস্টেশনে থাকে, তার নিজের সেটিংসসহ।',
  'set.ws.open': 'ওয়ার্কস্টেশন খুলুন',
  'set.ws.settings': 'ওয়ার্কস্টেশন সেটিংস',
};
