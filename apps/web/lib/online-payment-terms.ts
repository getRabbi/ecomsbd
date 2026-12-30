/**
 * What the Terms and the Privacy Policy say about paying online with EPS.
 *
 * LEGAL REVIEW REQUIRED (2026-12-30). Nobody qualified has read these paragraphs.
 * While `ONLINE_PAYMENT_TEXT_REVIEWED` is false they are on no page. After the review: put in the
 * reviewed wording, set it to true, and move `termsUpdated` and the policy's `updated` (with the
 * dates written out beside them) to that day. `eps_payments_enabled` stays off until then,
 * because the checkout asks the buyer to agree to these terms.
 */
export const ONLINE_PAYMENT_TEXT_REVIEWED: boolean = false;

/** Terms, section 3. */
export const onlinePaymentTerms = {
  en: [
    'Paying online: on the web, a shop can pay for a plan, a pack or a fee bill on the payment page of EPS, a payment company. MS Howlader Traders, the business that runs ecomsbd, collects the money, and the payment page may show that name. Each payment is made once: we do not keep your card or wallet and we never charge you again by ourselves. You get what you bought after EPS confirms the payment to us. Coming back from the payment page is not a confirmation. If the answer is late, we keep asking EPS.',
    'If we took money twice for the same purchase, or took money and did not deliver what you bought, we return that payment in full. The rule that a pack is not refunded stays as it is for a pack you received.',
    'If you change to another plan before your paid time ends, however you pay, the days left become days on the new plan. We work this out from the monthly prices of the two plans on that day and round up to a whole day, so a dearer plan gives fewer days and a cheaper plan gives more. Before you pay we show how many days they become.',
  ],
  bn: [
    'অনলাইনে পেমেন্ট: ওয়েব থেকে দোকান প্ল্যান, প্যাক বা ফি-র বিলের টাকা EPS নামের একটি পেমেন্ট কোম্পানির পেজে দিতে পারে। ecomsbd যে ব্যবসা চালায়, সেই MS Howlader Traders টাকাটা নেয়, আর পেমেন্ট পেজে এই নাম দেখা যেতে পারে। প্রতিটি পেমেন্ট একবারের: আমরা আপনার কার্ড বা ওয়ালেট রেখে দিই না এবং নিজে থেকে আর কখনো টাকা কাটি না। EPS আমাদের কাছে পেমেন্ট নিশ্চিত করলে আপনি কেনা জিনিসটি পান। পেমেন্ট পেজ থেকে ফিরে আসা মানেই পেমেন্ট নিশ্চিত হওয়া নয়। উত্তর আসতে দেরি হলে আমরা EPS-কে জিজ্ঞাসা করতে থাকি।',
    'একই কেনাকাটার টাকা দুবার নেওয়া হলে, কিংবা টাকা নিয়েও কেনা জিনিসটি না দিলে, সেই পেমেন্টের পুরো টাকা আমরা ফেরত দিই। হাতে পাওয়া প্যাকের টাকা ফেরত হয় না, সেই নিয়ম আগের মতোই আছে।',
    'মেয়াদ শেষ হওয়ার আগে অন্য প্ল্যানে গেলে, টাকা যেভাবেই দিন, বাকি দিনগুলো নতুন প্ল্যানের দিনে বদলে যায়। সেদিন দুই প্ল্যানের মাসিক দাম ধরে হিসাব হয়, আর ভাঙা দিন হলে পুরো এক দিন ধরা হয়। তাই বেশি দামের প্ল্যানে দিন কমে, কম দামের প্ল্যানে দিন বাড়ে। কত দিন হবে, টাকা দেওয়ার আগেই তা দেখাই।',
  ],
};

/**
 * LEGAL REVIEW REQUIRED (2026-12-30): the shop's balance, Terms section 3. Two questions stand
 * before the wording: may ecomsbd hold money ahead for its own services without a permission of
 * Bangladesh Bank, and how and how fast must unused money go back. `shop_balance_enabled` stays off
 * until then.
 */
export const BALANCE_TEXT_REVIEWED: boolean = false;

