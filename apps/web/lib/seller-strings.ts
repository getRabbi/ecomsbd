/**
 * The seller's app, final words (docs/design/seller-final, D2). One word for each thing on
 * every seller screen: "product" (never deal or listing), "job" (hire), "request"
 * (application), "payment" (statement), "Messages". The API keeps its own names.
 * Loaded with the seller's screens (`seller-register.ts`), never on other pages.
 */
export const sellerEn = {
  // Work
  's.work.title': 'Work',
  's.work.sub': 'Everything you and your creators are doing now',
  's.work.post': 'Post a product',
  's.work.hire': 'Hire a creator',
  's.work.tab.jobs': 'Jobs',
  's.work.tab.products': 'Products',
  's.work.tab.requests': 'Requests',
  's.work.tab.finished': 'Finished',
  's.work.sellers': 'Creators who sell for you',
  's.work.briefs': 'Many creators at once',
  's.work.briefsHint': 'One brief, many creators. They send you a price and you choose.',
  's.work.newBrief': 'Write a brief',
  // Orders
  's.ord.title': 'Orders from creators',
  's.ord.sub': 'Orders that came through a creator’s link. All your other orders are in the Workstation.',
  's.ord.add': 'Add an order',
} as const;

export type SellerKey = keyof typeof sellerEn;

export const sellerBn: Record<SellerKey, string> = {
  's.work.title': 'কাজ',
  's.work.sub': 'আপনি আর আপনার ক্রিয়েটররা এখন যা করছেন',
  's.work.post': 'পণ্য দিন',
  's.work.hire': 'নতুন কাজ দিন',
  's.work.tab.jobs': 'চলছে',
  's.work.tab.products': 'পণ্য',
  's.work.tab.requests': 'অনুরোধ',
  's.work.tab.finished': 'শেষ',
  's.work.sellers': 'যে ক্রিয়েটররা আপনার পণ্য বেচেন',
  's.work.briefs': 'একসাথে অনেক ক্রিয়েটর',
  's.work.briefsHint': 'একটা ব্রিফ, অনেক ক্রিয়েটর। তাঁরা দাম পাঠান, আপনি বেছে নেন।',
  's.work.newBrief': 'ব্রিফ লিখুন',
  's.ord.title': 'ক্রিয়েটরের অর্ডার',
  's.ord.sub': 'ক্রিয়েটরের লিংক থেকে আসা অর্ডার। বাকি সব অর্ডার ওয়ার্কস্টেশনে।',
  's.ord.add': 'অর্ডার যোগ করুন',
};
