'use client';

import { toBnDigits } from './digits.ts';
import { shellEn, shellBn } from './shell-strings';
import { homeEn, homeBn } from './home-strings';
import { personasEn, personasBn } from './personas';
import { paletteEn, paletteBn } from './palette';
import { appSettingsEn, appSettingsBn } from './app-settings';
import { listingsEn, listingsBn } from './listings';
import { analyticsEn, analyticsBn } from './analytics';
import { sellerFeedEn, sellerFeedBn } from './seller-feed';
import { opsEn, opsBn } from './ops-strings';
import { documentsEn, documentsBn } from './documents-strings';
import { manualPaymentEn, manualPaymentBn } from './manual-payment';
import { referralEn, referralBn } from './referral';
import { feedbackEn, feedbackBn } from './feedback';
import { autoCallEn, autoCallBn } from './auto-call';
import { marketEn, marketBn } from './market';
import { dealsEn, dealsBn } from './market-deals';
import { moneyEn, moneyBn } from './market-money';
import { discoveryEn, discoveryBn } from './discovery';
import { trustEn, trustBn } from './market-trust';
import { hireEn, hireBn } from './hire';
import { tiktokEn, tiktokBn } from './tiktok';
import { exploreEn, exploreBn } from './hire-explore';
import { workEn, workBn } from './hire-work';
import { deliverEn, deliverBn } from './hire-deliver';
import { ovEn, ovBn } from './overlay';
import { hireGrowthEn, hireGrowthBn } from './hire-growth';
import { hireIntelEn, hireIntelBn } from './hire-intel';
import { hireReviewEn, hireReviewBn } from './hire-review';
import { growthEn, growthBn } from './market-growth';
import { networkEn, networkBn } from './network-strings';
import type { MarketV2Key } from './market-v2-strings';
import type { NetworkScreenKey } from './network-screen-strings';
import type { SellerKey } from './seller-strings';
import type { StudioFinalKey } from './studio-final-strings';
import type { StudioWorkKey } from './studio-work-strings';
import type { WithdrawKey } from './withdraw-strings';
import type { WorkstationKey } from './workstation-strings';
import { plural } from './plural';

/**
 * English and Bangla for the dashboard.
 *
 * The wording follows the mobile app's: where the same business concept appears
 * in both, it is said the same way, because a seller who learns "COD outstanding"
 * on their phone should not meet a different phrase on the desktop. Provider and
 * technical terms stay English in both languages — COD, SKU, CSV, Pathao, RedX,
 * Steadfast — exactly as they do on mobile.
 */

export type Locale = 'en' | 'bn';

