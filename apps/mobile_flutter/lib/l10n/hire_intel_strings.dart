// V6 Phase H5: predictions, price advice, Value Score, team and recommendations.
// The same keys and words as the web's `lib/hire-intel.ts` (a test checks it).

const Map<String, String> hireIntelEn = <String, String>{
  'hire.i.views': 'Predicted views',
  'hire.i.range': '{low}–{high} in 8 of 10 posts',
  'hire.i.basis': 'From {n} verified videos',
  'hire.i.exposure': '{pct}% of the video’s viewers see this placement',
  'hire.i.learned': 'Adjusted with settled hires',
  'hire.i.fair': 'Fair range for you: {low}–{high}',
  'hire.i.fairNone':
      'Prove a channel with verified videos here to see a fair range for you.',
  'hire.i.cpm': 'About {mid} per 1,000 views ({low}–{high})',
  'hire.i.source.SEED': 'Starting estimate',
  'hire.i.source.SETTLED': 'From {n} settled hires',
  'hire.i.acceptInside':
      'Bids inside this range were hired {pct}% of the time ({n} bids).',
  'hire.i.acceptAbove': 'Bids above it: {pct}% ({n} bids).',
  'hire.i.budgetTitle': 'What this budget buys',
  'hire.i.advise': 'See what it buys',
  'hire.i.creators': '{n} creators at about {price} each',
  'hire.i.noCreator':
      'Not enough for one creator at the typical price ({price}).',
  'hire.i.span': '{low}–{high}, likely {mid}',
  'hire.i.budgetViews': 'Views',
  'hire.i.budgetClicks': 'Clicks on your link',
  'hire.i.budgetOrders': 'Orders',
  'hire.i.budgetDelivered': 'Delivered orders',
  'hire.i.basis.BENCHMARK':
      'From price benchmarks: no creator has a view model here yet.',
  'hire.i.basis.CREATORS': 'Simulated over creators with verified views.',
  'hire.i.noViews':
      'This format has no views to count (no API or no post of its own).',
  'hire.i.adviceOnly':
      'Estimates only: they never change a price or a payment.',
  'hire.i.sort': 'Sort bids',
  'hire.i.sort.newest': 'Newest',
  'hire.i.sort.value': 'Best value',
  'hire.i.sort.price': 'Lowest price',
  'hire.i.sort.views': 'Most views',
  'hire.i.value': 'Value',
  'hire.i.valueLine': '#{rank} · {views} views per ৳, even in a weak week',
  'hire.i.noScore': 'Not ranked: no verified videos or no fixed price',
  'hire.i.onTime': '{done} of {of} hires on time',
  'hire.i.newCreator': 'New here: no record yet',
  'hire.i.badge.BEST_VALUE': 'Best value',
  'hire.i.badge.SAFEST': 'Safest',
  'hire.i.badge.MOST_REACH': 'Most reach',
  'hire.i.team': 'Suggested team',
  'hire.i.teamHint':
      'The open bids that give the most for your budget together. Creators who share an audience count less.',
  'hire.i.teamBudget': 'Budget (৳)',
  'hire.i.teamAsk': 'Suggest a team',
  'hire.i.teamNone': 'No ranked bid fits this budget yet.',
  'hire.i.teamTotal': '{n} creators · {total} · {left} left',
  'hire.i.teamOver': '{n} creators · {total}, over the budget',
  'hire.i.teamOverlap': 'About {pct}% of their reach is the same audience.',
  'hire.i.teamEdit':
      'Untick anyone you do not want, then hire each one from their bid below.',
};

