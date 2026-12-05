/// V5 WP-M6.3 copy on the phone: the creator's invite link and boost, and
/// suggested replies in deal chat. Same keys and meaning as the web's
/// `growth.*` (`apps/web/lib/market-growth.ts`).
library;

const growthEn = <String, String>{
  'growth.ref.title': 'Invite creators',
  'growth.ref.body':
      'Share your link. When a creator who joined from it makes a delivered sale that passes its hold, your profile is shown a little more to sellers for {days} days. No money changes hands.',
  'growth.ref.noCode':
      'Finish your profile (handle and terms) to get your link.',
  'growth.ref.copy': 'Copy link',
  'growth.ref.copied': 'Copied',
  'growth.ref.boostOn': 'Boost on until {date}',
  'growth.ref.boostOff': 'No boost right now',
  'growth.ref.invited': 'Joined from your link: {count}',
  'growth.ref.unnamed': 'Still setting up',
  'growth.ref.state.PENDING': 'Waiting for a delivered sale',
  'growth.ref.state.QUALIFIED': 'Qualified',
  'growth.ref.state.REWARDED': 'Boost earned',
  'growth.ref.state.VOID': 'Expired',
  'growth.ref.invitedBy': 'Invited by (handle, optional)',
  'growth.reply.suggest': 'Suggest replies',
  'growth.reply.loading': 'Thinking…',
  'growth.reply.none': 'No suggestion right now. Write your own.',
  'growth.reply.hint':
      'Tap one to put it in the box. Nothing is sent until you press Send.',
};

const growthBn = <String, String>{
  'growth.ref.title': 'ক্রিয়েটরদের আমন্ত্রণ জানান',
  'growth.ref.body':
      'আপনার লিংক শেয়ার করুন। এই লিংক থেকে যোগ দেওয়া কোনো ক্রিয়েটরের ডেলিভারি হওয়া বিক্রি হোল্ড পার হলে, {days} দিন সেলারদের কাছে আপনার প্রোফাইল একটু বেশি দেখানো হবে। কোনো টাকা লেনদেন হয় না।',
  'growth.ref.noCode': 'লিংক পেতে প্রোফাইল শেষ করুন (হ্যান্ডেল ও শর্ত)।',
  'growth.ref.copy': 'লিংক কপি করুন',
  'growth.ref.copied': 'কপি হয়েছে',
  'growth.ref.boostOn': '{date} পর্যন্ত বুস্ট চালু',
  'growth.ref.boostOff': 'এখন কোনো বুস্ট নেই',
  'growth.ref.invited': 'আপনার লিংক থেকে যোগ দিয়েছেন: {count}',
  'growth.ref.unnamed': 'এখনো সেটআপ করছেন',
  'growth.ref.state.PENDING': 'ডেলিভারি হওয়া বিক্রির অপেক্ষায়',
  'growth.ref.state.QUALIFIED': 'যোগ্য',
  'growth.ref.state.REWARDED': 'বুস্ট পেয়েছেন',
  'growth.ref.state.VOID': 'মেয়াদ শেষ',
  'growth.ref.invitedBy': 'কে আমন্ত্রণ জানিয়েছেন (হ্যান্ডেল, ঐচ্ছিক)',
  'growth.reply.suggest': 'উত্তর সাজেস্ট করুন',
  'growth.reply.loading': 'ভাবছি…',
  'growth.reply.none': 'এখন কোনো সাজেশন নেই। নিজে লিখুন।',
  'growth.reply.hint':
      'একটিতে ট্যাপ করলে বক্সে বসবে। Send না চাপা পর্যন্ত কিছু পাঠানো হয় না।',
};
