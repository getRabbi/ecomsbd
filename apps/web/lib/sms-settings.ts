/**
 * Settings → SMS (launch run 14): the shop's own SMS switches, both off until
 * the seller turns them on, because every SMS costs from the SMS balance.
 *
 * - SMS confirm link: `GET/PATCH /v1/shop/sms-settings` (`confirmation_link`).
 * - Order update SMS: the messaging channel `SMS` (`POST /v1/messaging/channels/SMS`).
 * - Customer contact number (operator task 2026-11-29): `GET/PATCH /v1/shop/customer-contact`,
 *   the number SMS and calls give customers; default the pickup phone. Owner or manager.
 *
 * Same meaning as the phone's `ss.*` strings.
 */

export type SmsSwitch = { available: boolean; enabled: boolean };
export type SmsSettings = { confirmation_link: SmsSwitch };
export type ChannelRow = { kind: string; available: boolean; enabled: boolean; shop_blocker?: string | null };

/** The order-update SMS switch, from `GET /v1/messaging/channels`. */
export function orderUpdateSwitch(rows: readonly ChannelRow[] | null | undefined): SmsSwitch {
  const row = rows?.find((r) => r.kind === 'SMS');
  return { available: Boolean(row?.available && !row.shop_blocker), enabled: Boolean(row?.enabled) };
}

export type CustomerContact = { customer_contact_phone: string | null; source: 'SHOP' | 'PICKUP' | null };

/** `01XXXXXXXXX` from any accepted shape (spaces, dashes, +880, Bangla digits); `null` if not a BD mobile. */
export function normaliseBdMobile(raw: string): string | null {
  const ascii = raw.replace(/[০-৯]/g, (d) => String('০১২৩৪৫৬৭৮৯'.indexOf(d)));
  let digits = ascii.replace(/\D/g, '');
  if (digits.startsWith('00880')) digits = digits.slice(5);
  else if (digits.startsWith('880')) digits = digits.slice(3);
  if (digits.length === 10 && digits.startsWith('1')) digits = `0${digits}`;
  return /^01[3-9]\d{8}$/.test(digits) ? digits : null;
}

/** A switch can be changed when it is available, and can always be turned off. */
export function canToggle(state: SmsSwitch): boolean {
  return state.available || state.enabled;
}

export const smsSettingsEn = {
  'nav.sms': 'SMS',
  'ss.subtitle': 'Text messages your shop sends to customers. Each one is off until you turn it on.',
  'ss.cost': 'Costs from your SMS balance.',
  'ss.linkTitle': 'SMS confirm link',
  'ss.linkHint':
    'When a customer does not answer your confirmation call, they get one SMS with a link to confirm or cancel the order. Never during your quiet hours.',
  'ss.linkSwitch': 'Send the confirm link by SMS',
  'ss.updatesTitle': 'Order update SMS',
  'ss.updatesHint': 'Order updates you set up in Customer messaging and Automation go out by SMS.',
  'ss.updatesSwitch': 'Send order updates by SMS',
  'ss.unavailable': 'Not available for your shop yet.',
  'ss.readOnly': 'Only a member who can manage settings can change these.',
  'ss.saved': 'Saved.',
  'ss.contactTitle': 'Customer contact number',
  'ss.contactHint':
    'Customers get this number in the confirm link SMS, order update SMS and when they ask the shop to call back. Leave it empty to use your pickup phone.',
  'ss.contactLabel': 'Mobile number',
  'ss.contactSave': 'Save number',
  'ss.contactReset': 'Use my pickup phone',
  'ss.contactFromPickup': 'Now: your pickup phone.',
  'ss.contactNone': 'No number yet: add one here or a pickup phone in Shop details.',
  'ss.contactInvalid': 'Enter a Bangladeshi mobile number, like 01712345678.',
} as const;

export type SmsSettingsKey = keyof typeof smsSettingsEn;

export const smsSettingsBn: Record<SmsSettingsKey, string> = {
  'nav.sms': 'SMS',
  'ss.subtitle': 'আপনার শপ থেকে গ্রাহককে যে SMS যায়। আপনি চালু না করা পর্যন্ত প্রতিটি বন্ধ থাকে।',
  'ss.cost': 'আপনার SMS ব্যালেন্স থেকে খরচ হয়।',
  'ss.linkTitle': 'SMS-এ কনফার্ম লিংক',
  'ss.linkHint':
    'গ্রাহক আপনার কনফার্মেশন কল না ধরলে, অর্ডার কনফার্ম বা বাতিল করার লিংকসহ একটি SMS পান। কোয়াইট আওয়ারে কখনো নয়।',
  'ss.linkSwitch': 'কনফার্ম লিংক SMS-এ পাঠান',
  'ss.updatesTitle': 'অর্ডার আপডেট SMS',
  'ss.updatesHint': 'গ্রাহককে মেসেজ ও অটোমেশনে আপনি যে অর্ডার আপডেট সেট করেছেন, সেগুলো SMS-এ যায়।',
  'ss.updatesSwitch': 'অর্ডারের আপডেট SMS-এ পাঠান',
  'ss.unavailable': 'আপনার শপে এখনো চালু হয়নি।',
  'ss.readOnly': 'শুধু সেটিংস পরিচালনার অনুমতি থাকা সদস্য এগুলো বদলাতে পারেন।',
  'ss.saved': 'সেভ হয়েছে।',
  'ss.contactTitle': 'গ্রাহকের জন্য যোগাযোগ নম্বর',
  'ss.contactHint':
    'কনফার্ম লিংকের SMS, অর্ডার আপডেট SMS এবং গ্রাহক শপকে কল ব্যাক করতে বললে গ্রাহক এই নম্বরটি পান। খালি রাখলে আপনার পিকআপ ফোন নম্বর ব্যবহার হবে।',
  'ss.contactLabel': 'মোবাইল নম্বর',
  'ss.contactSave': 'নম্বর সেভ করুন',
  'ss.contactReset': 'পিকআপ ফোন নম্বর ব্যবহার করুন',
  'ss.contactFromPickup': 'এখন: আপনার পিকআপ ফোন নম্বর।',
  'ss.contactNone': 'এখনো কোনো নম্বর নেই: এখানে দিন, অথবা শপের তথ্যে পিকআপ ফোন দিন।',
  'ss.contactInvalid': 'বাংলাদেশি মোবাইল নম্বর দিন, যেমন 01712345678।',
};
