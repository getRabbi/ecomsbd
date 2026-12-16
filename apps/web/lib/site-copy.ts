/**
 * WP-S1: every word on the public site, Bangla first, English beside it.
 *
 * Paired like the legal pages, so the two languages cannot drift apart (a test
 * compares their shapes). Each line is a public claim: it describes how the
 * product works, and the page decides from the site config whether the
 * feature it belongs to is live, "Coming soon" or hidden. Nothing here counts
 * users, quotes a customer or names a partner.
 */

export type SiteLocale = 'en' | 'bn';

const bn = {
  meta: {
    title: 'ecomsbd — ফেসবুক সেলার আর ক্রিয়েটরদের নেটওয়ার্ক',
    description:
      'ক্রিয়েটরদের দিয়ে পণ্য বিক্রি করান, কমিশন দিন শুধু ডেলিভারি হওয়া অর্ডারে। অর্ডার, কুরিয়ার আর COD-এর হিসাব এক জায়গায়।',
    ogAlt: 'ecomsbd — সেলার আর ক্রিয়েটরদের নেটওয়ার্ক',
  },
  common: {
    preview: 'প্রিভিউ · নমুনা তথ্য',
    previewShop: 'প্রিভিউ · নমুনা দোকান',
    live: 'চালু',
    early: 'আর্লি অ্যাক্সেস',
    requestAccess: 'অ্যাক্সেস চান',
    soon: 'শীঘ্রই আসছে',
    sample: 'নমুনা',
    skip: 'মূল অংশে যান',
  },
  nav: {
    label: 'প্রধান মেনু',
    sellers: 'সেলারদের জন্য',
    creators: 'ক্রিয়েটরদের জন্য',
    deals: 'ডিল',
    explore: 'ক্রিয়েটর খুঁজুন',
    fees: 'ফি',
    howItWorks: 'কীভাবে কাজ করে',
    login: 'লগ ইন',
    getStarted: 'শুরু করুন',
    close: 'বন্ধ করুন',
    menu: 'মেনু',
    imSeller: 'আমি সেলার',
    imSellerHint: 'শপ চালাই, ক্রিয়েটরদের দিয়ে বিক্রি করাতে চাই',
    imCreator: 'আমি ক্রিয়েটর',
    imCreatorHint: 'কনটেন্ট বানাই, ডিল থেকে আয় করতে চাই',
    switchTo: 'English',
    yourCourier: 'আপনার কুরিয়ার',
    switchToLabel: 'Read this page in English',
  },
  hero: {
    eyebrow: 'ফেসবুক সেলার আর ক্রিয়েটরদের নেটওয়ার্ক',
    title: 'সেলার আনে পণ্য। ক্রিয়েটর আনে ক্রেতা।',
    sub: 'ecomsbd দুজনকে মেলায়, প্রতিটা অর্ডার ডেলিভারি পর্যন্ত ট্র্যাক করে, আর টাকার হিসাব ঠিক রাখে।',
    jumpLabel: 'আপনি কে?',
    seller: {
      title: 'সেলারদের জন্য',
      line1: 'ক্রিয়েটররা ফেসবুক, ইউটিউব আর টিকটকে আপনার পণ্য বিক্রি করে।',
      line2: 'টাকা দিন শুধু ডেলিভারি হওয়া অর্ডারে, অথবা ভিডিওর জন্য ঠিক করা দামে।',
      cta: 'ফ্রি-তে সেলার হিসেবে শুরু করুন',
      jump: 'আমি সেলার',
    },
    creator: {
      title: 'ক্রিয়েটরদের জন্য',
      line1: 'পছন্দের পণ্য বেছে নিজের লিংক শেয়ার করুন।',
      line2: 'প্রতিটা ডেলিভারি হওয়া অর্ডারে আয়, আর ভিডিও সেগমেন্ট, ওভারলে ও রিলের জন্য পেমেন্ট।',
      cta: 'ফ্রি-তে ক্রিয়েটর হিসেবে যোগ দিন',
      jump: 'আমি ক্রিয়েটর',
    },
    object: {
      shop: 'আপনার শপ',
      handle: '@creator',
      code: 'CREATOR10',
      newOrder: 'নতুন অর্ডার',
      codeLabel: 'কোড',
      confirmed: 'কনফার্মড',
      delivered: 'ডেলিভারড',
      commission: 'কমিশন',
      product: 'সুতির থ্রি-পিস',
    },
    stack: {
      seller: {
        title: 'আপনার ঈদ কুর্তির জন্য মিলেছে',
        badge: 'আপনার জন্য',
        invite: 'ইনভাইট',
        creators: [
          ['ন', 'নারী পোশাকের ক্রিয়েটর', 'ফেসবুক ৪৮ হাজার · ৯১% ডেলিভারড'],
          ['শা', 'শাড়ির ক্রিয়েটর', 'টিকটক ৭৩ হাজার · ৮৮% ডেলিভারড'],
          ['ফ', 'ফ্যাশন ডায়েরি', 'ফেসবুক ৯২ হাজার · ৯৪% ডেলিভারড'],
        ],
        order: 'অর্ডার #১০৫২ · কোড MIM12',
        delivered: 'ডেলিভারড',
        pay: 'ক্রিয়েটরকে দেবেন',
        returned: 'ফেরত পার্সেলে কোনো কমিশন নেই।',
      },
      creator: {
        tag: 'ঈদ কুর্তি · ৩ রঙ',
        shop: 'ভেরিফায়েড শপ',
        verified: '✓ ভেরিফায়েড',
        earn: 'প্রতি ডেলিভারড অর্ডারে আপনার আয়',
        chips: ['ক্রেতারা পাবেন ১০% ছাড়', 'ফ্রি স্যাম্পল'],
        take: 'ডিলটি নিন',
        link: 'আপনার লিংক · কোড MIM12',
        url: 'ecomsbd.com/go/MIM12',
        week: 'এই সপ্তাহে ডেলিভারড',
        weekCount: '৯',
        bkash: 'বিকাশে যাচ্ছে',
      },
    },
  },
  flow: {
    eyebrow: 'কীভাবে কাজ করে',
    title: 'একটা অর্ডার, শুরু থেকে শেষ',
    steps: ['ডিল', 'শেয়ার', 'অর্ডার', 'ডেলিভারি', 'কমিশন'],
    product: 'সুতির থ্রি-পিস',
    shop: 'আপনার শপ',
    handle: '@creator',
    code: 'CREATOR10',
    perDelivered: 'প্রতি ডেলিভারিতে',
    shared: 'লিংক শেয়ার করেছেন',
    order: 'নতুন অর্ডার',
    district: 'মিরপুর, ঢাকা',
    codeLabel: 'কোড',
    courier: 'কুরিয়ার',
    delivered: 'ডেলিভারড',
    commission: 'কমিশন',
    payable: 'রিটার্নের সময় পার হলে পেমেন্টযোগ্য',
    more: 'বিস্তারিত দেখুন',
  },
  split: {
    title: 'আপনি কী পাবেন',
    label: 'কার জন্য দেখবেন',
    seller: {
      tab: 'সেলার',
      items: ['কয়েক মিনিটেই ক্রিয়েটর খুঁজে তুলনা', 'অর্ডার আর কুরিয়ার এক জায়গায়', 'কমিশনের হিসাব আসল ডেলিভারি থেকে'],
    },
    creator: {
      tab: 'ক্রিয়েটর',
      items: ['আপনার অডিয়েন্সের সাথে মেলে এমন ডিল', 'নিজের লিংক, কোড আর আয়ের টাইমলাইন', 'পেইড ভিডিও কাজে যাচাইকৃত ভিউ'],
    },
  },
  modes: {
    eyebrow: 'একসাথে কাজের ধরন',
    title: 'চারভাবে একসাথে কাজ',
    lead: 'বিক্রির উপর কমিশন, নাকি নির্দিষ্ট কাজের জন্য পেমেন্ট — যেটা আপনার পণ্যের জন্য ঠিক।',
    dealNote: 'শুধু ডেলিভারিতে কমিশন',
    payLabel: 'পেমেন্ট',
    items: {
      commission: {
        name: 'কমিশন ডিল',
        body: 'প্রতিটি ডেলিভারড অর্ডারে নির্দিষ্ট টাকা বা শতাংশ। যত ক্রিয়েটর চান, ডিলটা নিতে পারেন।',
        pay: 'ডেলিভারির পর, প্রতি অর্ডারে',
      },
      campaign: {
        name: 'ক্যাম্পেইন ও বিড',
        body: 'ব্রিফ আর বাজেট দিন। ক্রিয়েটররা সিল করা বিড পাঠান, আপনি শর্টলিস্ট করে হায়ার করেন।',
        pay: 'যে দামে হায়ার, সেই দামে',
      },
      direct: {
        name: 'সরাসরি হায়ার',
        body: 'ক্রিয়েটরের রেট কার্ড থেকে প্যাকেজ বেছে এক ধাপেই হায়ার করুন।',
        pay: 'প্যাকেজের দামে',
      },
      swarm: {
        name: 'সোয়ার্ম',
        body: 'এক দামে একসাথে অনেক ছোট ক্রিয়েটর — নতুন পণ্য লঞ্চের জন্য।',
        pay: 'প্রতি স্লটে এক দাম',
      },
    },
    bids: {
      creator: 'ক্রিয়েটর',
      platform: 'প্ল্যাটফর্ম',
      views: 'মিডিয়ান ভিউ',
      bid: 'বিড',
      sealed: 'অন্য ক্রিয়েটররা দেখেন না',
    },
    hire: ['হায়ার', 'স্ক্রিপ্ট অনুমোদন', 'পোস্ট', 'পোস্ট যাচাই', 'সেটেল'],
    swarm: { filled: '{n}টি স্লটের {m}টি পূর্ণ', perSlot: 'প্রতি স্লট' },
  },
  placements: {
    eyebrow: 'স্পনসরড কনটেন্ট',
    title: 'ভিডিওর ঠিক কোথায় আপনার ব্র্যান্ড',
    lead: 'হায়ারের আগেই প্লেসমেন্ট, সময় আর দামের ধরন ঠিক করুন। চুক্তিতে যা লেখা, পোস্ট সেটার সাথেই মেলানো হয়।',
    tabsLabel: 'প্লেসমেন্ট',
    items: {
      midroll: { name: 'মিড-রোল সেগমেন্ট', body: 'ভিডিওর মাঝখানে আপনার পণ্যের জন্য আলাদা একটা অংশ।' },
      lowerThird: { name: 'লোয়ার-থার্ড', body: 'নিচের দিকে আপনার নাম, অফার আর কোডসহ একটা ব্যানার।' },
      corner: { name: 'কর্নার ব্যাজ', body: 'কোণে ছোট লোগো আর QR — পুরো ভিডিও জুড়ে বা নির্দিষ্ট সময়ে।' },
      topBanner: { name: 'টপ ব্যানার', body: 'উপরের দিকে সরু একটা অফার লাইন।' },
      endCard: { name: 'এন্ড কার্ড', body: 'ভিডিওর শেষে পণ্য, দাম আর অর্ডারের লিংক।' },
      short: { name: 'শর্ট / রিল', body: 'খাড়া ছোট ভিডিও, ক্যাপশনে কোড আর লিংক।' },
    },
    frame: {
      title: 'এক বাজেটে পাঁচটা ঈদ লুক',
      channel: '@creator',
      code: 'CREATOR10',
      sponsored: 'স্পনসরড',
      offer: '১০% ছাড় · কোড CREATOR10',
      segment: 'স্পনসরড অংশ',
      order: 'অর্ডার করুন',
      caption: 'থ্রি-পিসটা কোথায় পাবেন? কোড CREATOR10 — লিংক নিচে',
    },
    pricingTitle: 'দামের ধরন',
    pricing: {
      flat: { name: 'ফ্ল্যাট ফি', body: 'একটা কাজের জন্য একটা দাম।' },
      cpm: { name: 'প্রতি ১,০০০ যাচাইকৃত ভিউ', body: 'ভিউ পড়া হয় প্ল্যাটফর্মের API থেকে, সর্বোচ্চ সীমাসহ।' },
      cpc: { name: 'প্রতি ক্লিক', body: 'ecomsbd লিংকে আসল ক্লিক, বট বাদ দিয়ে।' },
      delivered: { name: 'ডেলিভারড অর্ডারে', body: 'কোড বা লিংক থেকে আসা ডেলিভারড অর্ডারে কমিশন।' },
    },
  },
  live: {
    dealsTitle: 'এখন চলছে এমন ডিল',
    dealsAll: 'সব ডিল',
    creatorsTitle: 'উঠতি ক্রিয়েটর',
    creatorsAll: 'ক্রিয়েটর খুঁজুন',
    perDelivered: 'প্রতি ডেলিভারিতে',
    by: '{seller}',
    from: '{amount} থেকে',
    level: 'লেভেল {n}',
    views: 'মিডিয়ান ভিউ',
    verified: 'যাচাই করা',
  },
  business: {
    eyebrow: 'সেলারদের জন্য',
    title: 'ক্রিয়েটর আর পুরো ব্যবসা, এক জায়গায়',
    body: 'নেটওয়ার্ক দিয়ে শুরু করুন। পুরো বিজনেস ড্যাশবোর্ড যেকোনো সময় চালু করুন — ফ্রি, আর চাইলে বন্ধও করতে পারবেন।',
    dashboard: {
      title: 'বিজনেস ড্যাশবোর্ড',
      items: [
        'প্রতিটি অর্ডারের লাভ',
        'COD রিকনসিলিয়েশন',
        'ইনভেন্টরি আর কেনাকাটা',
        'অটোমেশন',
        'SMS ক্যাম্পেইন',
        'ইনবক্সের মেসেজ থেকে অর্ডার',
      ],
    },
    switcher: { network: 'নেটওয়ার্ক', business: 'বিজনেস' },
    screen: {
      today: 'আজকের অর্ডার',
      toShip: 'পাঠানো বাকি',
      codDue: 'কুরিয়ারের কাছে COD',
      profit: 'এই মাসের লাভ',
      orders: 'অর্ডার',
      order: 'অর্ডার',
      amount: 'COD',
      courier: 'কুরিয়ার',
      status: 'স্ট্যাটাস',
      statuses: ['কনফার্মড', 'পথে', 'ডেলিভারড', 'ডেলিভারড'],
      reconcile: 'রিকনসিলিয়েশন',
      matched: 'Steadfast পেমেন্ট মিলেছে',
      mismatch: '২টি পার্সেলের অঙ্কে গরমিল',
    },
  },
  fees: {
    eyebrow: 'ফি',
    title: 'কত দেবেন, আগেই জানুন',
    lead: 'ফ্রিতে শুরু করুন। প্ল্যান নিলে ফি কমে, সীমা বাড়ে।',
    plan: 'প্ল্যান',
    monthly: 'মাসিক',
    perMonth: '/মাস',
    free: 'ফ্রি',
    dealFee: 'কমিশন ডিলে প্ল্যাটফর্ম ফি',
    dealFeeNote: 'কমিশনের উপর, সেলার দেন',
    hireFee: 'হায়ারে সেলারের ফি',
    hireFeeNote: 'হায়ারের অঙ্কের উপর',
    orders: 'মাসে অর্ডার',
    couriers: 'কুরিয়ার অ্যাকাউন্ট',
    sms: 'মাসে SMS',
    team: 'টিম মেম্বার',
    unlimited: 'আনলিমিটেড',
    creators: 'ক্রিয়েটরদের জন্য: কমিশন ডিলে কোনো ফি নেই।',
    creatorsHire: 'হায়ারে ক্রিয়েটরের ফি {fee}।',
    save: 'প্ল্যানে ফি কম: Starter-এ কমিশন ডিলের ফি {from} থেকে নেমে {to}।',
    promo: 'লঞ্চ অফার: {until} পর্যন্ত কমিশন ডিলের ফি {fee}।',
    freeLaunch: 'ফ্রি লঞ্চ: এখন প্রতিটি শপ সব ফিচার ফ্রিতে পায়। পেইড প্ল্যান খুললে নিচের মাসিক দাম প্রযোজ্য হবে।',
    earlyBoth: 'কমিশন ডিল আর ক্রিয়েটর হায়ার ধাপে ধাপে খুলছে। এই ফি প্রযোজ্য হয় আপনার শপে চালু হওয়ার পর থেকে।',
    earlyDeals: 'কমিশন ডিল ধাপে ধাপে খুলছে। এর ফি প্রযোজ্য হয় আপনার শপে চালু হওয়ার পর থেকে।',
    earlyHires: 'ক্রিয়েটর হায়ার ধাপে ধাপে খুলছে। এর ফি প্রযোজ্য হয় আপনার শপে চালু হওয়ার পর থেকে।',
    all: 'সব ফি দেখুন',
    oneLine: 'শুরু ফ্রি · প্ল্যান অনুযায়ী কমিশনের {from} → {to}',
  },
  faq: {
    eyebrow: 'প্রশ্নোত্তর',
    stillQuestion: 'আরও প্রশ্ন আছে?',
    talkToSupport: 'সাপোর্টে কথা বলুন',
    title: 'যা সবাই প্রথমে জানতে চান',
    what: {
      q: 'ecomsbd আসলে কী?',
      a: 'ফেসবুকে যারা পণ্য বিক্রি করেন আর যারা কনটেন্ট বানান, তাদের একসাথে কাজের জায়গা। সেলার পণ্য দেন, ক্রিয়েটর বিক্রি করেন; প্রতিটা অর্ডার ডেলিভারি পর্যন্ত ট্র্যাক হয়, আর কমিশনের হিসাবও হয় নিজে থেকেই।',
    },
    pay: {
      q: 'কমিশন কখন, কীভাবে দিতে হয়?',
      direct:
        'শুধু ডেলিভারি হওয়া অর্ডারের কমিশন। রিটার্নের সময় পার হলে কমিশন সাপ্তাহিক স্টেটমেন্টে ওঠে; আপনি ক্রিয়েটরকে bKash, Nagad বা ব্যাংকে পাঠিয়ে “পেইড” করে দেন। প্ল্যাটফর্ম ফি মাসে একবার বিল হয়।',
      escrow:
        'শুধু ডেলিভারি হওয়া অর্ডারের কমিশন। আপনি আগে ওয়ালেটে টাকা রাখেন; রিটার্নের সময় পার হলে ফি কেটে কমিশন ক্রিয়েটরের কাছে যায়।',
    },
    returns: {
      q: 'অর্ডার রিটার্ন হলে কী হয়?',
      a: 'পেমেন্টের আগে রিটার্ন বা বাতিল হলে সেই অর্ডারের কমিশন বাতিল। পেমেন্টের পরে হলে পরের স্টেটমেন্টে সমন্বয় হয়।',
    },
    couriers: {
      q: 'কোন কোন কুরিয়ার চলে?',
      a: '{couriers} — অ্যাপ থেকেই বুকিং আর ট্র্যাকিং।',
    },
    customers: {
      q: 'ক্রিয়েটর কি আমার কাস্টমারের তথ্য দেখেন?',
      a: 'না। ক্রিয়েটর দেখেন অর্ডারের নম্বর, জেলা, পণ্য আর স্ট্যাটাস। কাস্টমারের নাম, ফোন বা ঠিকানা কখনো না।',
    },
    start: {
      q: 'শুরু করতে কি টাকা লাগে?',
      a: 'না। ফ্রি প্ল্যানে শুরু করুন। ফি লাগে শুধু ডেলিভারি হওয়া অর্ডারের কমিশনে আর ক্রিয়েটর হায়ারে।',
    },
    plan: {
      q: 'শুরু করতে কি প্ল্যান কিনতে হবে?',
      a: 'না, ফ্রি প্ল্যানে শুরু করা যায়। বেশি অর্ডার, বেশি কুরিয়ার অ্যাকাউন্ট আর কম ফি চাইলে প্ল্যান নিন; bKash বা Nagad-এ পেমেন্ট করা যায়।',
    },
    join: {
      q: 'ক্রিয়েটর হিসেবে কীভাবে যোগ দেব?',
      a: 'যে কেউ যোগ দিতে পারেন: সাইন আপ করে “ক্রিয়েটর” বেছে নিন, চ্যানেল যোগ করুন আর ভেরিফিকেশনের জন্য জমা দিন। ভেরিফাই হলেই ডিল নিতে পারবেন।',
    },
  },
  home2: {
    roleLabel: 'আপনি কী করেন?',
    roleSeller: 'আমি পণ্য বিক্রি করি',
    roleCreator: 'আমি কনটেন্ট বানাই',
    seller: {
      h1: 'ক্রিয়েটর আপনার পণ্য বিক্রি করবে। টাকা দেবেন শুধু ডেলিভারি হলে।',
      sub: '২ মিনিটে পণ্য পোস্ট করুন। যাচাই করা ফেসবুক, টিকটক আর ইউটিউব ক্রিয়েটর নিজের কোডে শেয়ার করবে। কমিশন হয় শুধু ডেলিভারি হওয়া ক্যাশ অন ডেলিভারি অর্ডারে।',
      cta2: 'ক্রিয়েটর দেখুন',
      trust: ['শুরু ফ্রি', 'কার্ড লাগে না', 'আপনার কুরিয়ারেই চলে'],
    },
    creator: {
      h1: 'পছন্দের পণ্য শেয়ার করুন। প্রতিটা ডেলিভারি হওয়া অর্ডারে আয় করুন।',
      sub: 'একটা ডিল বেছে নিজের লিংক আর কোডে ফেসবুক, টিকটক বা ইউটিউবে শেয়ার করুন, আর প্রতি সপ্তাহে bKash বা Nagad-এ টাকা পান।',
      cta2: 'চালু ডিল দেখুন',
      trust: ['সবসময় ফ্রি', 'নিজের লিংক আর কোড', 'সাপ্তাহিক পেমেন্ট'],
    },
    live: {
      label: 'এখন চালু',
      deals: '{n}টি ডিল খোলা',
      creators: '{n} জন যাচাই করা ক্রিয়েটর',
      couriers: 'কুরিয়ার:',
    },
    stepsEyebrow: 'কীভাবে কাজ করে',
    stepsTitle: 'একটা অর্ডার যেভাবে চলে',
    stepsLead: 'তিনটা ধাপ। টাকা নড়ে শুধু পার্সেল ডেলিভারি হলে।',
    sellerSteps: [
      { title: 'পণ্য পোস্ট করুন', body: 'পণ্য যোগ করে প্রতি ডেলিভারির কমিশন ঠিক করুন। ওয়ার্কস্টেশন লাগবে না।' },
      { title: 'ক্রিয়েটর শেয়ার করে', body: 'মিলে যাওয়া ক্রিয়েটর আপনার ডিল নিয়ে নিজের কোডে শেয়ার করে। প্রতিটা ক্লিক আপনি দেখেন।' },
      { title: 'ডেলিভারিতে পেমেন্ট', body: 'কমিশন গোনা হয় শুধু পার্সেল ডেলিভারি হলে। স্টেটমেন্ট সাপ্তাহিক, সব হিসাব রেকর্ডে।' },
    ],
    creatorSteps: [
      { title: 'ডিল বেছে নিন', body: 'আপনার দর্শকের সাথে মেলে এমন ডিল দেখুন। প্রতি ডেলিভারিতে ঠিক কত পাবেন, আগেই দেখা যায়।' },
      { title: 'লিংক শেয়ার করুন', body: 'নিজের লিংক আর কোড দিয়ে ফেসবুক, টিকটক বা ইউটিউবে পোস্ট করুন। ক্রেতা ছাড় পান।' },
      { title: 'সাপ্তাহিক টাকা', body: 'কুরিয়ার ডেলিভারি দিলে কমিশন গোনা হয়। শপ প্রতি সপ্তাহে আপনাকে টাকা দেয়।' },
    ],
    returnRule: 'রিটার্ন হওয়া পার্সেলে সেলারের কোনো কমিশন লাগে না। শেয়ার করার আগেই ক্রিয়েটর এই নিয়ম দেখেন।',
    railSeller: { eyebrow: 'যাচাই করা ক্রিয়েটর', title: 'আপনার পণ্য বিক্রিতে তৈরি', all: 'সব ক্রিয়েটর' },
    railCreator: { eyebrow: 'চালু ডিল', title: 'এখনই খোলা', all: 'সব ডিল' },
    railNote: 'নেটওয়ার্কের আসল ডিল আর ক্রিয়েটর। যথেষ্ট চালু না হওয়া পর্যন্ত এখানে ফাউন্ডিং প্রোগ্রাম দেখায়।',
    founding: {
      eyebrow: 'ফাউন্ডিং প্রোগ্রাম',
      sellerTitle: 'প্রথম দিকের শপ হোন',
      sellerBody: 'আজই একটা ডিল পোস্ট করুন। ক্রিয়েটর যোগ দিয়ে যাচাই হলেই আপনার ডিল দেখবেন।',
      creatorTitle: 'ফাউন্ডিং ক্রিয়েটর হোন',
      creatorBody: 'ফ্রি-তে যোগ দিয়ে যাচাই করিয়ে নিন। শপ নতুন ডিল দিলেই এখানে আসবে।',
    },
    calc: {
      eyebrow: 'হিসাব করে দেখুন',
      sellerTitle: 'আপনার খরচ কত?',
      sellerSub: 'কমিশন আপনি ঠিক করেন। দেবেন শুধু কুরিয়ার ডেলিভারি দেওয়া পার্সেলের জন্য, তাই রিটার্নে খরচ নেই।',
      creatorTitle: 'মাসে কত আয় করতে পারেন?',
      creatorSub: 'সংখ্যা বদলে দেখুন। কমিশন হয় ক্রেতার ছাড়ের পরের দামে, আর শুধু ডেলিভারি হওয়া অর্ডারে।',
      price: 'পণ্যের দাম',
      rate: 'কমিশন',
      perWeek: 'সপ্তাহে ডেলিভারি হওয়া অর্ডার',
      less: 'কমান',
      more: 'বাড়ান',
      sellerResult: 'মাসে ক্রিয়েটরদের মাধ্যমে বিক্রি (আনুমানিক)',
      sellerNote: 'এর জন্য কমিশন দেবেন আনুমানিক {amount}, শুধু ডেলিভারি হওয়া অর্ডারে।',
      creatorResult: 'মাসে আপনার আয় (আনুমানিক)',
      creatorNote: 'উপরের সংখ্যা থেকে একটা অনুমান, প্রতিশ্রুতি নয়।',
      discount: 'ক্রেতা ১০% ছাড় পান ধরে হিসাব।',
    },
    trustEyebrow: 'কেন নিরাপদ',
    trustTitle: 'ক্যাশ অন ডেলিভারি, কুরিয়ার আর ফেসবুক বিক্রির জন্য বানানো।',
    trust: [
      { title: 'শুধু ডেলিভারি হওয়া অর্ডার', body: 'কুরিয়ার ডেলিভারড দেখালে তবেই কমিশন। রিটার্ন আর বাতিলে কোনো খরচ নেই।' },
      { title: 'কাস্টমার আপনারই থাকে', body: 'ক্রিয়েটর কখনো ক্রেতার নাম, ফোন নম্বর বা ঠিকানা দেখেন না।' },
      { title: 'প্রতিটা ক্রিয়েটর যাচাই করা', body: 'ডিল নেওয়ার আগে আমাদের টিম প্রতিটা অ্যাকাউন্ট আর তার আসল ফলোয়ার হাতে দেখে।' },
      { title: 'প্রতিটা টাকা রেকর্ডে', body: 'দুই পক্ষের জন্য সাপ্তাহিক স্টেটমেন্ট, তাই কে কী বিক্রি করল তা নিয়ে তর্ক নেই।' },
    ],
    ws: {
      eyebrow: 'এটাও ফ্রি · ওয়ার্কস্টেশন',
      title: 'পুরো শপ এক জায়গা থেকে চালান।',
      body: 'ফেসবুক আর মেসেঞ্জারের অর্ডার, {couriers}-এ কুরিয়ার বুকিং, ক্যাশ অন ডেলিভারির টাকা পেআউটের সাথে মেলানো, আর আসল লাভ। ক্রিয়েটরের অর্ডার নিজে থেকেই এখানে আসে।',
      cta: 'ওয়ার্কস্টেশন ফ্রি-তে খুলুন',
    },
    comingEyebrow: 'সামনে আসছে',
    comingTitle: 'ধাপে ধাপে খুলছে',
    coming: {
      campaign: 'পেইড ক্যাম্পেইন আর বিড',
      direct: 'রেট কার্ড দেখে সরাসরি হায়ার',
      swarm: 'সোয়ার্ম লঞ্চ',
      cpm: 'যাচাই করা ভিউ অনুযায়ী পেমেন্ট',
    },
    comingAsk: 'খুললে আমাকে জানান',
    faqWorkstation: {
      q: 'ওয়ার্কস্টেশন কি লাগবেই?',
      a: 'না। ওয়ার্কস্টেশন ছাড়াই পণ্য পোস্ট করে ক্রিয়েটরের সাথে কাজ করা যায়। অর্ডার আর কুরিয়ার এক জায়গায় চালাতে চাইলে ওয়ার্কস্টেশন আছে, ফ্রি।',
    },
  },
  feesPage: {
    meta: {
      title: 'ফি ও প্ল্যান — ecomsbd',
      description: 'কমিশন ডিল, ক্রিয়েটর হায়ার আর প্ল্যানের ফি: কে দেন, কখন দেন, কত। ফ্রি প্ল্যানে শুরু।',
    },
    eyebrow: 'ফি ও প্ল্যান',
    title: 'কে কত দেন, কখন দেন',
    lead: 'ফ্রি প্ল্যানে শুরু করুন। ফি লাগে শুধু কাজ হলে: ডেলিভারড অর্ডারের কমিশনে, বা ক্রিয়েটর হায়ারের অঙ্কে।',
    modelsEyebrow: 'প্রতিটি মডেলে',
    modelsTitle: 'ফি কীভাবে গোনা হয়',
    whoLabel: 'কে দেন',
    exampleLabel: 'উদাহরণ',
    models: {
      commission: {
        name: 'কমিশন ডিল',
        who: 'সেলার। ক্রিয়েটরের কোনো ফি নেই।',
        body: 'ক্রিয়েটরের কমিশনের উপর প্ল্যাটফর্ম ফি, আপনার প্ল্যান অনুযায়ী। অর্ডার রিটার্ন বা বাতিল হলে কমিশন নেই, ফিও নেই।',
        example: '{commission} কমিশনের একটা ডেলিভারড অর্ডারে {plan} প্ল্যানে ফি {fee}।',
      },
      hire: {
        name: 'ক্রিয়েটর হায়ার',
        who: 'সেলার আর ক্রিয়েটর, দুজনেই।',
        body: 'ক্যাম্পেইন, সরাসরি হায়ার বা সোয়ার্ম: হায়ারের অঙ্কের উপর সেলারের ফি (প্ল্যান অনুযায়ী), আর ক্রিয়েটরের পেআউট থেকে ক্রিয়েটরের ফি।',
        example: '{price}-এর একটা ভিডিও সেগমেন্টে {plan} প্ল্যানে সেলারের ফি {sellerFee}; ক্রিয়েটর পান {creatorGets}।',
      },
      plans: {
        name: 'প্ল্যান',
        who: 'সেলার, মাসে একবার।',
        body: 'Free-তে মাসিক খরচ নেই। প্ল্যান নিলে মাসে বেশি অর্ডার, বেশি কুরিয়ার অ্যাকাউন্ট আর SMS, আর কমিশন ডিল ও হায়ারে কম ফি।',
      },
      billing: {
        name: 'ফি কখন দেবেন',
        who: 'সেলার।',
        direct: 'কমিশন আপনি ক্রিয়েটরকে সরাসরি পাঠান (bKash, Nagad বা ব্যাংক) সাপ্তাহিক স্টেটমেন্ট ধরে; প্ল্যাটফর্ম ফি মাসে একবার বিল হয়।',
        escrow: 'আপনি ওয়ালেটে টাকা রাখেন; ডেলিভারি বা কাজ যাচাইয়ের পর ফি কেটে টাকা ক্রিয়েটরের কাছে যায়।',
      },
    },
    faqEyebrow: 'প্রশ্নোত্তর',
    faqTitle: 'ফি নিয়ে যা জানতে চান',
    faq: {
      start: {
        q: 'শুরু করতে কি টাকা লাগে?',
        a: 'না। Free প্ল্যানে মাসিক খরচ নেই; ফি লাগে শুধু ডেলিভারড অর্ডারের কমিশনে বা হায়ারে।',
      },
      creators: {
        q: 'ক্রিয়েটরদের কি ফি দিতে হয়?',
        a: 'কমিশন ডিলে না। হায়ারে ক্রিয়েটরের পেআউট থেকে {fee} ফি কাটা হয়।',
      },
      returns: {
        q: 'অর্ডার রিটার্ন হলে ফির কী হয়?',
        a: 'পেমেন্টের আগে রিটার্ন বা বাতিল হলে কমিশন বাতিল, তাই ফিও নেই। পেমেন্টের পরে হলে পরের হিসাবে সমন্বয় হয়।',
      },
      plan: {
        q: 'প্ল্যান কীভাবে নেব?',
        a: 'অ্যাপ বা ওয়েবের Plans পাতা থেকে; bKash বা Nagad-এ পেমেন্ট করা যায়। প্ল্যান ছাড়াও সব মূল কাজ Free-তে চলে।',
      },
      courier: {
        q: 'কুরিয়ারের চার্জ কি ecomsbd নেয়?',
        a: 'না। কুরিয়ারের ডেলিভারি চার্জ আপনার আর কুরিয়ারের মধ্যে, যেমন এখন আছে।',
      },
    },
  },
  sellPage: {
    meta: {
      title: 'সেলারদের জন্য — ecomsbd',
      description:
        'ক্রিয়েটরদের দিয়ে পণ্য বিক্রি করান: কমিশন দিন শুধু ডেলিভারড অর্ডারে, অথবা নির্দিষ্ট দামে ভিডিও সেগমেন্ট, ওভারলে, রিল বা লাইভ। অর্ডার আর কুরিয়ার একই অ্যাপে।',
    },
    eyebrow: 'সেলারদের জন্য',
    title: 'ক্রিয়েটররা বিক্রি করবেন আপনার হয়ে',
    lead: 'কমিশন ডিল দিন, টাকা দেবেন শুধু ডেলিভারড অর্ডারে। অথবা নির্দিষ্ট দামে ক্রিয়েটর হায়ার করুন: ভিডিও সেগমেন্ট, ওভারলে, রিল বা লাইভ। অর্ডার আর কুরিয়ার বুকিং একই অ্যাপে।',
    feesLink: 'ফি দেখুন',
    faqTitle: 'সেলাররা যা জানতে চান',
  },
  earnPage: {
    meta: {
      title: 'ক্রিয়েটরদের জন্য — ecomsbd-এ আয় করুন',
      description:
        'আপনার লিংক বা কোড থেকে আসা প্রতিটি ডেলিভারড অর্ডারে কমিশন, কমিশন ডিলে ক্রিয়েটরদের কোনো ফি নেই। অথবা ভিডিও সেগমেন্ট, ওভারলে, রিল বা লাইভের জন্য নির্দিষ্ট দাম।',
    },
    eyebrow: 'ক্রিয়েটরদের জন্য',
    title: 'যে পণ্যের কথা বলেন, তা থেকেই আয় করুন',
    lead: 'কমিশন ডিল নিন, আপনার লিংক বা কোড থেকে আসা প্রতিটি ডেলিভারড অর্ডারে আয়। অথবা ভিডিও সেগমেন্ট, ওভারলে, রিল বা লাইভের জন্য নির্দিষ্ট দাম নিন।',
    dealsLink: 'চলতি ডিল দেখুন',
    faqTitle: 'ক্রিয়েটররা যা জানতে চান',
    faq: {
      fee: {
        q: 'ক্রিয়েটরদের কি কোনো খরচ আছে?',
        a: 'কমিশন ডিলে কোনো ফি নেই। পেইড কাজে ক্রিয়েটর ফি হায়ারের অঙ্কের {fee}।',
      },
      paid: {
        q: 'টাকা কখন পাব?',
        direct:
          'ডেলিভারড অর্ডারের কমিশন রিটার্নের সময় পার হলে পেমেন্টযোগ্য হয়। সেলার সাপ্তাহিক স্টেটমেন্ট ধরে bKash, Nagad বা ব্যাংকে পাঠান।',
        escrow: 'ডেলিভারড অর্ডারের কমিশন রিটার্নের সময় পার হলে পেমেন্টযোগ্য হয়, আর আসে আমাদের পেমেন্ট পার্টনারের মাধ্যমে।',
      },
      returns: {
        q: 'কাস্টমার অর্ডার ফেরত দিলে?',
        a: 'পেমেন্টের আগে রিটার্ন বা বাতিল হলে সেই অর্ডারের কমিশন বাতিল হয়।',
      },
      customers: {
        q: 'কাস্টমারের তথ্য কি আমি দেখব?',
        a: 'না। আপনি দেখবেন অর্ডারের নম্বর, জেলা আর স্ট্যাটাস। কাস্টমারের নাম, ফোন আর ঠিকানা থাকে সেলারের কাছেই।',
      },
    },
  },
  howPage: {
    meta: {
      title: 'ecomsbd কীভাবে কাজ করে — সেলার আর ক্রিয়েটর',
      description:
        'ডিল থেকে কমিশন পেমেন্ট, আর ব্রিফ থেকে যাচাই করা পোস্ট পর্যন্ত: সেলার আর ক্রিয়েটরের জন্য প্রতিটি ধাপে কী হয়।',
    },
    eyebrow: 'কীভাবে কাজ করে',
    title: 'ডিল থেকে কমিশন পর্যন্ত',
    lead: 'প্রতিটি ধাপে কী হয়, সেলার আর ক্রিয়েটর দুই দিক থেকেই।',
    dealEyebrow: 'কমিশন ডিল',
    dealTitle: 'একটা অর্ডার, শুরু থেকে শেষ',
    deal: [
      { title: 'সেলার ডিল দেন', body: 'পণ্য, দাম আর প্রতিটি ডেলিভারড অর্ডারে কত কমিশন।' },
      {
        title: 'ক্রিয়েটর শেয়ার করেন',
        body: 'ক্রিয়েটর ডিলটা নেন, নিজের লিংক বা কোড দেন পোস্টে, ভিডিওতে বা লাইভে।',
      },
      {
        title: 'কাস্টমার অর্ডার করেন',
        body: 'অর্ডার সেলারের কাছে আসে ক্রিয়েটরের কোডসহ। ক্রিয়েটর দেখেন শুধু অর্ডারের নম্বর, জেলা আর স্ট্যাটাস।',
      },
      {
        title: 'কুরিয়ার ডেলিভারি দেয়',
        body: 'সেলার কুরিয়ারে বুকিং দেন। পার্সেল ডেলিভারড হলেই কেবল কমিশন গোনা হয়।',
      },
    ],
    dealPaid: {
      title: 'কমিশন পেমেন্ট',
      direct: 'রিটার্নের সময় পার হলে কমিশন সাপ্তাহিক স্টেটমেন্টে ওঠে; সেলার bKash, Nagad বা ব্যাংকে ক্রিয়েটরকে পাঠান।',
      escrow: 'রিটার্নের সময় পার হলে কমিশন আমাদের পেমেন্ট পার্টনারের মাধ্যমে ক্রিয়েটরের কাছে যায়।',
    },
  },
  explorePage: {
    meta: {
      title: 'ক্রিয়েটর খুঁজুন — ecomsbd',
      description:
        'ecomsbd-এর ক্রিয়েটর: নিশ, লেভেল আর চ্যানেলের সংখ্যা, প্রতিটির উৎসসহ। যাচাই করা সংখ্যা সরাসরি প্ল্যাটফর্মের API থেকে।',
    },
    eyebrow: 'ক্রিয়েটর খুঁজুন',
    title: 'ecomsbd-এর ক্রিয়েটর',
    lead: 'প্রকাশিত ক্রিয়েটর প্রোফাইল। “যাচাই করা” লেখা সংখ্যা প্ল্যাটফর্মের API থেকে পড়া; বাকিগুলো ক্রিয়েটরের নিজের দেওয়া।',
    filters: 'ফিল্টার',
    sort: 'সাজান',
    sorts: { level: 'সবচেয়ে উঁচু লেভেল', rising: 'নতুন' },
    niche: 'নিশ',
    anyNiche: 'সব নিশ',
    platform: 'প্ল্যাটফর্ম',
    anyPlatform: 'সব প্ল্যাটফর্ম',
    apply: 'দেখান',
    more: 'আরও ক্রিয়েটর',
    empty: 'এই ফিল্টারে এখনো কোনো ক্রিয়েটর নেই।',
    closedTitle: 'ক্রিয়েটর তালিকা ধাপে ধাপে খুলছে',
    closedBody: 'পাবলিক নেটওয়ার্কের সাথে এটা খুলবে। সেলাররা এখনই সাইন আপ করে শপ সাজাতে পারেন; ক্রিয়েটররাও এখনই যোগ দিয়ে ভেরিফাই হয়ে নিতে পারেন।',
  },
  footer: {
    product: 'প্রোডাক্ট',
    help: 'সহায়তা',
    legal: 'আইনি',
    support: 'সাপোর্ট',
    android: 'Android অ্যাপ',
    terms: 'শর্তাবলি',
    privacy: 'প্রাইভেসি পলিসি',
    deletion: 'অ্যাকাউন্ট মুছে ফেলা',
    madeIn: 'বাংলাদেশে তৈরি',
  },
};

