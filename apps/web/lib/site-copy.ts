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
    what: 'ecomsbd — বাংলাদেশের ফেসবুক সেলার আর ক্রিয়েটরদের একসাথে কাজের জায়গা।',
    title: 'ক্রিয়েটরদের দিয়ে বিক্রি করান, নিজের ঠিক করা শর্তে।',
    lead: 'কমিশন দিন শুধু ডেলিভারড অর্ডারে, অথবা নির্দিষ্ট দামে ক্রিয়েটরের কাজ নিন: ভিডিও সেগমেন্ট, ওভারলে, রিল বা লাইভ।',
    seller: {
      cta: 'সেলার হিসেবে শুরু করুন',
      note: 'ফ্রি প্ল্যানে শুরু',
    },
    creator: {
      cta: 'ক্রিয়েটর হিসেবে যোগ দিন',
      ctaEarly: 'আর্লি অ্যাক্সেস চান',
      note: 'কমিশন ডিলে ক্রিয়েটরদের কোনো ফি নেই',
      noteEarly: 'ক্রিয়েটর সাইন-আপ ধাপে ধাপে খুলছে',
    },
    counts: { deals: '{n}টি লাইভ ডিল', creators: '{n} জন ক্রিয়েটর' },
    flow: {
      label: 'একটা অর্ডারের পথ',
      steps: ['ডিল', 'শেয়ার', 'অর্ডার', 'ডেলিভারি', 'কমিশন'],
      product: 'সুতির থ্রি-পিস',
      shop: 'তাঁতঘর',
      perDelivered: 'প্রতি ডেলিভারিতে',
      shared: 'লিংক শেয়ার করেছেন',
      order: 'নতুন অর্ডার',
      district: 'মিরপুর, ঢাকা',
      code: 'কোড',
      delivered: 'ডেলিভারড',
      commission: 'কমিশন',
      payable: 'রিটার্নের সময় পার হলে পেমেন্টযোগ্য',
    },
  },
  how: {
    eyebrow: 'কীভাবে কাজ করে',
    title: 'তিন ধাপে শুরু',
    tabs: { seller: 'সেলার', creator: 'ক্রিয়েটর' },
    seller: [
      {
        title: 'শপ আর কুরিয়ার যুক্ত করুন',
        body: 'পেজের ইনবক্সের মেসেজ থেকে অর্ডার তুলুন, {couriers} দিয়ে বুকিং দিন।',
      },
      {
        title: 'ডিল বা ক্যাম্পেইন দিন',
        body: 'প্রতিটি ডেলিভারড অর্ডারে কত কমিশন, ঠিক করুন। অথবা বাজেটসহ একটা ব্রিফ দিন।',
      },
      {
        title: 'ক্রিয়েটর বিক্রি করবেন, আপনি পাঠাবেন',
        body: 'অর্ডার আসে ক্রিয়েটরের কোডসহ। ডেলিভারি না হলে কমিশন নেই।',
      },
    ],
    creator: [
      {
        title: 'প্রোফাইল আর চ্যানেল যুক্ত করুন',
        body: 'YouTube, Facebook, Instagram বা TikTok চ্যানেল যোগ করুন, নিজের রেট কার্ড বানান।',
      },
      {
        title: 'ডিল নিন বা ক্যাম্পেইনে বিড করুন',
        body: 'কোন পণ্যে কত কমিশন, নেওয়ার আগেই দেখে নিন।',
      },
      {
        title: 'শেয়ার করুন, আয় করুন',
        body: 'আপনার লিংক বা কোড থেকে আসা প্রতিটি ডেলিভারড অর্ডার আপনার আয়ে যোগ হয়।',
      },
    ],
    payDirect: 'সেলার সাপ্তাহিক স্টেটমেন্ট ধরে bKash, Nagad বা ব্যাংকে পেমেন্ট করেন।',
    payEscrow: 'পেমেন্ট আসে আমাদের পেমেন্ট পার্টনারের মাধ্যমে।',
    more: 'বিস্তারিত দেখুন',
  },
  modes: {
    eyebrow: 'একসাথে কাজের ধরন',
    title: 'চারভাবে একসাথে কাজ',
    lead: 'বিক্রির উপর কমিশন, নাকি নির্দিষ্ট কাজের জন্য পেমেন্ট — যেটা আপনার পণ্যের জন্য ঠিক।',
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
      channel: 'মিতু স্টাইলস',
      sponsored: 'স্পনসরড',
      offer: '১০% ছাড় · কোড MITU10',
      segment: 'স্পনসরড অংশ',
      order: 'অর্ডার করুন',
      caption: 'থ্রি-পিসটা কোথায় পাবেন? কোড MITU10 — লিংক নিচে',
    },
    pricingTitle: 'দামের ধরন',
    pricing: {
      flat: { name: 'ফ্ল্যাট ফি', body: 'একটা কাজের জন্য একটা দাম।' },
      cpm: { name: 'প্রতি ১,০০০ যাচাইকৃত ভিউ', body: 'ভিউ পড়া হয় প্ল্যাটফর্মের API থেকে, সর্বোচ্চ সীমাসহ।' },
      cpc: { name: 'প্রতি ক্লিক', body: 'ecomsbd লিংকে আসল ক্লিক, বট বাদ দিয়ে।' },
      delivered: { name: 'ডেলিভারড অর্ডারে', body: 'কোড বা লিংক থেকে আসা ডেলিভারড অর্ডারে কমিশন।' },
    },
  },
  trust: {
    eyebrow: 'দুই পক্ষের সুরক্ষা',
    title: 'যে নিয়মগুলো আজ চালু',
    soonLabel: 'শীঘ্রই আসছে',
    soonEscrow: 'পেমেন্ট সুরক্ষা (পেমেন্ট পার্টনারের কাছে টাকা জমা)',
    soonViews: '{platforms}-এ যাচাইকৃত ভিউ',
    items: {
      delivered: {
        title: 'শুধু ডেলিভারিতে কমিশন',
        body: 'কুরিয়ার ডেলিভারড না দেখালে কমিশন গোনা হয় না। রিটার্ন বা বাতিল হলে কমিশনও বাতিল।',
      },
      customers: {
        title: 'কাস্টমারের তথ্য শুধু আপনার',
        body: 'ক্রিয়েটর দেখেন অর্ডারের নম্বর, জেলা আর স্ট্যাটাস। কাস্টমারের নাম, ফোন বা ঠিকানা কখনো না।',
      },
      verified: {
        title: 'যাচাইকৃত ভিউ: {platforms}',
        body: 'ভিউ নেওয়া হয় প্ল্যাটফর্মের API থেকে, স্ক্রিনশট থেকে নয়।',
      },
      hold: {
        title: 'পেমেন্টের আগে হোল্ড',
        body: 'রিটার্নের সময় পার না হওয়া পর্যন্ত টাকা পেমেন্টযোগ্য হয় না।',
      },
      disputes: {
        title: 'বিরোধ নিষ্পত্তি',
        body: 'যেকোনো পক্ষ বিরোধ খুলতে পারেন; সাপোর্ট দুই পক্ষের প্রমাণ দেখে সিদ্ধান্ত দেয়।',
      },
      masked: {
        title: 'ডিলের আগে নম্বর গোপন',
        body: 'ডিল শুরুর আগে মেসেজে ফোন, bKash/Nagad নম্বর আর লিংক লুকানো থাকে।',
      },
      sealed: {
        title: 'সিল করা বিড',
        body: 'একজন ক্রিয়েটর অন্যদের বিড দেখতে পান না।',
      },
      escrow: {
        title: 'পেমেন্ট সুরক্ষা',
        body: 'কাজ যাচাই না হওয়া পর্যন্ত টাকা আমাদের পেমেন্ট পার্টনারের কাছে থাকে।',
      },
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
    lead: 'শুধু নেটওয়ার্ক দিয়ে শুরু করুন। যখন চান, পুরো বিজনেস ড্যাশবোর্ড চালু করুন — ফ্রি, আর যেকোনো সময় আবার বন্ধ করা যায়।',
    network: {
      title: 'নেটওয়ার্ক',
      items: [
        'ক্রিয়েটর খোঁজা আর তুলনা',
        'কমিশন ডিল আর ক্যাম্পেইন',
        'হায়ার, ডেলিভারেবল আর পেমেন্ট',
        'অর্ডার আর কুরিয়ার — কমিশনের হিসাবের জন্য',
      ],
    },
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
    turnOn: 'চালু করুন',
    turnOnNote: 'ফ্রি · যেকোনো সময় বন্ধ করা যায়',
    cta: 'সেলার হিসেবে শুরু করুন',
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
  },
  faq: {
    eyebrow: 'প্রশ্নোত্তর',
    title: 'যা সবাই জানতে চান',
    what: {
      q: 'ecomsbd কী?',
      a: 'ফেসবুক পেজে যারা বিক্রি করেন তাদের জন্য একটা প্ল্যাটফর্ম: অর্ডার, কুরিয়ার, COD আর লাভের হিসাব এক জায়গায়; সাথে একটা নেটওয়ার্ক, যেখানে ক্রিয়েটররা আপনার পণ্য বিক্রি করেন।',
    },
    pay: {
      q: 'কমিশন কখন, কীভাবে দিতে হয়?',
      direct:
        'শুধু ডেলিভারড অর্ডারের কমিশন। রিটার্নের সময় পার হলে কমিশন সাপ্তাহিক স্টেটমেন্টে ওঠে; আপনি ক্রিয়েটরকে bKash, Nagad বা ব্যাংকে পাঠিয়ে “পেইড” দেন। প্ল্যাটফর্ম ফি মাসে একবার বিল হয়।',
      escrow:
        'শুধু ডেলিভারড অর্ডারের কমিশন। আপনি আগে ওয়ালেটে টাকা রাখেন; রিটার্নের সময় পার হলে কমিশন ক্রিয়েটরের কাছে যায়, ফি কেটে।',
    },
    returns: {
      q: 'অর্ডার রিটার্ন হলে কী হয়?',
      a: 'পেমেন্টের আগে রিটার্ন বা বাতিল হলে কমিশন বাতিল। পেমেন্টের পরে হলে পরের হিসাবে সমন্বয় হয়।',
    },
    couriers: {
      q: 'কোন কোন কুরিয়ার চলে?',
      a: '{couriers} — অ্যাপ থেকেই বুকিং আর ট্র্যাকিং।',
    },
    customers: {
      q: 'ক্রিয়েটর কি আমার কাস্টমারের তথ্য দেখেন?',
      a: 'না। ক্রিয়েটর দেখেন অর্ডারের নম্বর, জেলা, পণ্য আর স্ট্যাটাস। কাস্টমারের নাম, ফোন বা ঠিকানা কখনো না।',
    },
    plan: {
      q: 'শুরু করতে কি প্ল্যান কিনতে হবে?',
      a: 'না, ফ্রি প্ল্যানে শুরু করা যায়। বেশি অর্ডার, বেশি কুরিয়ার অ্যাকাউন্ট আর কম ফি চাইলে প্ল্যান নিন; bKash বা Nagad-এ পেমেন্ট করা যায়।',
    },
    join: {
      q: 'ক্রিয়েটর হিসেবে কীভাবে যোগ দেব?',
      open: 'সাইন আপ করে “ক্রিয়েটর” বেছে নিন, চ্যানেল যোগ করুন, তারপর ডিল নিন।',
      closed: 'ক্রিয়েটর সাইন-আপ এখন ধাপে ধাপে খুলছে। সাইন আপ করে আর্লি অ্যাক্সেস চান; জায়গা খুললে আমরা জানাব।',
    },
    views: {
      q: 'ভিউ কীভাবে যাচাই হয়?',
      a: '{platforms}-এ ভিউ সরাসরি প্ল্যাটফর্মের API থেকে, নির্দিষ্ট দিনে পড়া হয়। স্ক্রিনশট লাগে না।',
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
    stepsEyebrow: 'শুরু করা',
    stepsTitle: 'প্রথম ক্রিয়েটর সেল পর্যন্ত তিন ধাপ',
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
    waysEyebrow: 'আয়ের দুই পথ',
    waysTitle: 'কমিশন, নাকি নির্দিষ্ট দাম',
    ways: {
      commission: {
        name: 'কমিশন ডিল',
        body: 'পণ্য বেছে নিন, নিজের লিংক বা কোড শেয়ার করুন। প্রতিটি ডেলিভারড অর্ডারে ডিলে লেখা কমিশন আপনার।',
        fee: 'ক্রিয়েটরদের কোনো ফি নেই',
      },
      hire: {
        name: 'পেইড কাজ',
        body: 'সেলার আপনাকে হায়ার করেন রেট কার্ড বা ক্যাম্পেইন থেকে: ভিডিও সেগমেন্ট, ওভারলে, রিল, শর্ট বা লাইভ।',
        fee: 'হায়ারে ক্রিয়েটর ফি: {fee}',
      },
    },
    stepsEyebrow: 'শুরু করা',
    stepsTitle: 'প্রথম আয় পর্যন্ত তিন ধাপ',
    paidEyebrow: 'পেমেন্ট',
    paidTitle: 'টাকা কখন আসে',
    paid: {
      hold: 'ডেলিভারড অর্ডারের কমিশন পেমেন্টযোগ্য হয় রিটার্নের সময় পার হলে।',
      direct: 'সেলার সাপ্তাহিক স্টেটমেন্ট ধরে bKash, Nagad বা ব্যাংকে আপনাকে পেমেন্ট করেন।',
      escrow: 'পেমেন্ট আসে আমাদের পেমেন্ট পার্টনারের মাধ্যমে।',
      returns: 'পেমেন্টের আগে রিটার্ন বা বাতিল হলে সেই অর্ডারের কমিশন বাতিল হয়।',
      hire: 'পেইড কাজে হায়ারের দাম আগেই ঠিক হয়। সেলার সর্বোচ্চ অর্ধেক অগ্রিম দিতে পারেন; বাকিটা পোস্ট যাচাইয়ের পর সেটেল হয়।',
    },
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
    hireEyebrow: 'পেইড কাজ',
    hireTitle: 'ব্রিফ থেকে যাচাই করা পোস্ট',
    hire: [
      {
        title: 'হায়ার',
        body: 'ক্যাম্পেইনের সিল করা বিড, ক্রিয়েটরের রেট কার্ড বা সোয়ার্মের স্লট থেকে। প্লেসমেন্ট, সময় আর দাম আগেই ঠিক হয়।',
      },
      { title: 'স্ক্রিপ্ট অনুমোদন', body: 'ক্রিয়েটর স্ক্রিপ্ট বা আউটলাইন পাঠান; সেলার অনুমোদন দেন বা বদলাতে বলেন।' },
      { title: 'পোস্ট', body: 'ক্রিয়েটর পোস্ট করেন আর পোস্টের লিংক যোগ করেন।' },
      { title: 'পোস্ট যাচাই', body: 'চুক্তি অনুযায়ী পোস্ট মিলিয়ে দেখা হয়: প্লেসমেন্ট, সময় আর কোড বা লিংক।' },
      { title: 'সেটেল', body: 'ঠিক করা দাম সেটেল হয়, ফি পাতায় লেখা ফি কেটে।' },
    ],
    rolesEyebrow: 'শুরু করা',
    rolesTitle: 'দুই দিকেরই তিন ধাপ',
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
    closedBody: 'পাবলিক নেটওয়ার্কের সাথে এটা খুলবে। সেলাররা এখনই সাইন আপ করে শপ সাজাতে পারেন; ক্রিয়েটররা আর্লি অ্যাক্সেস চাইতে পারেন।',
  },
  footer: {
    tagline: 'বাংলাদেশের ফেসবুক সেলার আর ক্রিয়েটরদের জন্য।',
    product: 'প্রোডাক্ট',
    help: 'সহায়তা',
    legal: 'আইনি',
    support: 'সাপোর্ট',
    android: 'Android অ্যাপ',
    terms: 'শর্তাবলি',
    privacy: 'প্রাইভেসি পলিসি',
    deletion: 'অ্যাকাউন্ট মুছে ফেলা',
    rights: 'সর্বস্বত্ব সংরক্ষিত।',
    noTrackers: 'এই সাইটে কোনো থার্ড-পার্টি ট্র্যাকার নেই।',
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
    what: "ecomsbd is where Bangladesh's Facebook sellers and creators work together.",
    title: 'Sell through creators, on terms you set.',
    lead: 'Pay a commission only on delivered orders, or a fixed price for paid creator work: a video segment, an overlay, a Reel or a live.',
    seller: {
      cta: 'Start as a seller',
      note: 'Start on the Free plan',
    },
    creator: {
      cta: 'Join as a creator',
      ctaEarly: 'Request early access',
      note: 'No fee for creators on commission deals',
      noteEarly: 'Creator sign-up is opening in stages',
    },
    counts: { deals: '{n} live deals', creators: '{n} creators' },
    flow: {
      label: 'One order, start to finish',
      steps: ['Deal', 'Share', 'Order', 'Delivered', 'Commission'],
      product: 'Cotton three-piece',
      shop: 'Taant Ghor',
      perDelivered: 'per delivered order',
      shared: 'shared the link',
      order: 'New order',
      district: 'Mirpur, Dhaka',
      code: 'Code',
      delivered: 'Delivered',
      commission: 'Commission',
      payable: 'payable once the return window passes',
    },
  },
  how: {
    eyebrow: 'How it works',
    title: 'Three steps to start',
    tabs: { seller: 'Seller', creator: 'Creator' },
    seller: [
      {
        title: 'Set up your shop and courier',
        body: 'Take orders from your Page inbox messages and book them with {couriers}.',
      },
      {
        title: 'Post a deal or a campaign',
        body: 'Set the commission for each delivered order, or post a brief with a budget.',
      },
      {
        title: 'Creators sell, you ship',
        body: "Orders arrive with the creator's code. No delivery, no commission.",
      },
    ],
    creator: [
      {
        title: 'Set up your profile and channels',
        body: 'Add your YouTube, Facebook, Instagram or TikTok channels and build your rate card.',
      },
      {
        title: 'Take a deal or bid on a campaign',
        body: 'See the commission on every product before you take it.',
      },
      {
        title: 'Share and earn',
        body: 'Every delivered order from your link or code adds to your earnings.',
      },
    ],
    payDirect: 'Sellers pay on a weekly statement by bKash, Nagad or bank.',
    payEscrow: 'Payouts come through our payment partner.',
    more: 'See the details',
  },
  modes: {
    eyebrow: 'Ways to work together',
    title: 'Four ways to work together',
    lead: 'Pay on sales, or pay for a piece of work — whichever suits the product.',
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
      channel: 'Mitu Styles',
      sponsored: 'Sponsored',
      offer: '10% off · code MITU10',
      segment: 'Sponsored segment',
      order: 'Order now',
      caption: 'Where to get the three-piece? Code MITU10 — link below',
    },
    pricingTitle: 'Pricing models',
    pricing: {
      flat: { name: 'Flat fee', body: 'One price for the piece of work.' },
      cpm: { name: 'Per 1,000 verified views', body: "Views read from the platform's API, with a cap." },
      cpc: { name: 'Per click', body: 'Real clicks on the ecomsbd link, bots excluded.' },
      delivered: { name: 'On delivered orders', body: 'Commission on delivered orders from the code or link.' },
    },
  },
  trust: {
    eyebrow: 'Protection for both sides',
    title: 'The rules that are live today',
    soonLabel: 'Coming soon',
    soonEscrow: 'Payment protection (money held by a payment partner)',
    soonViews: 'Verified views on {platforms}',
    items: {
      delivered: {
        title: 'Commission on delivery only',
        body: 'Commission counts only when the courier marks the parcel delivered. Returns and cancellations void it.',
      },
      customers: {
        title: 'Your customers stay yours',
        body: "Creators see the order number, district and status — never the customer's name, phone or address.",
      },
      verified: {
        title: 'Verified views on {platforms}',
        body: "Views come from the platform's API, not from screenshots.",
      },
      hold: {
        title: 'A hold before payout',
        body: 'Money becomes payable only after the return window has passed.',
      },
      disputes: {
        title: 'Disputes',
        body: "Either side can open a dispute; support looks at both sides' evidence and decides.",
      },
      masked: {
        title: 'Contacts hidden before a deal',
        body: 'Before a deal starts, phone and bKash/Nagad numbers and links in messages stay hidden.',
      },
      sealed: {
        title: 'Sealed bids',
        body: "No creator can see another creator's bid.",
      },
      escrow: {
        title: 'Payment protection',
        body: 'Money stays with our payment partner until the work is checked.',
      },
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
    lead: 'Start with the Network alone. Turn on the full business dashboard whenever you want — free, and you can switch it off again.',
    network: {
      title: 'Network',
      items: [
        'Find and compare creators',
        'Commission deals and campaigns',
        'Hires, deliverables and payments',
        'Orders and courier — commission is counted from them',
      ],
    },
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
    turnOn: 'Turn on',
    turnOnNote: 'Free · switch it off any time',
    cta: 'Start as a seller',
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
  },
  faq: {
    eyebrow: 'Questions',
    title: 'What people ask first',
    what: {
      q: 'What is ecomsbd?',
      a: 'A platform for people who sell on Facebook Pages: orders, courier, COD and profit in one place, plus a network where creators sell your products.',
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
      a: "If it's returned or cancelled before payout, the commission is void. If it happens after, it's adjusted on the next statement.",
    },
    couriers: {
      q: 'Which couriers work?',
      a: '{couriers} — book and track from the app.',
    },
    customers: {
      q: 'Can creators see my customers?',
      a: "No. Creators see the order number, district, items and status — never the customer's name, phone or address.",
    },
    plan: {
      q: 'Do I need a paid plan to start?',
      a: 'No, you can start on Free. Take a plan for more orders, more courier accounts and lower fees; you can pay by bKash or Nagad.',
    },
    join: {
      q: 'How do I join as a creator?',
      open: 'Sign up, choose "Creator", add your channels, then take deals.',
      closed: "Creator sign-up is opening in stages. Sign up and request early access; we'll tell you when there's a place.",
    },
    views: {
      q: 'How are views verified?',
      a: "On {platforms}, views are read from the platform's API on set days. No screenshots.",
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
    stepsEyebrow: 'Getting started',
    stepsTitle: 'Three steps to your first creator sale',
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
    waysEyebrow: 'Two ways to earn',
    waysTitle: 'Commission or a fixed price',
    ways: {
      commission: {
        name: 'Commission deals',
        body: 'Pick a product and share your link or code. Every delivered order earns the commission shown on the deal.',
        fee: 'No fee for creators',
      },
      hire: {
        name: 'Paid work',
        body: 'Sellers hire you from your rate card or a campaign: a video segment, an overlay, a Reel, a short or a live.',
        fee: 'Creator fee on hires: {fee}',
      },
    },
    stepsEyebrow: 'Getting started',
    stepsTitle: 'Three steps to your first earning',
    paidEyebrow: 'Getting paid',
    paidTitle: 'When the money comes',
    paid: {
      hold: 'Commission on a delivered order becomes payable once the return window has passed.',
      direct: 'The seller pays you on a weekly statement by bKash, Nagad or bank.',
      escrow: 'Payouts come through our payment partner.',
      returns: "A return or cancellation before payout voids that order's commission.",
      hire: 'On paid work the price is agreed before you start. The seller can pay up to half in advance; the rest is settled after your post is checked.',
    },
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
    hireEyebrow: 'Paid work',
    hireTitle: 'From a brief to a checked post',
    hire: [
      {
        title: 'Hired',
        body: "From a campaign's sealed bids, a creator's rate card or a swarm's slots. Placement, timing and price are agreed up front.",
      },
      { title: 'Script approved', body: 'The creator sends a script or outline; the seller approves it or asks for changes.' },
      { title: 'Published', body: 'The creator publishes and adds the link to the post.' },
      { title: 'Post checked', body: 'The post is checked against the agreement: placement, timing and the code or link.' },
      { title: 'Settled', body: 'The agreed price is settled, less the fees on the Fees page.' },
    ],
    rolesEyebrow: 'Getting started',
    rolesTitle: 'Three steps for each side',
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
    closedBody: 'It opens with the public network. Sellers can sign up and set up their shop now; creators can request early access.',
  },
  footer: {
    tagline: "For Bangladesh's Facebook sellers and creators.",
    product: 'Product',
    help: 'Help',
    legal: 'Legal',
    support: 'Support',
    android: 'Android app',
    terms: 'Terms',
    privacy: 'Privacy policy',
    deletion: 'Account deletion',
    rights: 'All rights reserved.',
    noTrackers: 'No third-party trackers on this site.',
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
