/**
 * Settings → Features (launch run 19): the shop's own opt-in switches,
 * `GET/PATCH /v1/shop/switches`, owner or manager only.
 *
 * Every switch is off until the shop turns it on. A platform flag only makes a
 * switch visible (`available`); nothing calls, sends an SMS or spends anything
 * for the shop before its switch is on. `blocker` says why it cannot be turned
 * on, or why it does nothing yet. Autopilot is shown here and changed on its
 * own screen.
 *
 * Same meaning as the phone's `sw.*` strings.
 */

import { inDigits } from './digits.ts';

export type SwitchKey =
  | 'voice_calls'
  | 'ai_parse'
  | 'bdcourier'
  | 'confirmation_sms_link'
  | 'sms_call_line'
  | 'callback_sms'
  | 'autopilot';

export type ShopSwitchView = {
  key: SwitchKey;
  available: boolean;
  enabled: boolean;
  blocker: string | null;
  read_only: boolean;
  detail: Record<string, unknown>;
};

export type ShopLimits = {
  voice_calls_per_shop_per_day: number;
  ai_readings_per_shop_per_month: number;
  autopilot_orders_per_shop_per_day: number;
};

export type ShopSwitches = { switches: ShopSwitchView[]; limits: ShopLimits };

export const SWITCH_ORDER: readonly SwitchKey[] = [
  'voice_calls',
  'ai_parse',
  'bdcourier',
  'confirmation_sms_link',
  'sms_call_line',
  'callback_sms',
  'autopilot',
];

/** Known blocker codes; anything else is shown as "not available". */
export const BLOCKERS = ['NOT_AVAILABLE', 'INTRO_NEEDED', 'NO_CONTACT', 'KEY_REQUIRED', 'TEST_REQUIRED'] as const;

/** A switch can always be turned off; on only while the platform offers it. */
export function canChange(state: Pick<ShopSwitchView, 'available' | 'enabled' | 'read_only'>): boolean {
  return !state.read_only && (state.available || state.enabled);
}

/** The string key for a blocker (`sw.b.<CODE>`), or `null` when there is none. */
export function blockerKey(blocker: string | null): SwitchStringKey | null {
  if (!blocker) return null;
  return (BLOCKERS as readonly string[]).includes(blocker)
    ? (`sw.b.${blocker}` as SwitchStringKey)
    : 'sw.b.NOT_AVAILABLE';
}

/** The `{cap}` each switch's hint names, from `limits`. */
export function capFor(key: SwitchKey, limits: ShopLimits): number | null {
  switch (key) {
    case 'voice_calls':
      return limits.voice_calls_per_shop_per_day;
    case 'ai_parse':
      return limits.ai_readings_per_shop_per_month;
    case 'autopilot':
      return limits.autopilot_orders_per_shop_per_day;
    default:
      return null;
  }
}

/** Parser warnings a seller should read in words (the paste box). */
export const PARSE_WARNINGS = ['AI_PARSE_LIMIT_REACHED', 'AI_PARSE_UNAVAILABLE'] as const;

export function parseWarningKey(code: string): SwitchStringKey | null {
  return (PARSE_WARNINGS as readonly string[]).includes(code) ? (`sw.w.${code}` as SwitchStringKey) : null;
}

export const shopSwitchesEn = {
  'nav.features': 'Features',
  'sw.subtitle':
    'Each feature is off until you turn it on. Nothing calls a customer, sends an SMS or spends anything for your shop before that.',
  'sw.readOnly': 'Only the shop owner or a manager can change these.',
  'sw.saved': 'Saved.',
  'sw.on': 'On',
  'sw.off': 'Off',
  'sw.voice_calls.title': 'Automatic confirmation call',
  'sw.voice_calls.hint':
    'We call each new customer in your shop’s name: 1 confirms, 2 cancels, 3 talks to your shop. At most {cap} calls a day.',
  'sw.ai_parse.title': 'AI order reading',
  'sw.ai_parse.hint':
    'Messages the rules cannot read are read by AI. At most {cap} a month; after that you fill in the order yourself.',
  'sw.bdcourier.title': 'Fraud check with my BD Courier key',
  'sw.bdcourier.hint':
    'Checks a customer’s delivery history with your own BD Courier account. Your key, your BD Courier limits.',
  'sw.confirmation_sms_link.title': 'SMS confirm link',
  'sw.confirmation_sms_link.hint':
    'A customer who does not answer the confirmation call gets one SMS with a link to confirm or cancel. Costs from your SMS balance.',
  'sw.sms_call_line.title': 'Shop number in SMS',
  'sw.sms_call_line.hint':
    'The confirm link and tracking SMS end with “Call: your number” when it still fits in one SMS.',
  'sw.callback_sms.title': 'Callback SMS',
  'sw.callback_sms.hint':
    'When a customer presses 3 on the call, they also get one SMS with your shop’s number. Costs from your SMS balance.',
  'sw.autopilot.title': 'Autopilot',
  'sw.autopilot.hint':
    'Ready chat orders become orders on their own, then go to customer confirmation. At most {cap} a day.',
  'sw.autopilot.open': 'Open Autopilot',
  'sw.b.NOT_AVAILABLE': 'Not available for your shop yet.',
  'sw.b.INTRO_NEEDED':
    'On. Calls start once you listen to your call intro and turn it on (Settings → Confirmation call voice).',
  'sw.b.NO_CONTACT': 'Add a customer contact number in Settings → SMS first.',
  'sw.b.KEY_REQUIRED': 'Add your BD Courier API key in Settings → Risk provider first.',
  'sw.b.TEST_REQUIRED': 'Run a successful connection test with your key in Settings → Risk provider first.',
  'sw.w.AI_PARSE_LIMIT_REACHED':
    'The AI reading limit is reached for now. The order was read by the rules: check and fill in the rest yourself.',
  'sw.w.AI_PARSE_UNAVAILABLE': 'AI reading did not answer this time. Check each field before saving.',
} as const;