export type SiteCopy = typeof bn;

const en: SiteCopy = {
  meta: {
    title: 'ecomsbd — the network for Facebook sellers and creators',
    description:
      'Get creators to sell your products and pay commission only on delivered orders. Orders, courier and COD in one place.',
    ogAlt: 'ecomsbd — the network for sellers and creators',
  },
  common: {
    preview: 'Preview · sample data',
    previewShop: 'Preview · sample shop',
    live: 'Live',
    early: 'Early access',
    requestAccess: 'Request access',
    soon: 'Coming soon',
    sample: 'Sample',
    skip: 'Skip to content',
  },
  nav: {
    label: 'Main',
    sellers: 'For sellers',
    creators: 'For creators',
    deals: 'Deals',
    explore: 'Explore',
    fees: 'Fees',
    howItWorks: 'How it works',
    login: 'Log in',
    getStarted: 'Get started',
    close: 'Close',
    menu: 'Menu',
    imSeller: "I'm a seller",
    imSellerHint: 'I run a shop and want creators to sell for me',
    imCreator: "I'm a creator",
    imCreatorHint: 'I make content and want to earn from deals',
    switchTo: 'বাংলা',
    yourCourier: 'your courier',
    switchToLabel: 'এই পাতা বাংলায় পড়ুন',
  },
  hero: {
    eyebrow: "Bangladesh's network for Facebook sellers and creators",
    title: 'Sellers bring products. Creators bring buyers.',
    sub: 'ecomsbd connects them, tracks every order to delivery and keeps the money accounts straight.',
    jumpLabel: 'Who are you?',
    seller: {
      title: 'For sellers',
      line1: 'Creators sell your products on Facebook, YouTube and TikTok.',
      line2: 'Pay only for delivered orders, or a fixed price for a video.',
      cta: 'Start free as a seller',
      jump: "I'm a seller",
    },
    creator: {
      title: 'For creators',
      line1: 'Pick products you like and share your own link.',
      line2: 'Earn on every delivered order, and get paid for video segments, overlays and Reels.',
      cta: 'Join free as a creator',
      jump: "I'm a creator",
    },
    object: {
      shop: 'Your shop',
      handle: '@creator',
      code: 'CREATOR10',
      newOrder: 'New order',
      codeLabel: 'Code',
      confirmed: 'Confirmed',
      delivered: 'Delivered',
      commission: 'commission',
      product: 'Cotton three-piece',
    },
    stack: {
      seller: {
        title: 'Matched for your Eid kurti',
        badge: 'For you',
        invite: 'Invite',
        creators: [
          ['W', "Women's wear creator", 'Facebook 48K · 91% delivered'],
          ['S', 'Saree creator', 'TikTok 73K · 88% delivered'],
          ['F', 'Fashion diary', 'Facebook 92K · 94% delivered'],
        ],
        order: 'Order #1052 · code MIM12',
        delivered: 'Delivered',
        pay: 'You pay the creator',
        returned: 'Returned parcels: no commission.',
      },
      creator: {
        tag: 'Eid kurti · 3 colours',
        shop: 'Verified shop',
        verified: '✓ Verified',
        earn: 'you earn per delivered order',
        chips: ['Buyers get 10% off', 'Free sample'],
        take: 'Take this deal',
        link: 'Your link · code MIM12',
        url: 'ecomsbd.com/go/MIM12',
        week: 'Delivered this week',
        weekCount: '9',
        bkash: 'On the way to bKash',
      },
    },
  },
  flow: {
    eyebrow: 'How it works',
    title: 'One order, start to finish',
    steps: ['Deal', 'Share', 'Order', 'Delivered', 'Commission'],
    product: 'Cotton three-piece',
    shop: 'Your shop',
    handle: '@creator',
    code: 'CREATOR10',
    perDelivered: 'per delivered order',
    shared: 'shared the link',
    order: 'New order',
    district: 'Mirpur, Dhaka',
    codeLabel: 'Code',
    courier: 'Courier',
    delivered: 'Delivered',
    commission: 'Commission',
    payable: 'payable once the return window passes',
    more: 'See the details',
  },
  split: {
    title: 'What you get',
    label: 'Show what you get as a',
    seller: {
      tab: 'Seller',
      items: ['Creators found and compared in minutes', 'Orders and courier in one place', 'Commission counted from real deliveries'],
    },
    creator: {
      tab: 'Creator',
      items: ['Deals matched to your audience', 'Your own link, code and earnings timeline', 'Verified views for paid video work'],
    },
  },
  modes: {
    eyebrow: 'Ways to work together',
    title: 'Four ways to work together',
    lead: 'Pay on sales, or pay for a piece of work — whichever suits the product.',
    dealNote: 'Commission on delivery only',
    payLabel: 'Payment',
    items: {
      commission: {
        name: 'Commission deal',
        body: 'A fixed amount or a percentage on each delivered order. Any number of creators can take the deal.',
        pay: 'After delivery, per order',
      },
      campaign: {
        name: 'Campaign & bids',
        body: 'Post a brief and a budget. Creators send sealed bids; you shortlist and hire.',
        pay: 'The price you hire at',
      },
      direct: {
        name: 'Direct hire',
        body: "Choose a package from a creator's rate card and hire in one step.",
        pay: "The package's price",
      },
      swarm: {
        name: 'Swarm',
        body: 'One fixed price, many smaller creators at once — built for launches.',
        pay: 'One price per slot',
      },
    },
    bids: {
      creator: 'Creator',
      platform: 'Platform',
      views: 'Median views',
      bid: 'Bid',
      sealed: 'Other creators never see these',
    },
    hire: ['Hired', 'Script approved', 'Published', 'Post checked', 'Settled'],
    swarm: { filled: '{m} of {n} slots filled', perSlot: 'per slot' },
  },
  placements: {
    eyebrow: 'Sponsored content',
    title: 'Exactly where your brand sits in the video',
    lead: 'Agree the placement, timing and pricing before you hire. The post is checked against what the agreement says.',
    tabsLabel: 'Placements',
    items: {
      midroll: { name: 'Mid-roll segment', body: 'A dedicated segment about your product inside the video.' },
      lowerThird: { name: 'Lower-third', body: 'A strip across the bottom with your name, offer and code.' },
      corner: { name: 'Corner badge', body: 'A small logo and QR in the corner — for the whole video or a set time.' },
      topBanner: { name: 'Top banner', body: 'A slim offer line across the top.' },
      endCard: { name: 'End card', body: 'Your product, price and order link at the end.' },
      short: { name: 'Short / Reel', body: 'A vertical short video, with the code and link in the caption.' },
    },
    frame: {
      title: 'Five Eid looks on one budget',
      channel: '@creator',
      code: 'CREATOR10',
      sponsored: 'Sponsored',
      offer: '10% off · code CREATOR10',
      segment: 'Sponsored segment',
      order: 'Order now',
      caption: 'Where to get the three-piece? Code CREATOR10 — link below',
    },
    pricingTitle: 'Pricing models',
    pricing: {
      flat: { name: 'Flat fee', body: 'One price for the piece of work.' },
      cpm: { name: 'Per 1,000 verified views', body: "Views read from the platform's API, with a cap." },
      cpc: { name: 'Per click', body: 'Real clicks on the ecomsbd link, bots excluded.' },
      delivered: { name: 'On delivered orders', body: 'Commission on delivered orders from the code or link.' },
    },
  },
  live: {
    dealsTitle: 'Live deals right now',
    dealsAll: 'All deals',
    creatorsTitle: 'Rising creators',
    creatorsAll: 'Explore creators',
    perDelivered: 'per delivered order',
    by: '{seller}',
    from: 'from {amount}',
    level: 'Level {n}',
    views: 'Median views',
    verified: 'Verified',
  },
  business: {
    eyebrow: 'For sellers',
    title: 'Your creators and your whole business, in one place',
    body: 'Start with the Network. Turn on the full business dashboard any time — free, and you can switch it off.',
    dashboard: {
      title: 'Business dashboard',
      items: [
        'Profit on every order',
        'COD reconciliation',
        'Inventory and purchasing',
        'Automation',
        'SMS campaigns',
        'Orders from inbox messages',
      ],
    },
    switcher: { network: 'Network', business: 'Business' },
    screen: {
      today: "Today's orders",
      toShip: 'To ship',
      codDue: 'COD with couriers',
      profit: 'Profit this month',
      orders: 'Orders',
      order: 'Order',
      amount: 'COD',
      courier: 'Courier',
      status: 'Status',
      statuses: ['Confirmed', 'In transit', 'Delivered', 'Delivered'],
      reconcile: 'Reconciliation',
      matched: 'Steadfast payout matched',
      mismatch: '2 parcels with a different amount',
    },
  },
  fees: {
    eyebrow: 'Fees',
    title: 'Know what you pay, up front',
    lead: 'Start free. A plan lowers your fees and raises your limits.',
    plan: 'Plan',
    monthly: 'Monthly',
    perMonth: '/month',
    free: 'Free',
    dealFee: 'Platform fee on commission deals',
    dealFeeNote: 'of the commission, paid by the seller',
    hireFee: 'Seller fee on hires',
    hireFeeNote: 'of the hire amount',
    orders: 'Orders a month',
    couriers: 'Courier accounts',
    sms: 'SMS a month',
    team: 'Team members',
    unlimited: 'Unlimited',
    creators: 'For creators: no fee on commission deals.',
    creatorsHire: 'Creator fee on hires: {fee}.',
    save: 'Save on fees with a plan: on Starter the deal fee drops from {from} to {to}.',
    promo: 'Launch offer: {fee} deal fee until {until}.',
    freeLaunch: 'Free launch: every shop has full access today at no cost. The monthly prices below apply once paid plans open.',
    earlyBoth: 'Commission deals and creator hires are opening in stages. Their fees apply once they are open for your shop.',
    earlyDeals: 'Commission deals are opening in stages. Their fee applies once they are open for your shop.',
    earlyHires: 'Creator hires are opening in stages. Their fee applies once they are open for your shop.',
    all: 'See all fees',
    oneLine: 'Free to start · {from} → {to} of the commission, by plan',
  },
  faq: {
    eyebrow: 'Questions',
    stillQuestion: 'Still have a question?',
    talkToSupport: 'Talk to support',
    title: 'What people ask first',
    what: {
      q: 'What is ecomsbd, exactly?',
      a: 'A place where people who sell on Facebook and people who make content work together. Sellers bring the products, creators sell them; every order is tracked to delivery and the commission is counted for you.',
    },
    pay: {
      q: 'When and how do I pay commission?',
      direct:
        'Only for delivered orders. Once the return window passes, the commission goes on a weekly statement; you pay the creator by bKash, Nagad or bank and mark it paid. The platform fee is billed once a month.',
      escrow:
        'Only for delivered orders. You keep a balance in your wallet; once the return window passes, the commission goes to the creator, less the fee.',
    },
    returns: {
      q: 'What if an order is returned?',
      a: "If it's returned or cancelled before payout, that order's commission is void. If it happens after, it's adjusted on the next statement.",
    },
    couriers: {
      q: 'Which couriers work?',
      a: '{couriers} — book and track from the app.',
    },
    customers: {
      q: 'Can creators see my customers?',
      a: "No. Creators see the order number, district, items and status — never the customer's name, phone or address.",
    },
    start: {
      q: 'Does it cost anything to start?',
      a: 'No. Start on the Free plan. Fees apply only to the commission on delivered orders and to creator hires.',
    },
    plan: {
      q: 'Do I need a paid plan to start?',
      a: 'No, you can start on Free. Take a plan for more orders, more courier accounts and lower fees; you can pay by bKash or Nagad.',
    },
    join: {
      q: 'How do I join as a creator?',
      a: 'Anyone can join: sign up, choose "Creator", add your channels and submit for verification. Once you are verified, take deals.',
    },
  },
  home2: {
    roleLabel: 'What do you do?',
    roleSeller: 'I sell products',
    roleCreator: 'I create content',
    seller: {
      h1: 'Creators sell your products. You pay only when it is delivered.',
      sub: 'Post a product in 2 minutes. Verified Facebook, TikTok and YouTube creators share it with their own code. Commission counts only from delivered cash-on-delivery orders.',
      cta2: 'See creators',
      trust: ['Free to start', 'No card needed', 'Works with your courier'],
    },
    creator: {
      h1: 'Share products you like. Earn on every delivered order.',
      sub: 'Pick a deal, share it with your own link and code on Facebook, TikTok or YouTube, and get paid every week to bKash or Nagad.',
      cta2: 'See live deals',
      trust: ['Free, always', 'Your own link and code', 'Paid weekly'],
    },
    live: {
      label: 'Live now',
      deals: '{n} deals open',
      creators: '{n} verified creators',
      couriers: 'Couriers:',
    },
    stepsEyebrow: 'How it works',
    stepsTitle: 'How one order works',
    stepsLead: 'Three steps. Money moves only when the parcel is delivered.',
    sellerSteps: [
      { title: 'Post a product', body: 'Add a product and set the commission per delivered order. No Workstation needed.' },
      { title: 'Creators share it', body: 'Matched creators take your deal and share it with their own code. You see every click.' },
      { title: 'Pay on delivery', body: 'Commission counts only when the parcel is delivered. Statements are weekly and on record.' },
    ],
    creatorSteps: [
      { title: 'Pick a deal', body: 'Browse deals matched to your viewers. See exactly what you earn per delivered order.' },
      { title: 'Share your link', body: 'Post on Facebook, TikTok or YouTube with your own link and code. Buyers get a discount.' },
      { title: 'Get paid weekly', body: 'When the courier delivers, your commission is counted. The shop pays you every week.' },
    ],
    returnRule: 'A returned parcel never costs the seller a commission. Creators see this rule before they share.',
    railSeller: { eyebrow: 'Verified creators', title: 'Ready to sell for you', all: 'See all creators' },
    railCreator: { eyebrow: 'Live deals', title: 'Open right now', all: 'See all deals' },
    railNote: 'Real deals and creators from the network. Until enough are live, this shows the founding programme instead.',
    founding: {
      eyebrow: 'Founding programme',
      sellerTitle: 'Be one of the first shops',
      sellerBody: 'Post a deal today. Creators see it as soon as they join and are verified.',
      creatorTitle: 'Be a founding creator',
      creatorBody: 'Join free and get verified. New deals show up here as shops post them.',
    },
    calc: {
      eyebrow: 'Do the maths',
      sellerTitle: 'What does it cost you?',
      sellerSub: 'You set the commission. You pay it only for parcels the courier delivers, so returns cost you nothing.',
      creatorTitle: 'What could you earn in a month?',
      creatorSub: "Change the numbers. Commission is paid on the price after the buyer's discount, and only on delivered orders.",
      price: 'Product price',
      rate: 'Commission',
      perWeek: 'Delivered orders a week',
      less: 'Less',
      more: 'More',
      sellerResult: 'Sales from creators a month (about)',
      sellerNote: 'You pay about {amount} in commission for it, only on delivered orders.',
      creatorResult: 'You earn a month (about)',
      creatorNote: 'An estimate from the numbers above, not a promise.',
      discount: 'Counted with a 10% buyer discount.',
    },
    trustEyebrow: 'Why it is safe',
    trustTitle: 'Built for cash on delivery, couriers and Facebook selling.',
    trust: [
      { title: 'Delivered orders only', body: 'Commission counts when the courier marks it delivered. Returns and cancellations cost nothing.' },
      { title: 'Your customers stay yours', body: 'Creators never see buyer names, phone numbers or addresses.' },
      { title: 'Every creator checked', body: 'Our team looks at each account and its real followers by hand before it can take deals.' },
      { title: 'Every taka on record', body: 'Weekly statements for both sides, so nobody argues about who sold what.' },
    ],
    ws: {
      eyebrow: 'Also free · Workstation',
      title: 'Run the whole shop in the same place.',
      body: 'Orders from Facebook and Messenger, courier booking with {couriers}, cash on delivery matched to payouts, and real profit. Creator orders land here by themselves.',
      cta: 'Open Workstation free',
    },
    comingEyebrow: 'Coming next',
    comingTitle: 'Opening in stages',
    coming: {
      campaign: 'Paid campaigns and bids',
      direct: 'Direct hire from rate cards',
      swarm: 'Swarm launches',
      cpm: 'Pay per verified views',
    },
    comingAsk: 'Tell me when they open',
    faqWorkstation: {
      q: 'Do I need the Workstation?',
      a: 'No. You can post products and work with creators without it. The Workstation is there, free, if you want to run orders and couriers in one place.',
    },
  },
  feesPage: {
    meta: {
      title: 'Fees and plans — ecomsbd',
      description: 'Fees on commission deals, creator hires and plans: who pays, when, and how much. Start on the Free plan.',
    },
    eyebrow: 'Fees and plans',
    title: 'Who pays what, and when',
    lead: 'Start on the Free plan. Fees apply only when work happens: on the commission of a delivered order, or on a creator hire.',
    modelsEyebrow: 'For each model',
    modelsTitle: 'How each fee is counted',
    whoLabel: 'Who pays',
    exampleLabel: 'Example',
    models: {
      commission: {
        name: 'Commission deals',
        who: 'The seller. Creators pay nothing.',
        body: "A platform fee on the creator's commission, by your plan. If the order is returned or cancelled there is no commission and no fee.",
        example: 'On a delivered order with {commission} commission, the {plan} plan fee is {fee}.',
      },
      hire: {
        name: 'Creator hires',
        who: 'Both the seller and the creator.',
        body: "Campaigns, direct hires and swarms: a seller fee on the hire amount (by plan), and a creator fee taken from the creator's payout.",
        example: 'On a {price} video segment, the {plan} plan seller fee is {sellerFee}; the creator receives {creatorGets}.',
      },
      plans: {
        name: 'Plans',
        who: 'The seller, once a month.',
        body: 'Free has no monthly cost. A plan gives you more orders, courier accounts and SMS each month, and lower fees on deals and hires.',
      },
      billing: {
        name: 'When fees are paid',
        who: 'The seller.',
        direct: 'You pay creators directly (bKash, Nagad or bank) from a weekly statement; the platform fee is billed once a month.',
        escrow: 'You keep a balance in your wallet; after delivery or the work is checked, the money goes to the creator less the fee.',
      },
    },
    faqEyebrow: 'Questions',
    faqTitle: 'Questions about fees',
    faq: {
      start: {
        q: 'Does it cost anything to start?',
        a: 'No. The Free plan has no monthly cost; fees apply only to commissions on delivered orders and to hires.',
      },
      creators: {
        q: 'Do creators pay a fee?',
        a: "Not on commission deals. On hires, a {fee} fee is taken from the creator's payout.",
      },
      returns: {
        q: 'What happens to the fee if an order is returned?',
        a: "If it's returned or cancelled before payout, the commission is void, so there is no fee. If it happens after, it's adjusted on the next statement.",
      },
      plan: {
        q: 'How do I take a plan?',
        a: 'From the Plans page in the app or on the web; you can pay by bKash or Nagad. Everything essential works on Free too.',
      },
      courier: {
        q: 'Does ecomsbd take the courier charge?',
        a: 'No. The delivery charge stays between you and your courier, as it is today.',
      },
    },
  },
  sellPage: {
    meta: {
      title: 'For sellers — ecomsbd',
      description:
        'Let creators sell your products: pay commission only on delivered orders, or a fixed price for a video segment, an overlay, a Reel or a live. Orders and courier in the same app.',
    },
    eyebrow: 'For sellers',
    title: 'Let creators sell for you',
    lead: 'Post a commission deal and pay only for delivered orders. Or hire a creator at a fixed price for a video segment, an overlay, a Reel or a live. Orders and courier booking work in the same app.',
    feesLink: 'See fees',
    faqTitle: 'Questions sellers ask',
  },
  earnPage: {
    meta: {
      title: 'For creators — earn with ecomsbd',
      description:
        'Earn a commission on every delivered order from your link or code, with no fee for creators on commission deals. Or get a fixed price for a video segment, an overlay, a Reel or a live.',
    },
    eyebrow: 'For creators',
    title: 'Earn from the products you talk about',
    lead: 'Take a commission deal and earn on every delivered order from your link or code. Or get a fixed price for a video segment, an overlay, a Reel or a live.',
    dealsLink: 'See live deals',
    faqTitle: 'Questions creators ask',
    faq: {
      fee: {
        q: 'Do creators pay anything?',
        a: 'No fee on commission deals. On paid work the creator fee is {fee} of the hire amount.',
      },
      paid: {
        q: 'When do I get paid?',
        direct:
          'Commission on a delivered order becomes payable once the return window has passed. The seller pays you on a weekly statement by bKash, Nagad or bank.',
        escrow:
          'Commission on a delivered order becomes payable once the return window has passed, and is paid out through our payment partner.',
      },
      returns: {
        q: 'What if the customer returns the order?',
        a: 'A return or cancellation before payout voids the commission on that order.',
      },
      customers: {
        q: "Will I see the customer's details?",
        a: "No. You see the order number, district and status. The customer's name, phone and address stay with the seller.",
      },
    },
  },
  howPage: {
    meta: {
      title: 'How ecomsbd works — for sellers and creators',
      description:
        'From a deal to a paid commission, and from a brief to a checked post: what happens at each step for sellers and creators.',
    },
    eyebrow: 'How it works',
    title: 'From a deal to a paid commission',
    lead: 'What happens at each step, for the seller and for the creator.',
    dealEyebrow: 'Commission deal',
    dealTitle: 'One order, start to finish',
    deal: [
      { title: 'The seller posts a deal', body: 'A product, its price and the commission on each delivered order.' },
      {
        title: 'A creator shares it',
        body: 'The creator takes the deal and shares a personal link or code in a post, a video or a live.',
      },
      {
        title: 'A customer orders',
        body: "The order reaches the seller with the creator's code. The creator sees only the order number, district and status.",
      },
      {
        title: 'The courier delivers',
        body: 'The seller books the parcel with a courier. Commission counts only once the parcel is marked delivered.',
      },
    ],
    dealPaid: {
      title: 'The commission is paid',
      direct: 'Once the return window passes, the commission goes on the weekly statement and the seller pays the creator by bKash, Nagad or bank.',
      escrow: 'Once the return window passes, the commission is paid to the creator through our payment partner.',
    },
  },
  explorePage: {
    meta: {
      title: 'Explore creators — ecomsbd',
      description:
        "Creators on ecomsbd: niches, levels and channel numbers, each with its source. Verified numbers are read from the platform's API.",
    },
    eyebrow: 'Explore',
    title: 'Creators on ecomsbd',
    lead: "Published creator profiles. A number marked verified is read from the platform's API; the rest are the creator's own.",
    filters: 'Filters',
    sort: 'Sort',
    sorts: { level: 'Highest level', rising: 'Newest' },
    niche: 'Niche',
    anyNiche: 'All niches',
    platform: 'Platform',
    anyPlatform: 'All platforms',
    apply: 'Show',
    more: 'More creators',
    empty: 'No creators match these filters yet.',
    closedTitle: 'The creator directory is opening in stages',
    closedBody: 'It opens with the public network. Sellers can sign up and set up their shop now; creators can join now and get verified.',
  },
  footer: {
    product: 'Product',
    help: 'Help',
    legal: 'Legal',
    support: 'Support',
    android: 'Android app',
    terms: 'Terms',
    privacy: 'Privacy policy',
    deletion: 'Account deletion',
    madeIn: 'Made in Bangladesh',
  },
};

