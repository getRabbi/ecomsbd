# Privacy policy — marketplace addendum (DRAFT)

> **PENDING LEGAL REVIEW.** An addendum to the published privacy policy
> (`/privacy-policy`, `docs/PRIVACY.md`) for the ecomsbd Network (V5). Written
> from what the code does (`app/privacy/market.py`, `app/exports/service.py`,
> spec §1.2 privacy walls). Not legal advice and not yet published.

---

## English

**What we collect from creators.** Your phone number (to sign in), the profile
you write (handle, name, bio, photo, niches, audience districts, languages),
the channels you link and their declared followers, the payout method you set
(stored encrypted; shown to you masked), your deals, messages with sellers,
reviews, your replies to reviews and the reviews you report, and how you use
the deal feed (what was shown, opened, saved, hidden or shared).

**What we collect when someone clicks a creator's link.** A hash of the
visitor's network address with a salt that changes every day, the browser
family, the referring site's host, and a random first-party visitor id (a
cookie, also stored only as a hash). We never store the address itself. A
shopper who orders through the order form gives their name, phone and address
to the **seller**, as with any order from that shop.

**Who sees what.**
- Sellers see your public profile, your level and ratings, and the deals and
  orders you brought them; they never see your payout method, except, in DIRECT
  settlement, the receive number printed on their own statement to you.
- Creators never see a customer's name, phone number or address.
- Public pages never show product cost or margin, customer data, exact seller
  revenue (bands only) or any count below 5.
- Signed-in members read the reviews about you, and your replies, with the kind
  of person who wrote them and the month, never a name or the deal. The two
  sides of the deal see each other's name. Public pages show, from 5 reviews,
  only stars, tags and the month. Phone numbers and other contacts written in a
  review or a reply are hidden.
- Our staff read a reported review, its reply and the report. They may keep the
  review, hide its text or remove it, and record the reason.
- Before a contract, chat hides phone numbers, wallet numbers, emails and chat
  links.

**Automated decisions.** The deal feed is ranked by a model. Rankings never
change money: commissions follow fixed, written rules, and integrity checks
that can hold a commission name their reason and are decided by a person.

**Processors.** As in the main policy, plus Cloudflare Workers AI for listing
text embeddings (listing and public profile text only, no customer data) when
that feature is on.

**Keeping data.** Link clicks 90 days; feed training samples 45 days; feed
interactions 180 days. Records of money (commissions, statements, the
marketplace ledger, disputes) are kept as long as the law requires.

**Export.** A creator workspace can download its earnings and its deals as CSV
(Settings → Data & privacy), on any plan.

**Deletion.** When you delete a creator workspace, after the grace period we:
end your open contracts (your links and codes stop counting); erase your handle,
name, bio, photo, audience and payout method; delete your channel links, follows
and storefront; delete your feed history; and erase the text of messages,
reviews, replies and reports you wrote. We keep the records of money (commissions, statements,
ledger, disputes, review stars), which then point at "Deleted creator", not at
you. A seller's deletion also ends its listings and removes its public pages.

---

## বাংলা

**ক্রিয়েটরের কাছ থেকে যা সংগ্রহ করি।** আপনার ফোন নম্বর (সাইন ইনের জন্য), আপনার লেখা
প্রোফাইল (হ্যান্ডেল, নাম, পরিচিতি, ছবি, বিষয়, দর্শকের জেলা, ভাষা), যুক্ত করা চ্যানেল ও
ঘোষিত ফলোয়ার, আপনার দেওয়া পেমেন্ট মাধ্যম (এনক্রিপ্ট করে রাখা; আপনাকে আংশিক লুকিয়ে
দেখানো হয়), আপনার ডিল, বিক্রেতার সাথে মেসেজ, রিভিউ, রিভিউয়ের উত্তর ও আপনার করা রিপোর্ট, এবং ডিল ফিড কীভাবে ব্যবহার করেন
(কী দেখানো হলো, খোলা, সেভ, লুকানো বা শেয়ার হলো)।

**কেউ ক্রিয়েটরের লিংকে ক্লিক করলে যা সংগ্রহ করি।** ভিজিটরের নেটওয়ার্ক ঠিকানার একটি
হ্যাশ (প্রতিদিন বদলানো সল্ট দিয়ে), ব্রাউজারের ধরন, যে সাইট থেকে এসেছেন তার হোস্ট, এবং
একটি র‍্যান্ডম ভিজিটর আইডি (কুকি, এটিও শুধু হ্যাশ হিসেবে রাখা)। ঠিকানা নিজে কখনো রাখি না।
অর্ডার ফর্মে অর্ডার করলে ক্রেতা তাঁর নাম, ফোন ও ঠিকানা **বিক্রেতাকে** দেন, শপের অন্য যেকোনো
অর্ডারের মতোই।

