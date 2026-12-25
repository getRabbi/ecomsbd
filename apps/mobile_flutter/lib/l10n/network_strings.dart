/// WP "Two personas, one key": the Creator Studio's tabs and network access
/// (same meaning as the web's `net.*` and `nav.*` keys in `lib/personas.ts`).
library;

const networkEn = <String, String>{
  'mkt.tab.home': 'Home',
  'mkt.tab.opportunities': 'Opportunities',
  'mkt.tab.work': 'My work',
  'mkt.studio.home': 'Your Studio at a glance.',
  'mkt.studio.opportunities': 'Campaign briefs from shops that suit you.',
  'mkt.studio.work': 'Your deals and hires in one place.',
  'net.messages': 'Messages',
  'net.brands': 'Brands',
  'net.brandsHint': 'Shops on ecomsbd that work with creators.',
  'net.brandsEmpty':
      'Shops show here once support approves them for the network.',
  'net.brandDeals':
      '{n} active {n|deal|deals} · {m} active {m|campaign|campaigns}',
  'net.paysOnTime': 'Pays on time',
  'net.follow': 'Follow',
  'net.following': 'Following',
  'net.pendingTitle': 'Approval pending',
  'net.pendingBody':
      'Finish these while support reviews your Studio. Until it is approved you are not shown to shops, and you cannot apply, bid, take deals or message.',
  'net.declinedTitle': 'Not approved',
  'net.declinedBody':
      'Support did not approve your Studio ({reason}). Improve your profile and ask again.',
  'net.check.profile_complete': 'Profile complete',
  'net.check.channel_connected': 'Channel connected',
  'net.check.rate_card': 'Rate card published',
  'net.askAgain': 'Ask again',
  'net.request': 'Request network access',
  'net.requestBody':
      'Explore creators, open full profiles and save shortlists now. To invite, hire, message or publish deals, ask support for network access.',
  'net.note': 'Note for support (optional)',
  'net.send': 'Send request',
  'net.sent':
      'Request sent. Support will review it; you will get an email and a notice.',
  'net.shopPending':
      'Support is reviewing your request. Keep browsing; you will get an email and a notice when it is decided.',
  'net.shopDeclined':
      'Support did not approve the request ({reason}). You can ask again.',
};

const networkBn = <String, String>{
  'mkt.tab.home': 'হোম',
  'mkt.tab.opportunities': 'সুযোগ',
  'mkt.tab.work': 'আমার কাজ',
  'mkt.studio.home': 'এক নজরে আপনার স্টুডিও।',
  'mkt.studio.opportunities': 'আপনার সাথে মেলে এমন শপের ক্যাম্পেইন ব্রিফ।',
  'mkt.studio.work': 'আপনার ডিল আর হায়ার এক জায়গায়।',
  'net.messages': 'মেসেজ',
  'net.brands': 'ব্র্যান্ড',
  'net.brandsHint': 'ecomsbd-এর যেসব শপ ক্রিয়েটরদের সাথে কাজ করে।',
  'net.brandsEmpty': 'সাপোর্ট নেটওয়ার্কে অনুমোদন দিলে শপগুলো এখানে দেখা যাবে।',
  'net.brandDeals': '{n}টি চালু ডিল · {m}টি চালু ক্যাম্পেইন',
  'net.paysOnTime': 'সময়মতো পেমেন্ট করে',
  'net.follow': 'ফলো',
  'net.following': 'ফলো করছেন',
  'net.pendingTitle': 'অনুমোদনের অপেক্ষায়',
  'net.pendingBody':
      'সাপোর্ট আপনার স্টুডিও দেখার সময় এগুলো শেষ করুন। অনুমোদনের আগে শপরা আপনাকে দেখবে না, আর আবেদন, বিড, ডিল নেওয়া বা মেসেজ করা যাবে না।',
  'net.declinedTitle': 'অনুমোদন হয়নি',
  'net.declinedBody':
      'সাপোর্ট আপনার স্টুডিও অনুমোদন করেনি ({reason})। প্রোফাইল ঠিক করে আবার চান।',
  'net.check.profile_complete': 'প্রোফাইল সম্পূর্ণ',
  'net.check.channel_connected': 'চ্যানেল যুক্ত',
  'net.check.rate_card': 'রেট কার্ড প্রকাশিত',
  'net.askAgain': 'আবার চান',
  'net.request': 'নেটওয়ার্ক অ্যাক্সেস চান',
  'net.requestBody':
      'এখনই ক্রিয়েটর খুঁজুন, পুরো প্রোফাইল দেখুন আর শর্টলিস্ট রাখুন। ইনভাইট, হায়ার, মেসেজ বা ডিল প্রকাশ করতে সাপোর্টের কাছে নেটওয়ার্ক অ্যাক্সেস চান।',
  'net.note': 'সাপোর্টের জন্য নোট (ঐচ্ছিক)',
  'net.send': 'অনুরোধ পাঠান',
  'net.sent':
      'অনুরোধ পাঠানো হয়েছে। সাপোর্ট দেখে জানাবে; ইমেইল আর নোটিশ পাবেন।',
  'net.shopPending':
      'সাপোর্ট আপনার অনুরোধ দেখছে। খুঁজে দেখতে থাকুন; সিদ্ধান্ত হলে ইমেইল আর নোটিশ পাবেন।',
  'net.shopDeclined':
      'সাপোর্ট অনুরোধটি অনুমোদন করেনি ({reason})। আবার চাইতে পারেন।',
};