export const balanceTerms = {
  en: [
    'Your balance: on the web, a shop can pay money ahead into a balance with ecomsbd. It pays only for ecomsbd. It cannot be moved to another shop or person, it earns nothing and it does not run out. If you write to support, we send back what is left.',
    'A plan paid on the web does not renew by itself, unless you turn that on. If you do, we take the price you agreed to from your balance in the last hour of your paid time and the plan goes on. We tell you 3 days before. If the balance is too low, or the plan or its price has changed to more than you agreed to, we take nothing and tell you. You can turn it off at any time. A renewal that has started is not refunded.',
  ],
  bn: [
    'আপনার ব্যালেন্স: ওয়েব থেকে দোকান আগাম টাকা দিয়ে ecomsbd-তে ব্যালেন্স রাখতে পারে। এই টাকায় শুধু ecomsbd-এর পেমেন্ট হয়। এটি অন্য দোকান বা মানুষকে দেওয়া যায় না, এতে কোনো লাভ জমে না, আর এর মেয়াদ শেষ হয় না। সাপোর্টে লিখলে বাকি টাকা আমরা ফেরত পাঠাই।',
    'ওয়েবে কেনা প্ল্যান নিজে থেকে নবায়ন হয় না, যদি না আপনি তা চালু করেন। চালু করলে মেয়াদের শেষ ঘণ্টায় আপনার রাজি হওয়া দামটি ব্যালেন্স থেকে নেওয়া হয়, আর প্ল্যান চলতে থাকে। ৩ দিন আগে আমরা জানাই। ব্যালেন্সে টাকা কম থাকলে, কিংবা প্ল্যান বদলালে বা দাম আপনার রাজি হওয়া দামের চেয়ে বাড়লে, কোনো টাকা নেওয়া হয় না, আপনাকে জানানো হয়। যেকোনো সময় এটি বন্ধ করতে পারেন। শুরু হয়ে যাওয়া নবায়নের টাকা ফেরত হয় না।',
  ],
};

/** Privacy Policy, section 4. */
export const onlinePaymentPrivacy = {
  en: [
    'When you pay us online on the web, we send EPS, the payment company, what its page needs: the name, mobile number, e-mail address, address, city or upazila, district and post code you write in the payment form, the country (Bangladesh), what you are buying, the amount and our payment number. We use those buyer details to open the payment page and do not keep them with the payment. You give your card or wallet details to the payment page, not to us. We keep the payment number, the item, the amount, the state and times of the payment, EPS’s own transaction number and the name of the card or wallet service it reports, and that you agreed to the terms. EPS handles the information it receives under its own terms and privacy policy.',
  ],
  bn: [
    'ওয়েব থেকে অনলাইনে আমাদের টাকা দিলে পেমেন্ট কোম্পানি EPS-এর পেজের যা দরকার, আমরা তা পাঠাই: পেমেন্ট ফর্মে আপনার লেখা নাম, মোবাইল নম্বর, ই-মেইল, ঠিকানা, শহর বা উপজেলা, জেলা ও পোস্ট কোড, দেশের নাম (বাংলাদেশ), কী কিনছেন, টাকার পরিমাণ এবং আমাদের পেমেন্ট নম্বর। ক্রেতার এই তথ্য দিয়ে আমরা পেমেন্ট পেজ খুলি, পেমেন্টের সঙ্গে এগুলো রেখে দিই না। কার্ড বা ওয়ালেটের তথ্য আপনি পেমেন্ট পেজে দেন, আমাদের নয়। আমরা রাখি পেমেন্ট নম্বর, কী কেনা হলো, টাকার পরিমাণ, পেমেন্টের অবস্থা ও সময়, EPS-এর নিজের লেনদেন নম্বর, কোন কার্ড বা ওয়ালেট সেবায় টাকা এসেছে বলে EPS জানায় তার নাম, আর আপনি শর্তে রাজি হয়েছেন সেই তথ্য। EPS যে তথ্য পায়, তা তার নিজের শর্ত ও গোপনীয়তা নীতি অনুযায়ী ব্যবহার করে।',
  ],
};

/** The paragraphs a page shows: none before the review. */
export const reviewed = (paragraphs: string[], done: boolean = ONLINE_PAYMENT_TEXT_REVIEWED): string[] => (done ? paragraphs : []);