**কে কী দেখে।**
- বিক্রেতারা আপনার পাবলিক প্রোফাইল, লেভেল ও রেটিং, এবং আপনার আনা ডিল ও অর্ডার দেখেন;
  আপনার পেমেন্ট মাধ্যম দেখেন না, শুধু DIRECT পদ্ধতিতে তাঁদের নিজের স্টেটমেন্টে ছাপা
  প্রাপকের নম্বর ছাড়া।
- ক্রিয়েটর কখনো ক্রেতার নাম, ফোন নম্বর বা ঠিকানা দেখেন না।
- পাবলিক পেজে কখনো পণ্যের খরচ বা লাভ, ক্রেতার তথ্য, বিক্রেতার সঠিক আয় (শুধু পরিসর)
  বা ৫-এর কম কোনো সংখ্যা দেখানো হয় না।
- সাইন ইন করা সদস্যরা আপনাকে নিয়ে লেখা রিভিউ ও আপনার উত্তর পড়েন; কে লিখেছেন তা শুধু ধরন
  (শপ বা ক্রিয়েটর) ও মাস দিয়ে বোঝানো হয়, নাম বা ডিল কখনো নয়। ডিলের দুই পক্ষ একে অপরের নাম
  দেখেন। পাবলিক পেজে ৫টি রিভিউ হলে শুধু তারা, ট্যাগ ও মাস দেখায়। রিভিউ বা উত্তরে লেখা ফোন
  নম্বর ও অন্য যোগাযোগের তথ্য লুকানো থাকে।
- রিপোর্ট করা রিভিউ, তার উত্তর ও রিপোর্ট আমাদের কর্মীরা পড়েন। তাঁরা রিভিউ রাখতে, লেখা লুকাতে বা
  রিভিউ সরাতে পারেন, এবং কারণ লিখে রাখেন।
- চুক্তির আগে চ্যাটে ফোন নম্বর, ওয়ালেট নম্বর, ইমেইল ও চ্যাট লিংক লুকানো থাকে।

**স্বয়ংক্রিয় সিদ্ধান্ত।** ডিল ফিড একটি মডেল সাজায়। সাজানো কখনো টাকা বদলায় না: কমিশন
চলে স্থির, লিখিত নিয়মে; যে যাচাই কমিশন আটকাতে পারে তার কারণ লেখা থাকে এবং সিদ্ধান্ত নেন
একজন মানুষ।

**প্রসেসর।** মূল নীতির মতোই, সাথে Cloudflare Workers AI — ফিচারটি চালু থাকলে শুধু
লিস্টিং ও পাবলিক প্রোফাইলের লেখা থেকে এমবেডিং তৈরির জন্য (ক্রেতার কোনো তথ্য নয়)।

**কতদিন রাখি।** লিংক ক্লিক ৯০ দিন; ফিডের ট্রেনিং নমুনা ৪৫ দিন; ফিডের ইন্টারঅ্যাকশন ১৮০
দিন। টাকার রেকর্ড (কমিশন, স্টেটমেন্ট, মার্কেটপ্লেস লেজার, বিরোধ) আইন যতদিন চায় ততদিন রাখা হয়।

**এক্সপোর্ট।** ক্রিয়েটর ওয়ার্কস্পেস তার আয় ও ডিলের তালিকা CSV হিসেবে ডাউনলোড করতে পারে
(সেটিংস → ডেটা ও গোপনীয়তা), যেকোনো প্ল্যানে।

**ডিলিট।** ক্রিয়েটর ওয়ার্কস্পেস ডিলিট করলে নির্ধারিত অপেক্ষার পর আমরা: চলমান চুক্তি শেষ
করি (আপনার লিংক ও কোড আর গণ্য হয় না); আপনার হ্যান্ডেল, নাম, পরিচিতি, ছবি, দর্শক ও
পেমেন্ট মাধ্যম মুছে ফেলি; চ্যানেল লিংক, ফলো ও স্টোরফ্রন্ট মুছে ফেলি; ফিডের ইতিহাস মুছে
ফেলি; এবং আপনার লেখা মেসেজ, রিভিউ, উত্তর ও রিপোর্টের লেখা মুছে ফেলি। টাকার রেকর্ড (কমিশন, স্টেটমেন্ট,
লেজার, বিরোধ, রিভিউয়ের তারকা) রাখা হয়, যা তখন আপনার দিকে নয়, "Deleted creator"-এর দিকে
নির্দেশ করে। বিক্রেতা ডিলিট করলে তাঁর লিস্টিংও শেষ হয় এবং পাবলিক পেজ সরানো হয়।
