/// V5 Phase M4 copy on the phone: weekly statements, fee invoices, the
/// creator's receive number and disputes. Same meaning as the web's
/// `money.*` / `dispute.*` keys (`apps/web/lib/market-money.ts`).
library;

const moneyEn = <String, String>{
  'money.title': 'Creator money',
  'money.subtitle': 'Weekly creator statements and the marketplace fee.',
  'money.mode.DIRECT':
      'You pay creators directly (bKash, Nagad or bank) each week.',
  'money.mode.ESCROW':
      'Creators are paid from your wallet when the return hold ends.',
  'money.overdue':
      'A creator payment or fee is overdue: your deals take no new creators until it is paid.',
  'money.statements': 'Weekly statements',
  'money.statementsEmpty':
      'No statements yet. They arrive on Fridays once a commission is released.',
  'money.creator.statements': 'Payments from sellers',
  'money.creator.statementsEmpty':
      'No statements yet. Sellers pay each Friday once the return hold ends.',
  'money.due': 'Due {date}',
  'money.payTo': 'Pay to: {to}',
  'money.payToMissing':
      'The creator has not added a receive number yet. Ask them in the deal chat.',
  'money.clawback': 'Returned sales taken off: {amount}',
  'money.trxRef': 'TrxID (optional)',
  'money.markPaid': 'Mark paid',
  'money.received': 'Received',
  'money.notReceived': 'Not received',
  'money.notReceivedWhy': 'What happened? (the seller sees this)',
  'money.state.OPEN': 'To pay',
  'money.state.PAID_MARKED': 'Marked paid',
  'money.state.SETTLED': 'Settled',
  'money.state.OVERDUE': 'Overdue',
  'money.state.DISPUTED': 'Disputed',
  'money.fees': 'Marketplace fee invoices',
  'money.feesEmpty':
      'No fee invoices. The fee is billed monthly on commissions you paid.',
  'money.fee.month': 'Fee for {month}',
  'money.fee.state.OPEN': 'Unpaid',
  'money.fee.state.SUBMITTED': 'TrxID being checked',
  'money.fee.state.PAID': 'Paid',
  'money.fee.pay': 'Pay with bKash / Nagad',
  'money.fee.payer': 'Your bKash/Nagad number',
  'money.fee.trx': 'TrxID',
  'money.fee.send': 'Send TrxID',
  'money.receive.title': 'Where you receive money',
  'money.receive.hint':
      'Sellers see this number only on their own statements, to pay you.',
  'money.receive.number': 'bKash / Nagad number',
  'money.receive.current': 'Current: {masked}',
  'money.receive.save': 'Save',
  'money.receive.missing':
      'Add where you receive money so sellers can pay you.',
  'money.balance.available': 'Available: {amount}',
  'money.disputes': 'Disputes',
  'dispute.open': 'Open a dispute',
  'dispute.summary': 'What is wrong?',
  'dispute.send': 'Send',
  'dispute.sent': 'Dispute sent. The other side answers within 72 hours.',
  'dispute.kind.ATTRIBUTION': 'Who the order counts for',
  'dispute.kind.COMMISSION_AMOUNT': 'The commission amount',
  'dispute.kind.NON_PAYMENT': 'A payment did not arrive',
  'dispute.kind.CONTENT_BREACH': 'Content against the deal',
  'dispute.kind.FRAUD': 'Fraud',
  'dispute.state.OPEN': 'Waiting for an answer',
  'dispute.state.RESPONDED': 'Answered',
  'dispute.state.IN_MEDIATION': 'ecomsbd is reviewing',
  'dispute.state.RESOLVED': 'Decided',
  'dispute.state.WITHDRAWN': 'Withdrawn',
};

