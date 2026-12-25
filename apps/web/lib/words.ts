/**
 * Codes the API sends as they are (a category slug, a ledger event, a plan), in plain
 * words in both languages. A code this build has not met is shown as written, with its
 * separators removed: evidence, not noise.
 */
const WORDS: Record<string, readonly [en: string, bn: string]> = {
  // Deal categories and creator niches (backend/app/market/taxonomy.yaml).
  'womens-fashion': ["Women's fashion", 'মেয়েদের ফ্যাশন'],
  'mens-fashion': ["Men's fashion", 'ছেলেদের ফ্যাশন'],
  kids: ['Kids & baby', 'শিশু ও বেবি'],
  'beauty-skincare': ['Beauty & skincare', 'বিউটি ও স্কিনকেয়ার'],
  'health-personal-care': ['Health & personal care', 'স্বাস্থ্য ও পার্সোনাল কেয়ার'],
  'gadgets-accessories': ['Gadgets & accessories', 'গ্যাজেট ও এক্সেসরিজ'],
  'home-kitchen': ['Home & kitchen', 'ঘর ও রান্নাঘর'],
  'food-groceries': ['Food & groceries', 'খাবার ও মুদি'],
  'books-stationery': ['Books & stationery', 'বই ও স্টেশনারি'],
  'sports-fitness': ['Sports & fitness', 'খেলাধুলা ও ফিটনেস'],
  'jewellery-watches': ['Jewellery & watches', 'গয়না ও ঘড়ি'],
  'crafts-local': ['Crafts & local products', 'হস্তশিল্প ও দেশি পণ্য'],
  // A shop.
  ACTIVE: ['active', 'চালু'],
  SUSPENDED: ['suspended', 'স্থগিত'],
  PENDING_DELETION: ['pending deletion', 'মুছে ফেলার অপেক্ষায়'],
  // Where an order came from.
  MANUAL: ['manual', 'হাতে লেখা'],
  PASTE_PARSE: ['pasted text', 'পেস্ট করা লেখা'],
  CSV_IMPORT: ['CSV import', 'CSV ইমপোর্ট'],
  MESSENGER: ['Messenger', 'মেসেঞ্জার'],
  WHATSAPP: ['WhatsApp', 'হোয়াটসঅ্যাপ'],
  API: ['API', 'API'],
  SEEDING: ['free sample', 'ফ্রি স্যাম্পল'],
  STATEMENT: ['statement', 'স্টেটমেন্ট'],
  // Ledger events and payout adjustments.
  DELIVERY_CONFIRMED: ['delivery confirmed', 'ডেলিভারি নিশ্চিত'],
  PARTIAL_DELIVERY_CONFIRMED: ['partial delivery confirmed', 'আংশিক ডেলিভারি নিশ্চিত'],
  RETURN_CONFIRMED: ['return confirmed', 'রিটার্ন নিশ্চিত'],
  PAYOUT_APPLIED: ['payout applied', 'পেআউট যোগ হয়েছে'],
  PAYOUT_REVERSED: ['payout reversed', 'পেআউট ফেরত নেওয়া হয়েছে'],
  PROVIDER_DEDUCTION: ['courier deduction', 'কুরিয়ারের কাটা টাকা'],
  COURIER_CHARGE_APPLIED: ['courier charge', 'কুরিয়ার চার্জ'],
  RETURN_FEE_APPLIED: ['return fee', 'রিটার্ন ফি'],
  COD_FEE_APPLIED: ['COD fee', 'COD ফি'],
  MANUAL_ADJUSTMENT: ['manual adjustment', 'হাতে করা সমন্বয়'],
  WRITE_OFF: ['write-off', 'অনাদায়ী হিসেবে বাদ'],
  REVERSAL: ['reversal', 'উল্টানো এন্ট্রি'],
  COD_FEE: ['COD fee', 'COD ফি'],
  DELIVERY_FEE: ['delivery fee', 'ডেলিভারি ফি'],
  RETURN_FEE: ['return fee', 'রিটার্ন ফি'],
  TAX: ['tax', 'ট্যাক্স'],
  BONUS: ['bonus', 'বোনাস'],
  PENALTY: ['penalty', 'জরিমানা'],
  UNKNOWN_DEDUCTION: ['unknown deduction', 'অজানা কাটা টাকা'],
  // What a courier connection can do (backend/app/couriers/capabilities.py).
  credential_validation: ['key check', 'কী যাচাই'],
  create_single: ['single booking', 'একটি করে বুকিং'],
  create_bulk: ['bulk booking', 'একসাথে অনেক বুকিং'],
  status_lookup: ['status lookup', 'স্ট্যাটাস দেখা'],
  webhook: ['live status updates', 'লাইভ স্ট্যাটাস আপডেট'],
  balance: ['balance', 'ব্যালেন্স'],
  payouts: ['payouts', 'পেআউট'],
  returns: ['returns', 'রিটার্ন'],
  price_quote: ['price quote', 'খরচের হিসাব'],
  customer_stats: ['customer history', 'কাস্টমারের ইতিহাস'],
  auto_address: ['automatic address', 'স্বয়ংক্রিয় ঠিকানা'],
  cancel: ['cancel', 'বাতিল'],
  list_stores: ['store list', 'স্টোরের তালিকা'],
  payments: ['payments', 'পেমেন্ট'],
  payment_consignments: ['payment details', 'পেমেন্টের বিস্তারিত'],
  location_lookup: ['area list', 'এলাকার তালিকা'],
};

export function codeText(code: string | null | undefined, locale: string): string {
  if (!code) return '';
  const known = WORDS[code];
  if (known) return known[locale === 'bn' ? 1 : 0];
  const plain = code.replace(/[_-]/g, ' ');
  return code === code.toUpperCase() ? plain.toLowerCase() : plain;
}

/** A deal category or creator niche by its name; words a shop typed itself stay as typed. */
export function categoryText(value: string | null | undefined, locale: string): string {
  if (!value) return '';
  return WORDS[value]?.[locale === 'bn' ? 1 : 0] ?? value;
}