export type SwitchStringKey = keyof typeof shopSwitchesEn;

export const shopSwitchesBn: Record<SwitchStringKey, string> = {
  'nav.features': 'ফিচার',
  'sw.subtitle':
    'আপনি চালু না করা পর্যন্ত প্রতিটি ফিচার বন্ধ থাকে। তার আগে আপনার শপের জন্য কোনো কল, SMS বা খরচ হয় না।',
  'sw.readOnly': 'শুধু শপের মালিক বা ম্যানেজার এগুলো বদলাতে পারেন।',
  'sw.saved': 'সেভ হয়েছে।',
  'sw.on': 'চালু',
  'sw.off': 'বন্ধ',
  'sw.voice_calls.title': 'অটোমেটিক কনফার্মেশন কল',
  'sw.voice_calls.hint':
    'প্রতিটি নতুন গ্রাহককে আপনার শপের নামে কল করা হয়: ১ চাপলে কনফার্ম, ২ চাপলে বাতিল, ৩ চাপলে শপের সাথে কথা। দিনে সর্বোচ্চ {cap}টি কল।',
  'sw.ai_parse.title': 'AI দিয়ে অর্ডার পড়া',
  'sw.ai_parse.hint':
    'যে মেসেজ নিয়ম দিয়ে পড়া যায় না, সেটি AI পড়ে। মাসে সর্বোচ্চ {cap}টি; তারপর অর্ডার নিজে পূরণ করবেন।',
  'sw.bdcourier.title': 'আমার BD Courier কী দিয়ে ফ্রড চেক',
  'sw.bdcourier.hint':
    'আপনার নিজের BD Courier অ্যাকাউন্ট দিয়ে গ্রাহকের ডেলিভারির ইতিহাস দেখা হয়। আপনার কী, আপনার BD Courier সীমা।',
  'sw.confirmation_sms_link.title': 'SMS-এ কনফার্ম লিংক',
  'sw.confirmation_sms_link.hint':
    'কনফার্মেশন কল না ধরলে গ্রাহক কনফার্ম বা বাতিলের লিংকসহ একটি SMS পান। আপনার SMS ব্যালেন্স থেকে খরচ হয়।',
  'sw.sms_call_line.title': 'SMS-এ শপের নম্বর',
  'sw.sms_call_line.hint':
    'কনফার্ম লিংক ও ট্র্যাকিং SMS-এর শেষে “Call: আপনার নম্বর” যোগ হয়, যদি তবুও একটি SMS-এ ধরে।',
  'sw.callback_sms.title': 'কল ব্যাক SMS',
  'sw.callback_sms.hint':
    'কলে গ্রাহক ৩ চাপলে আপনার শপের নম্বরসহ একটি SMS-ও পান। আপনার SMS ব্যালেন্স থেকে খরচ হয়।',
  'sw.autopilot.title': 'অটোপাইলট',
  'sw.autopilot.hint':
    'প্রস্তুত চ্যাট অর্ডার নিজে থেকেই অর্ডার হয়, তারপর গ্রাহকের কনফার্মেশনে যায়। দিনে সর্বোচ্চ {cap}টি।',
  'sw.autopilot.open': 'অটোপাইলট খুলুন',
  'sw.b.NOT_AVAILABLE': 'আপনার শপে এখনো চালু হয়নি।',
  'sw.b.INTRO_NEEDED':
    'চালু। কলের শুরুর অংশটি শুনে চালু করলেই কল শুরু হবে (সেটিংস → কনফার্মেশন কলের ভয়েস)।',
  'sw.b.NO_CONTACT': 'আগে সেটিংস → SMS-এ গ্রাহকের জন্য যোগাযোগ নম্বর দিন।',
  'sw.b.KEY_REQUIRED': 'আগে সেটিংস → রিস্ক প্রোভাইডারে আপনার BD Courier API কী দিন।',
  'sw.b.TEST_REQUIRED': 'আগে সেটিংস → রিস্ক প্রোভাইডারে আপনার কী দিয়ে সফল কানেকশন টেস্ট করুন।',
  'sw.w.AI_PARSE_LIMIT_REACHED':
    'এখন AI দিয়ে পড়ার সীমা শেষ। অর্ডারটি নিয়ম দিয়ে পড়া হয়েছে: দেখে বাকিটা নিজে পূরণ করুন।',
  'sw.w.AI_PARSE_UNAVAILABLE': 'এবার AI উত্তর দেয়নি। সেভের আগে প্রতিটি তথ্য দেখে নিন।',
};

/** `{cap}` filled in; the text unchanged when there is none. */
export function withCap(text: string, cap: number | null, locale = 'en'): string {
  return cap === null ? text : text.replace('{cap}', inDigits(cap, locale));
}