export const siteCopy: Record<SiteLocale, SiteCopy> = { bn, en };

/** Public paths, Bangla under `/bn`. The home is `/` and `/bn`. */
export function sitePath(path: string, locale: SiteLocale): string {
  if (locale === 'en') return path;
  return path === '/' ? '/bn' : `/bn${path}`;
}

export const PLAY_URL = 'https://play.google.com/store/apps/details?id=com.ecomsbd.app';

export const LEGAL = {
  terms: { en: '/terms', bn: '/terms/bn' },
  privacy: { en: '/privacy-policy', bn: '/privacy-policy/bn' },
  deletion: { en: '/account-deletion', bn: '/account-deletion/bn' },
  support: { en: '/ecomsbd-support', bn: '/ecomsbd-support' },
} as const;

export const PLATFORM_NAMES: Record<string, string> = {
  youtube: 'YouTube',
  facebook: 'Facebook',
  instagram: 'Instagram',
  tiktok: 'TikTok',
};

export function fillCopy(template: string, values: Record<string, string>): string {
  return template.replace(/\{(\w+)\}/g, (_m, key: string) => values[key] ?? '');
}

/** "Steadfast, Pathao or RedX" / "Steadfast, Pathao বা RedX". */
export function listOr(words: string[], locale: SiteLocale): string {
  if (words.length <= 1) return words.join('');
  const joiner = locale === 'bn' ? ' বা ' : ' or ';
  return `${words.slice(0, -1).join(', ')}${joiner}${words[words.length - 1]}`;
}

/** "YouTube and Facebook" / "YouTube ও Facebook". */
export function listWords(words: string[], locale: SiteLocale): string {
  if (words.length <= 1) return words.join('');
  const joiner = locale === 'bn' ? ' ও ' : ' and ';
  return `${words.slice(0, -1).join(', ')}${joiner}${words[words.length - 1]}`;
}