const Map<String, String> hireIntelBn = <String, String>{
  'hire.i.views': 'সম্ভাব্য ভিউ',
  'hire.i.range': '১০টার মধ্যে ৮টা পোস্টে {low}–{high}',
  'hire.i.basis': '{n}টা যাচাই করা ভিডিও থেকে',
  'hire.i.exposure': 'ভিডিওর দর্শকদের {pct}% এই জায়গাটা দেখেন',
  'hire.i.learned': 'শেষ হওয়া হায়ার দিয়ে ঠিক করা',
  'hire.i.fair': 'আপনার জন্য ন্যায্য দাম: {low}–{high}',
  'hire.i.fairNone':
      'আপনার জন্য ন্যায্য দাম দেখতে এখানে যাচাই করা ভিডিওসহ চ্যানেল প্রমাণ করুন।',
  'hire.i.cpm': 'প্রতি ১,০০০ ভিউতে প্রায় {mid} ({low}–{high})',
  'hire.i.source.SEED': 'শুরুর অনুমান',
  'hire.i.source.SETTLED': '{n}টা শেষ হওয়া হায়ার থেকে',
  'hire.i.acceptInside':
      'এই সীমার মধ্যের বিডে {pct}% বার হায়ার হয়েছে ({n}টা বিড)।',
  'hire.i.acceptAbove': 'এর বেশি দামের বিডে: {pct}% ({n}টা বিড)।',
  'hire.i.budgetTitle': 'এই বাজেটে কী পাবেন',
  'hire.i.advise': 'কী পাবেন দেখুন',
  'hire.i.creators': 'প্রায় {price} করে {n} জন ক্রিয়েটর',
  'hire.i.noCreator':
      'সাধারণ দামে ({price}) একজন ক্রিয়েটরের জন্যও যথেষ্ট নয়।',
  'hire.i.span': '{low}–{high}, সম্ভবত {mid}',
  'hire.i.budgetViews': 'ভিউ',
  'hire.i.budgetClicks': 'আপনার লিংকে ক্লিক',
  'hire.i.budgetOrders': 'অর্ডার',
  'hire.i.budgetDelivered': 'ডেলিভারি হওয়া অর্ডার',
  'hire.i.basis.BENCHMARK':
      'দামের বেঞ্চমার্ক থেকে: এখানে এখনো কোনো ক্রিয়েটরের ভিউ মডেল নেই।',
  'hire.i.basis.CREATORS': 'যাচাই করা ভিউসহ ক্রিয়েটরদের দিয়ে হিসাব করা।',
  'hire.i.noViews':
      'এই ফরম্যাটে গোনার মতো ভিউ নেই (API নেই বা নিজের পোস্ট নেই)।',
  'hire.i.adviceOnly': 'শুধু অনুমান: এতে কোনো দাম বা পেমেন্ট বদলায় না।',
  'hire.i.sort': 'বিড সাজান',
  'hire.i.sort.newest': 'নতুন আগে',
  'hire.i.sort.value': 'সেরা ভ্যালু',
  'hire.i.sort.price': 'কম দাম আগে',
  'hire.i.sort.views': 'বেশি ভিউ আগে',
  'hire.i.value': 'ভ্যালু',
  'hire.i.valueLine': '#{rank} · খারাপ সপ্তাহেও প্রতি ৳-এ {views} ভিউ',
  'hire.i.noScore': 'র‍্যাংক নেই: যাচাই করা ভিডিও বা নির্দিষ্ট দাম নেই',
  'hire.i.onTime': '{of}টা হায়ারের {done}টা সময়মতো',
  'hire.i.newCreator': 'এখানে নতুন: এখনো রেকর্ড নেই',
  'hire.i.badge.BEST_VALUE': 'সেরা ভ্যালু',
  'hire.i.badge.SAFEST': 'সবচেয়ে নিরাপদ',
  'hire.i.badge.MOST_REACH': 'সবচেয়ে বেশি দর্শক',
  'hire.i.team': 'প্রস্তাবিত টিম',
  'hire.i.teamHint':
      'আপনার বাজেটে যে খোলা বিডগুলো একসঙ্গে সবচেয়ে বেশি দেয়। একই দর্শকের ক্রিয়েটরদের কম ধরা হয়।',
  'hire.i.teamBudget': 'বাজেট (৳)',
  'hire.i.teamAsk': 'টিম সাজেস্ট করুন',
  'hire.i.teamNone': 'এই বাজেটে এখনো র‍্যাংক করা কোনো বিড মেলে না।',
  'hire.i.teamTotal': '{n} জন ক্রিয়েটর · {total} · বাকি {left}',
  'hire.i.teamOver': '{n} জন ক্রিয়েটর · {total}, বাজেটের বেশি',
  'hire.i.teamOverlap': 'তাদের দর্শকের প্রায় {pct}% একই মানুষ।',
  'hire.i.teamEdit':
      'যাকে চান না তার টিক তুলে দিন, তারপর নিচের বিড থেকে একজন একজন করে হায়ার করুন।',
};