export const strings = {
  en: {
    ...shellEn,
    ...homeEn,
    ...personasEn,
    ...paletteEn,
    ...appSettingsEn,
    ...listingsEn,
    ...analyticsEn,
    ...sellerFeedEn,
    ...opsEn,
    ...documentsEn,
    ...manualPaymentEn,
    ...referralEn,
    ...feedbackEn,
    ...autoCallEn,
    ...marketEn,
    ...dealsEn,
    ...moneyEn,
    ...discoveryEn,
    ...trustEn,
    ...hireEn,
    ...tiktokEn,
    ...exploreEn,
    ...workEn,
    ...deliverEn,
    ...ovEn,
    ...hireGrowthEn,
    ...hireIntelEn,
    ...hireReviewEn,
    ...growthEn,
    ...networkEn,
    'ins.from': 'From',
    'ins.to': 'To',
    'app.name': 'ecomsbd',
    'app.tagline': 'Sellers and creators, together',

    'nav.orders': 'Orders',
    'nav.customers': 'Customers',
    'nav.messaging': 'Messages to buyers',
    'nav.sources': 'Where orders come from',
    'nav.developers': 'Developers',
    'nav.network': 'Risk & network',
    'nav.automation': 'Automatic steps',
    'nav.products': 'Products',
    'nav.couriers': 'Couriers',
    'nav.money': 'Money',
    'nav.reconciliation': 'Match a courier payment',
    'nav.imports': 'Imports',
    'nav.settings': 'Settings',
    'nav.operations': 'Operations',
    'nav.finance': 'Finance',
    'nav.shop': 'Shop',

    'auth.title': 'Sign in',
    'auth.subtitle': 'Use Google, Apple, or the email and password for your ecomsbd account.',
    'auth.continueWithGoogle': 'Continue with Google',
    'auth.or': 'or',
    'auth.email': 'Email',
    'auth.password': 'Password',
    'auth.signIn': 'Sign in',
    'auth.signingIn': 'Signing in…',
    'auth.signOut': 'Sign out',
    'auth.failed': 'That email and password did not match.',
    'auth.googleIncomplete':
      'Google sign-in did not finish. You can try again, or sign in with your email.',
    'auth.needed': 'Please sign in to continue.',

    'common.loading': 'Loading…',
    'common.retry': 'Try again',
    'common.none': 'None',
    'common.close': 'Close',
    'common.cancel': 'Cancel',
    'common.next': 'Next',
    'common.previous': 'Previous',
    'common.selected': 'selected',
    'common.pickAll': 'Pick all on this page',
    'common.couldNotLoad': 'Could not load this.',
    'common.notDone': 'This was not done.',
    'common.language': 'Language',
    'legal.privacy': 'Privacy Policy',
    'legal.terms': 'Terms of Service',
    'auth.agreePrefix': 'By creating an account you agree to the',
    'auth.agreeAnd': 'and the',
    'auth.agreeSuffix': '.',
    'legal.deletion': 'Account deletion help',
    'orders.order': 'Order',
    'orders.customer': 'Customer',
    'orders.courier': 'Courier',
    'orders.cod': 'COD',
    'orders.profit': 'Profit',
    'orders.actions': 'Actions',
    'orders.view': 'View',
    'orders.detail': 'Order detail',
    'orders.items': 'Items',
    'orders.noCourier': 'Not booked',
    'dash.codOutstandingHint': 'Collected by couriers, not yet paid to you.',
    'dash.awaitingPayout': 'Awaiting payout',
    'dash.returns': 'Returns',
    'dash.profit': 'Profit',

    'cust.title': 'Customers',
    'cust.searchHint': 'Name or phone',
    'cust.name': 'Customer',
    'cust.phone': 'Phone',
    'cust.orders': 'Orders',
    'cust.delivered': 'Delivered',
    'cust.returned': 'Returned',
    'cust.revenue': 'Revenue',
    'cust.empty': 'No customers yet.',
    'prod.stock': 'Stock',
    'cour.subtitle': 'Which couriers this shop can book with.',
    'cour.provider': 'Courier',
    'cour.state': 'State',
    'cour.capabilities': 'What it can do',
    'money.total': 'Total',
    'recon.subtitle':
      'Money that did not arrive, arrived short, or could not be placed.',
    'recon.cases': 'Open cases',
    'rv.manualCourier': 'Own delivery',

    'team.title': 'Team',
    'team.subtitle': 'Who can do what in this shop.',
    'team.member': 'Member',
    'team.role': 'Role',
    'team.joined': 'Joined',
    'team.invitations': 'Invitations waiting',
    'team.invited': 'Invited',
    'team.expires': 'Expires',
    'team.empty': 'Just you so far.',

    'set.shopName': 'Shop name',
    'set.category': 'Category',
    'set.timezone': 'Timezone',
    'set.currency': 'Currency',
    'set.pickup': 'Pickup address',
    'set.orderPrefix': 'Order number prefix',

    'err.forbidden': 'Your role does not allow this.',
    'err.offline': 'Could not reach the server.',

    'nav.returns': 'Returns',
    'nav.notifications': 'Notifications',
    'notif.title': 'Notifications',
    'notif.subtitle':
      'Alerts raised from your own data. Everything is kept here whether or not a push arrived.',
    'notif.all': 'Everything',
    'notif.unread': 'Unread',
    'notif.category': 'Category',
    'notif.cat.all': 'All categories',
    'notif.cat.MONEY': 'Money & payouts',
    'notif.cat.RECONCILIATION': 'Reconciliation',
    'notif.cat.COURIER': 'Courier',
    'notif.cat.RETURNS': 'Returns & RTO',
    'notif.cat.INVENTORY': 'Inventory',
    'notif.cat.IMPORTS': 'Imports',
    'notif.cat.ORDERS': 'Orders',
    'notif.sev.all': 'All priorities',
    'notif.cat.SUMMARY': 'Summary',
    'notif.markAll': 'Mark all read',
    'notif.markRead': 'Mark read',
    'notif.open': 'Open',
    'notif.new': 'New',
    'notif.read': 'Read',
    'notif.resolved': 'Resolved',
    'notif.empty': 'Nothing needs you right now',
    'notif.emptyHint': 'Overdue COD, settlement mismatches, stuck parcels and similar alerts appear here.',
    'notif.loadMore': 'Load more',
    'notif.prefsTitle': 'What you are told about',
    'notif.prefsHint':
      'Turning a category off hides it from your notifications and stops its pushes — for you only, not for the rest of the team.',
    'notif.on': 'On',
    'notif.off': 'Off',
  },

  bn: {
    ...shellBn,
    ...homeBn,
    ...personasBn,
    ...paletteBn,
    ...appSettingsBn,
    ...listingsBn,
    ...analyticsBn,
    ...sellerFeedBn,
    ...opsBn,
    ...documentsBn,
    ...manualPaymentBn,
    ...referralBn,
    ...feedbackBn,
    ...autoCallBn,
    ...marketBn,
    ...dealsBn,
    ...moneyBn,
    ...discoveryBn,
    ...trustBn,
    ...hireBn,
    ...tiktokBn,
    ...exploreBn,
    ...workBn,
    ...deliverBn,
    ...ovBn,
    ...hireGrowthBn,
    ...hireIntelBn,
    ...hireReviewBn,
    ...growthBn,
    ...networkBn,
    'ins.from': 'শুরু',
    'ins.to': 'শেষ',
    'app.name': 'ecomsbd',
    'app.tagline': 'সেলার ও ক্রিয়েটর, একসাথে',

    'nav.orders': 'অর্ডার',
    'nav.customers': 'কাস্টমার',
    'nav.messaging': 'ক্রেতাকে মেসেজ',
    'nav.sources': 'অর্ডার কোথা থেকে আসে',
    'nav.developers': 'ডেভেলপার',
    'nav.network': 'রিস্ক ও নেটওয়ার্ক',
    'nav.automation': 'নিজে থেকে চলা কাজ',
    'nav.products': 'পণ্য',
    'nav.couriers': 'কুরিয়ার',
    'nav.money': 'টাকা',
    'nav.reconciliation': 'কুরিয়ারের টাকা মেলান',
    'nav.imports': 'ইমপোর্ট',
    'nav.settings': 'সেটিংস',
    'nav.operations': 'পরিচালনা',
    'nav.finance': 'হিসাব',
    'nav.shop': 'দোকান',

    'auth.title': 'সাইন ইন',
    'auth.subtitle': 'Google বা Apple দিয়ে, অথবা আপনার ecomsbd অ্যাকাউন্টের ইমেইল ও পাসওয়ার্ড দিয়ে সাইন ইন করুন।',
    'auth.continueWithGoogle': 'Google দিয়ে চালিয়ে যান',
    'auth.or': 'অথবা',
    'auth.email': 'ইমেইল',
    'auth.password': 'পাসওয়ার্ড',
    'auth.signIn': 'সাইন ইন',
    'auth.signingIn': 'সাইন ইন হচ্ছে…',
    'auth.signOut': 'সাইন আউট',
    'auth.failed': 'এই ইমেইল ও পাসওয়ার্ড মেলেনি।',
    'auth.googleIncomplete':
      'Google সাইন ইন শেষ হয়নি। আবার চেষ্টা করতে পারেন, বা ইমেইল দিয়ে সাইন ইন করুন।',
    'auth.needed': 'চালিয়ে যেতে সাইন ইন করুন।',

    'common.loading': 'লোড হচ্ছে…',
    'common.retry': 'আবার চেষ্টা করুন',
    'common.none': 'কিছু না',
    'common.close': 'বন্ধ করুন',
    'common.cancel': 'বাতিল',
    'common.next': 'পরের',
    'common.previous': 'আগের',
    'common.selected': 'বাছাই করা',
    'common.pickAll': 'এই পাতার সব বাছুন',
    'common.couldNotLoad': 'এটি লোড করা যায়নি।',
    'common.notDone': 'কাজটি হয়নি।',
    'common.language': 'ভাষা',
    'legal.privacy': 'গোপনীয়তা নীতি',
    'legal.terms': 'সেবার শর্তাবলি',
    'auth.agreePrefix': 'অ্যাকাউন্ট খুললে আপনি',
    'auth.agreeAnd': 'ও',
    'auth.agreeSuffix': ' মেনে নিচ্ছেন।',
    'legal.deletion': 'অ্যাকাউন্ট মুছে ফেলার সহায়তা',
    'orders.order': 'অর্ডার',
    'orders.customer': 'কাস্টমার',
    'orders.courier': 'কুরিয়ার',
    'orders.cod': 'COD',
    'orders.profit': 'লাভ',
    'orders.actions': 'কাজ',
    'orders.view': 'দেখুন',
    'orders.detail': 'অর্ডারের বিস্তারিত',
    'orders.items': 'পণ্য',
    'orders.noCourier': 'বুক হয়নি',
    'dash.codOutstandingHint': 'কুরিয়ার তুলেছে, আপনাকে এখনও দেয়নি।',
    'dash.awaitingPayout': 'পেআউটের অপেক্ষায়',
    'dash.returns': 'ফেরত',
    'dash.profit': 'লাভ',

    'cust.title': 'কাস্টমার',
    'cust.searchHint': 'নাম বা ফোন',
    'cust.name': 'কাস্টমার',
    'cust.phone': 'ফোন',
    'cust.orders': 'অর্ডার',
    'cust.delivered': 'ডেলিভারি',
    'cust.returned': 'ফেরত',
    'cust.revenue': 'আয়',
    'cust.empty': 'এখনও কোনো কাস্টমার নেই।',
    'prod.stock': 'স্টক',
    'cour.subtitle': 'এই দোকান কোন কুরিয়ারে বুক করতে পারে।',
    'cour.provider': 'কুরিয়ার',
    'cour.state': 'অবস্থা',
    'cour.capabilities': 'কী কী পারে',
    'money.total': 'মোট',
    'recon.subtitle':
      'যে টাকা আসেনি, কম এসেছে, বা কোথায় বসবে বোঝা যায়নি।',
    'recon.cases': 'খোলা কেস',
    'rv.manualCourier': 'নিজস্ব ডেলিভারি',

    'team.title': 'টিম',
    'team.subtitle': 'এই দোকানে কে কী করতে পারেন।',
    'team.member': 'সদস্য',
    'team.role': 'দায়িত্ব',
    'team.joined': 'যোগ দিয়েছেন',
    'team.invitations': 'অপেক্ষমাণ আমন্ত্রণ',
    'team.invited': 'আমন্ত্রণ',
    'team.expires': 'মেয়াদ',
    'team.empty': 'এখনও শুধু আপনি।',

    'set.shopName': 'দোকানের নাম',
    'set.category': 'ধরন',
    'set.timezone': 'টাইমজোন',
    'set.currency': 'মুদ্রা',
    'set.pickup': 'পিকআপ ঠিকানা',
    'set.orderPrefix': 'অর্ডার নম্বরের প্রিফিক্স',

    'err.forbidden': 'আপনার দায়িত্বে এটি করা যায় না।',
    'err.offline': 'সার্ভারে পৌঁছানো যায়নি।',

    'nav.returns': 'রিটার্ন',
    'nav.notifications': 'নোটিফিকেশন',
    'notif.title': 'নোটিফিকেশন',
    'notif.subtitle':
      'আপনার নিজের ডেটা থেকে তৈরি সতর্কবার্তা। পুশ আসুক বা না আসুক, সবকিছু এখানে জমা থাকে।',
    'notif.all': 'সব',
    'notif.unread': 'অপঠিত',
    'notif.category': 'বিভাগ',
    'notif.cat.all': 'সব বিভাগ',
    'notif.cat.MONEY': 'টাকা ও পেআউট',
    'notif.cat.RECONCILIATION': 'মিলিয়ে দেখা',
    'notif.cat.COURIER': 'কুরিয়ার',
    'notif.cat.RETURNS': 'রিটার্ন ও RTO',
    'notif.cat.INVENTORY': 'স্টক',
    'notif.cat.IMPORTS': 'ইমপোর্ট',
    'notif.cat.ORDERS': 'অর্ডার',
    'notif.sev.all': 'সব গুরুত্ব',
    'notif.cat.SUMMARY': 'সারসংক্ষেপ',
    'notif.markAll': 'সব পড়া হয়েছে',
    'notif.markRead': 'পড়া হয়েছে',
    'notif.open': 'খুলুন',
    'notif.new': 'নতুন',
    'notif.read': 'পড়া',
    'notif.resolved': 'মিটে গেছে',
    'notif.empty': 'এখন আপনার কিছু করার নেই',
    'notif.emptyHint': 'বকেয়া COD, সেটেলমেন্টের অমিল, আটকে থাকা পার্সেলের মতো সতর্কবার্তা এখানে আসবে।',
    'notif.loadMore': 'আরও দেখুন',
    'notif.prefsTitle': 'কী কী বিষয়ে জানানো হবে',
    'notif.prefsHint':
      'কোনো বিভাগ বন্ধ করলে সেটি আপনার নোটিফিকেশন থেকে সরে যাবে আর পুশও আসবে না — শুধু আপনার জন্য, টিমের বাকিদের জন্য নয়।',
    'notif.on': 'চালু',
    'notif.off': 'বন্ধ',
  },
} as const;

