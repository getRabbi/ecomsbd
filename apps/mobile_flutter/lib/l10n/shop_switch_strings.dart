/// Copy for Settings → Features (launch run 19): the shop's own opt-in
/// switches, and "Feedback pathan". Same meaning as the web's `sw.*` / `fb.*`.
library;

const shopSwitchEn = <String, String>{
  'fb.title': 'Send feedback',
  'fb.subtitle':
      'Tell the ecomsbd team what is wrong or what you need. We read every one.',
  'fb.label': 'Your feedback',
  'fb.placeholder': 'What happened, and what did you expect?',
  'fb.screenshot': 'Add a screenshot (optional)',
  'fb.screenshotAdded': 'Screenshot: {name}',
  'fb.attached': 'Sent with it: the app version and the screen you came from.',
  'fb.send': 'Send feedback',
  'fb.sent': 'Thank you. Your reference: {reference}',
  'fb.failed': 'Could not send your feedback. Try again.',
  'fb.p.TOO_SHORT': 'Write a few words first.',
  'fb.p.TOO_LONG': 'Keep it under 2000 characters.',
  'fb.p.NOT_AN_IMAGE': 'The screenshot must be a PNG or JPEG image.',
  'fb.p.TOO_LARGE': 'The screenshot is larger than 2 MB.',
  'sw.title': 'Features',
  'sw.subtitle':
      'Calls, AI reading, fraud check and SMS: off until you turn them on',
  'sw.intro':
      'Each feature is off until you turn it on. Nothing calls a customer, sends an SMS or spends anything for your shop before that.',
  'sw.readOnly': 'Only the shop owner or a manager can change these.',
  'sw.loadFailed': 'Could not load your features.',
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
      'On. Calls start once you listen to your call intro and turn it on (on the web: Settings → Confirmation call voice).',
  'sw.b.NO_CONTACT': 'Add a customer contact number in Settings → SMS first.',
  'sw.b.KEY_REQUIRED':
      'Add your BD Courier API key first (on the web: Settings → Risk provider).',
  'sw.b.TEST_REQUIRED':
      'Run a successful connection test with your key first (on the web: Settings → Risk provider).',
  'cho.warn.AI_PARSE_LIMIT_REACHED':
      'The AI reading limit is reached for now. Check and fill in the rest yourself.',
  'cho.warn.AI_PARSE_UNAVAILABLE':
      'AI reading did not answer this time. Check each field before saving.',
};

const shopSwitchBn = <String, String>{
  'fb.title': 'ফিডব্যাক পাঠান',
  'fb.subtitle':
      'কী সমস্যা হচ্ছে বা কী দরকার, ecomsbd টিমকে জানান। আমরা প্রতিটি পড়ি।',
  'fb.label': 'আপনার ফিডব্যাক',
  'fb.placeholder': 'কী হয়েছে, আর আপনি কী আশা করেছিলেন?',
  'fb.screenshot': 'স্ক্রিনশট দিন (ইচ্ছা হলে)',
  'fb.screenshotAdded': 'স্ক্রিনশট: {name}',
  'fb.attached': 'সাথে যাবে: অ্যাপ ভার্সন এবং যে স্ক্রিন থেকে এসেছেন।',
  'fb.send': 'ফিডব্যাক পাঠান',
  'fb.sent': 'ধন্যবাদ। আপনার রেফারেন্স: {reference}',
  'fb.failed': 'ফিডব্যাক পাঠানো যায়নি। আবার চেষ্টা করুন।',
  'fb.p.TOO_SHORT': 'আগে কয়েকটি কথা লিখুন।',
  'fb.p.TOO_LONG': '২০০০ অক্ষরের মধ্যে লিখুন।',
  'fb.p.NOT_AN_IMAGE': 'স্ক্রিনশটটি PNG বা JPEG ছবি হতে হবে।',
  'fb.p.TOO_LARGE': 'স্ক্রিনশটটি ২ MB-এর বেশি বড়।',
  'sw.title': 'ফিচার',
  'sw.subtitle':
      'কল, AI দিয়ে পড়া, ফ্রড চেক ও SMS: আপনি চালু না করা পর্যন্ত বন্ধ',
  'sw.intro':
      'আপনি চালু না করা পর্যন্ত প্রতিটি ফিচার বন্ধ থাকে। তার আগে আপনার শপের জন্য কোনো কল, SMS বা খরচ হয় না।',
  'sw.readOnly': 'শুধু শপের মালিক বা ম্যানেজার এগুলো বদলাতে পারেন।',
  'sw.loadFailed': 'আপনার ফিচারগুলো লোড করা যায়নি।',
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
      'চালু। কলের শুরুর অংশটি শুনে চালু করলেই কল শুরু হবে (ওয়েবে: সেটিংস → কনফার্মেশন কলের ভয়েস)।',
  'sw.b.NO_CONTACT': 'আগে সেটিংস → SMS-এ গ্রাহকের জন্য যোগাযোগ নম্বর দিন।',
  'sw.b.KEY_REQUIRED':
      'আগে আপনার BD Courier API কী দিন (ওয়েবে: সেটিংস → রিস্ক প্রোভাইডার)।',
  'sw.b.TEST_REQUIRED':
      'আগে আপনার কী দিয়ে সফল কানেকশন টেস্ট করুন (ওয়েবে: সেটিংস → রিস্ক প্রোভাইডার)।',
  'cho.warn.AI_PARSE_LIMIT_REACHED':
      'এখন AI দিয়ে পড়ার সীমা শেষ। দেখে বাকিটা নিজে পূরণ করুন।',
  'cho.warn.AI_PARSE_UNAVAILABLE':
      'এবার AI উত্তর দেয়নি। সেভের আগে প্রতিটি তথ্য দেখে নিন।',
};