const moneyBn = <String, String>{
  'money.title': 'ক্রিয়েটরের টাকা',
  'money.subtitle': 'ক্রিয়েটরদের সাপ্তাহিক স্টেটমেন্ট ও মার্কেটপ্লেস ফি।',
  'money.mode.DIRECT':
      'প্রতি সপ্তাহে আপনি নিজে ক্রিয়েটরদের টাকা দেন (বিকাশ, নগদ বা ব্যাংক)।',
  'money.mode.ESCROW':
      'রিটার্ন হোল্ড শেষ হলে আপনার ওয়ালেট থেকে ক্রিয়েটরদের টাকা দেওয়া হয়।',
  'money.overdue':
      'একটি ক্রিয়েটর পেমেন্ট বা ফি বাকি: পরিশোধ না হওয়া পর্যন্ত নতুন ক্রিয়েটর যোগ হবে না।',
  'money.statements': 'সাপ্তাহিক স্টেটমেন্ট',
  'money.statementsEmpty':
      'এখনো কোনো স্টেটমেন্ট নেই। কমিশন release হলে শুক্রবারে আসবে।',
  'money.creator.statements': 'সেলারদের পেমেন্ট',
  'money.creator.statementsEmpty':
      'এখনো স্টেটমেন্ট নেই। রিটার্ন হোল্ড শেষ হলে সেলাররা প্রতি শুক্রবার টাকা দেন।',
  'money.due': '{date}-এর মধ্যে',
  'money.payTo': 'যেখানে পাঠাবেন: {to}',
  'money.payToMissing':
      'ক্রিয়েটর এখনো টাকা নেওয়ার নম্বর দেননি। ডিল চ্যাটে জিজ্ঞেস করুন।',
  'money.clawback': 'ফেরত বিক্রির টাকা বাদ: {amount}',
  'money.trxRef': 'TrxID (ঐচ্ছিক)',
  'money.markPaid': 'পেমেন্ট দিয়েছি',
  'money.received': 'পেয়েছি',
  'money.notReceived': 'পাইনি',
  'money.notReceivedWhy': 'কী হয়েছে? (সেলার এটি দেখবেন)',
  'money.state.OPEN': 'দিতে হবে',
  'money.state.PAID_MARKED': 'দেওয়া হয়েছে বলা হয়েছে',
  'money.state.SETTLED': 'মিটে গেছে',
  'money.state.OVERDUE': 'সময় পার',
  'money.state.DISPUTED': 'অভিযোগ চলছে',
  'money.fees': 'মার্কেটপ্লেস ফি ইনভয়েস',
  'money.feesEmpty':
      'কোনো ফি ইনভয়েস নেই। পরিশোধ করা কমিশনের উপর মাসে একবার ফি বিল হয়।',
  'money.fee.month': '{month}-এর ফি',
  'money.fee.state.OPEN': 'বাকি',
  'money.fee.state.SUBMITTED': 'TrxID যাচাই হচ্ছে',
  'money.fee.state.PAID': 'পরিশোধিত',
  'money.fee.pay': 'বিকাশ / নগদে দিন',
  'money.fee.payer': 'আপনার বিকাশ/নগদ নম্বর',
  'money.fee.trx': 'TrxID',
  'money.fee.send': 'TrxID পাঠান',
  'money.receive.title': 'যেখানে টাকা নেবেন',
  'money.receive.hint':
      'সেলাররা শুধু নিজেদের স্টেটমেন্টে এই নম্বর দেখবেন, আপনাকে টাকা দিতে।',
  'money.receive.number': 'বিকাশ / নগদ নম্বর',
  'money.receive.current': 'বর্তমান: {masked}',
  'money.receive.save': 'সেভ করুন',
  'money.receive.missing':
      'সেলাররা যেন টাকা দিতে পারেন, টাকা নেওয়ার নম্বর দিন।',
  'money.balance.available': 'তোলা যাবে: {amount}',
  'money.disputes': 'অভিযোগ',
  'dispute.open': 'অভিযোগ করুন',
  'dispute.summary': 'সমস্যা কী?',
  'dispute.send': 'পাঠান',
  'dispute.sent': 'অভিযোগ পাঠানো হয়েছে। অন্য পক্ষ ৭২ ঘণ্টার মধ্যে উত্তর দেবে।',
  'dispute.kind.ATTRIBUTION': 'অর্ডারটি কার নামে',
  'dispute.kind.COMMISSION_AMOUNT': 'কমিশনের পরিমাণ',
  'dispute.kind.NON_PAYMENT': 'টাকা আসেনি',
  'dispute.kind.CONTENT_BREACH': 'ডিলের নিয়ম ভাঙা কনটেন্ট',
  'dispute.kind.FRAUD': 'প্রতারণা',
  'dispute.state.OPEN': 'উত্তরের অপেক্ষায়',
  'dispute.state.RESPONDED': 'উত্তর এসেছে',
  'dispute.state.IN_MEDIATION': 'ecomsbd দেখছে',
  'dispute.state.RESOLVED': 'সিদ্ধান্ত হয়েছে',
  'dispute.state.WITHDRAWN': 'তুলে নেওয়া হয়েছে',
};
