/// Copy for paying by bKash / Nagad with a TrxID (V4 WP2.5).
///
/// Same meaning as the web's `mp.*` strings (`apps/web/lib/manual-payment.ts`).
library;

const manualPaymentEn = <String, String>{
  'mp.method': 'Paid with',
  'mp.payer': 'Number you sent from',
  'mp.trx': 'TrxID',
  'mp.trxHint':
      'The transaction ID in the bKash / Nagad confirmation message, '
      'e.g. 8N7A6D5C4B.',
  'mp.submit': 'Submit payment',
  'mp.invalidPayer': 'Enter the 11-digit mobile number you sent from.',
  'mp.invalidTrx': 'A TrxID is 6 to 20 letters and digits.',
  'mp.history': 'Your payments',
  'mp.state.SUBMITTED': 'Waiting for check',
  'mp.state.APPROVED': 'Approved',
  'mp.state.REJECTED': 'Not approved',
  'mp.why': 'Reason: {reason}',
  'mp.errUsed': 'This TrxID has already been submitted.',
  'mp.errTrx': 'A TrxID is 6 to 20 letters and digits.',
  'mp.errUnavailable': 'Paying by bKash or Nagad is not available right now.',
  'mp.bkash': 'bKash',
  'mp.nagad': 'Nagad',
  'mp.eps': 'Online payment (EPS)',
  'mp.other': 'Another way of paying',
  'mp.refunded': 'Refunded',
};

const manualPaymentBn = <String, String>{
  'mp.method': 'যেভাবে পাঠিয়েছেন',
  'mp.payer': 'যে নম্বর থেকে পাঠিয়েছেন',
  'mp.trx': 'TrxID',
  'mp.trxHint':
      'বিকাশ / নগদের কনফার্মেশন মেসেজে থাকা ট্রানজেকশন আইডি, যেমন 8N7A6D5C4B।',
  'mp.submit': 'পেমেন্ট জমা দিন',
  'mp.invalidPayer': 'যে ১১ সংখ্যার মোবাইল নম্বর থেকে পাঠিয়েছেন সেটি লিখুন।',
  'mp.invalidTrx': 'TrxID ৬ থেকে ২০টি ইংরেজি অক্ষর ও সংখ্যা হয়।',
  'mp.history': 'আপনার পেমেন্ট',
  'mp.state.SUBMITTED': 'যাচাইয়ের অপেক্ষায়',
  'mp.state.APPROVED': 'গ্রহণ করা হয়েছে',
  'mp.state.REJECTED': 'গ্রহণ করা হয়নি',
  'mp.why': 'কারণ: {reason}',
  'mp.errUsed': 'এই TrxID আগেই জমা দেওয়া হয়েছে।',
  'mp.errTrx': 'TrxID ৬ থেকে ২০টি ইংরেজি অক্ষর ও সংখ্যা হয়।',
  'mp.errUnavailable': 'এখন বিকাশ বা নগদে পেমেন্ট নেওয়া যাচ্ছে না।',
  'mp.bkash': 'বিকাশ',
  'mp.nagad': 'নগদ',
  'mp.eps': 'অনলাইন পেমেন্ট (EPS)',
  'mp.other': 'অন্যভাবে পেমেন্ট',
  'mp.refunded': 'ফেরত দেওয়া হয়েছে',
};
