/**
 * Network-first program (NETWORK_GLASS_PROMPT.md): the three apps' shells (Network,
 * Workstation, Creator Studio), their navigation (D4, D5) and the Settings pages.
 */
export const networkEn = {
  'nav.workWithCreators': 'Work with creators',
  'nav.moneyAndShop': 'Money and shop',
  'nav.payments': 'Payments',
  'nav.shopProfile': 'Shop profile',
  'nav.riskCheck': 'Risk check',

  'shell.networkTagline': 'Network',
  'shell.workstationTagline': 'Workstation',
  'shell.workstation': 'Workstation',
  'shell.backToNetwork': '← Network',
  'shell.yourApps': 'Your apps',
  'shell.appNetwork': 'ecomsbd Network',
  'shell.appNetworkSub': 'Creators, deals, payments',
  'shell.appWorkstationSub': 'Orders, couriers, COD money, stock',
  'shell.youAreHere': 'You are here',
  'shell.open': 'Open →',

  'acct.title': 'Settings',
  'acct.subtitle': 'Language, notifications, team and plan.',
  'acct.language': 'Language',
  'acct.languageHint': 'The language of ecomsbd in this browser.',
  'acct.notifications': 'Notifications',
  'acct.notificationsHint': 'Everything that happened in your network.',
  'acct.team': 'Team',
  'acct.teamHint': 'Who can work here, and what each person may do.',
  'acct.plan': 'Plan',
  'acct.planHint': 'A paid plan lowers the marketplace fee on every deal.',
  'acct.workstationLine': 'Courier, SMS and other Workstation settings are in the Workstation.',
  'acct.workstationSettings': 'Workstation settings',
  'acct.open': 'Open',
  'acct.account': 'Account',
};

export type NetworkKey = keyof typeof networkEn;

export const networkBn: Record<NetworkKey, string> = {
  'nav.workWithCreators': 'ক্রিয়েটরদের সাথে কাজ',
  'nav.moneyAndShop': 'টাকা ও শপ',
  'nav.payments': 'পেমেন্ট',
  'nav.shopProfile': 'শপ প্রোফাইল',
  'nav.riskCheck': 'রিস্ক চেক',

  'shell.networkTagline': 'নেটওয়ার্ক',
  'shell.workstationTagline': 'ওয়ার্কস্টেশন',
  'shell.workstation': 'ওয়ার্কস্টেশন',
  'shell.backToNetwork': '← নেটওয়ার্ক',
  'shell.yourApps': 'আপনার অ্যাপ',
  'shell.appNetwork': 'ecomsbd নেটওয়ার্ক',
  'shell.appNetworkSub': 'ক্রিয়েটর, ডিল, পেমেন্ট',
  'shell.appWorkstationSub': 'অর্ডার, কুরিয়ার, COD টাকা, স্টক',
  'shell.youAreHere': 'আপনি এখানে আছেন',
  'shell.open': 'খুলুন →',

  'acct.title': 'সেটিংস',
  'acct.subtitle': 'ভাষা, নোটিফিকেশন, টিম ও প্ল্যান।',
  'acct.language': 'ভাষা',
  'acct.languageHint': 'এই ব্রাউজারে ecomsbd-এর ভাষা।',
  'acct.notifications': 'নোটিফিকেশন',
  'acct.notificationsHint': 'আপনার নেটওয়ার্কে যা যা ঘটেছে।',
  'acct.team': 'টিম',
  'acct.teamHint': 'কে এখানে কাজ করতে পারেন, আর কে কী করতে পারেন।',
  'acct.plan': 'প্ল্যান',
  'acct.planHint': 'পেইড প্ল্যানে প্রতিটি ডিলে মার্কেটপ্লেস ফি কমে।',
  'acct.workstationLine': 'কুরিয়ার, SMS ও ওয়ার্কস্টেশনের অন্য সেটিংস ওয়ার্কস্টেশনেই আছে।',
  'acct.workstationSettings': 'ওয়ার্কস্টেশন সেটিংস',
  'acct.open': 'খুলুন',
  'acct.account': 'অ্যাকাউন্ট',
};
