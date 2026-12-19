/**
 * R2 F5: Settings of the Network and the Studio as one page with a section list
 * (a side list on a desktop, the list then the section on a phone). Each section
 * uses an existing API (Q-1 added name/phone, email change, the default approval
 * and the note on creator statements, so no section points to support now).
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
  'set.sec.plan': 'SMS, calls and offers',
  'set.sec.receive': 'Receive method',
  'set.sec.visibility': 'Profile visibility',
  'set.sec.dealprefs': 'Deal preferences',
  'set.sec.privacy': 'Privacy and data',
  'set.sec.display': 'Display',
  'set.sec.workstation': 'Workstation',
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
  'set.team.body': 'Invite people to the shop and choose what each role may do.',
  'set.team.open': 'Open team',
  'set.deals.commission': 'Default commission for new deals (%)',
  'set.deals.commissionHint': 'New deals start with this; you can change it per deal.',
  'set.deals.invalid': 'Use a number from 1 to 100.',
  'set.deals.approves': 'Who approves applications',
  'set.deals.approvesBody': 'The owner and members whose role may manage deals approve. This is the starting choice for NEW deals; deals you already posted keep theirs.',
  'set.deals.modeOpen': 'Open to all: creators join at once',
  'set.deals.modeApproval': 'I approve each creator',
  'set.deals.publicPage': 'Public shop page and where creator links send shoppers',
  'set.paying.title': 'Note on creator statements',
  'set.paying.body': 'Creators see this on every weekly statement: how and when you pay them (for example "bKash every Sunday by 8 pm").',
  'set.paying.placeholder': 'bKash every Sunday by 8 pm',
  'set.paying.left': 'characters left',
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
  'set.plan.body': 'What is free, the SMS and calls you have, your offers and codes.',
  'set.plan.open': 'Open',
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
  'set.sec.plan': 'এসএমএস, কল ও অফার',
  'set.sec.receive': 'টাকা নেওয়ার মাধ্যম',
  'set.sec.visibility': 'প্রোফাইল কে দেখবে',
  'set.sec.dealprefs': 'ডিলের পছন্দ',
  'set.sec.privacy': 'প্রাইভেসি ও ডেটা',
  'set.sec.display': 'ডিসপ্লে',
  'set.sec.workstation': 'ওয়ার্কস্টেশন',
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
  'set.team.body': 'শপে লোক যোগ করুন আর কোন ভূমিকা কী করতে পারবে ঠিক করুন।',
  'set.team.open': 'টিম খুলুন',
  'set.deals.commission': 'নতুন ডিলের ডিফল্ট কমিশন (%)',
  'set.deals.commissionHint': 'নতুন ডিল এটি দিয়ে শুরু হবে; প্রতিটি ডিলে বদলাতে পারবেন।',
  'set.deals.invalid': '১ থেকে ১০০-এর মধ্যে একটি সংখ্যা দিন।',
  'set.deals.approves': 'আবেদন কে অনুমোদন করবেন',
  'set.deals.approvesBody': 'মালিক আর যাঁদের ভূমিকায় ডিল পরিচালনার অনুমতি আছে, তাঁরা অনুমোদন দেন। এটি নতুন ডিলের শুরুর পছন্দ; আগে দেওয়া ডিল যেমন আছে তেমনই থাকবে।',
  'set.deals.modeOpen': 'সবার জন্য খোলা: ক্রিয়েটররা সঙ্গে সঙ্গে যোগ দেন',
  'set.deals.modeApproval': 'প্রত্যেক ক্রিয়েটরকে আমি অনুমোদন দেব',
  'set.deals.publicPage': 'শপের পাবলিক পেজ আর ক্রিয়েটরের লিংক ক্রেতাদের কোথায় পাঠাবে',
  'set.paying.title': 'ক্রিয়েটর স্টেটমেন্টের নোট',
  'set.paying.body': 'প্রতিটি সাপ্তাহিক স্টেটমেন্টে ক্রিয়েটররা এটি দেখবেন: কীভাবে ও কবে টাকা দেন (যেমন "প্রতি রবিবার রাত ৮টার মধ্যে বিকাশে")।',
  'set.paying.placeholder': 'প্রতি রবিবার রাত ৮টার মধ্যে বিকাশে',
  'set.paying.left': 'অক্ষর বাকি',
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
  'set.plan.body': 'কী কী ফ্রি, কত এসএমএস আর কল আছে, আপনার অফার আর কোড।',
  'set.plan.open': 'খুলুন',
  'set.visibility.stats': 'পাবলিক পেজে কোন সংখ্যা দেখাবে',
  'set.visibility.followers': 'ফলোয়ার সংখ্যা দেখান',
  'set.visibility.views': 'মিডিয়ান ভিউ দেখান',
  'set.ws.body': 'অর্ডার, স্টক, কুরিয়ার আর COD টাকা ওয়ার্কস্টেশনে থাকে, তার নিজের সেটিংসসহ।',
  'set.ws.open': 'ওয়ার্কস্টেশন খুলুন',
  'set.ws.settings': 'ওয়ার্কস্টেশন সেটিংস',
};