/**
 * Every key the app may ask for: the dictionary above plus the strings that load
 * with their screens (`registerStrings`; Q-1 item 4 keeps them off pages that do
 * not show those screens).
 */
export type StringKey = keyof (typeof strings)['en'] | NetworkScreenKey | MarketV2Key | SellerKey | StudioFinalKey | StudioWorkKey | WithdrawKey | WorkstationKey;

/** Adds a screen's strings to the dictionary (idempotent; called at module load). */
export function registerStrings(en: Record<string, string>, bn: Record<string, string>): void {
  Object.assign(strings.en as Record<string, string>, en);
  Object.assign(strings.bn as Record<string, string>, bn);
}

const shopWords: Record<Locale, Record<string, string>> = { en: {}, bn: {} };

/** A shop's own words for keys the Studio has too (`seller-words.ts`). */
export function registerShopWords(en: Record<string, string>, bn: Record<string, string>): void {
  Object.assign(shopWords.en, en);
  Object.assign(shopWords.bn, bn);
}

export function translate(
  locale: Locale,
  key: StringKey,
  vars?: Record<string, string | number>,
  shop = false,
): string {
  const table = strings[locale] ?? strings.en;
  // Falling back to English rather than showing the key: a missing Bangla
  // string should read as English, not as `orders.title`.
  let value: string = (shop ? shopWords[locale]?.[key] : undefined) ?? (table as Record<string, string>)[key] ?? (strings.en as Record<string, string>)[key] ?? key;
  if (vars) {
    value = plural(value, vars);
    for (const [name, replacement] of Object.entries(vars)) {
      // A count reads in the page's own digits; text (a phone, a code) stays as it is.
      const text = locale === 'bn' && typeof replacement === 'number' ? toBnDigits(String(replacement)) : String(replacement);
      value = value.replaceAll(`{${name}}`, text);
    }
  }
  return value;
}
