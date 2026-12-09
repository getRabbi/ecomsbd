"""Words for ``HIRE_UPDATE`` (V6 spec §2.10.10): who and which job, never an amount.

``{who}`` is the other side, ``{job}`` the campaign's or hire's title. Every event in
:data:`app.hires.notify.RECIPIENTS` has both languages (a test checks it).
"""

from __future__ import annotations

__all__ = ["BN", "EN"]

EN: dict[str, tuple[str, str]] = {
    "CAMPAIGN_APPROVED": ("Your campaign is live", "{job} is open for creators."),
    "CAMPAIGN_REJECTED": ("Your campaign needs changes", "{job}: read the reason and fix it."),
    "BID_INVITED": ("{who} invited you", "{job}: read the brief and apply."),
    "BID_RECEIVED": ("New bid from {who}", "For {job}. Open to compare."),
    "BID_COUNTERED": ("{who} offered other terms", "{job}: accept or decline in time."),
    "BID_COUNTER_ACCEPTED": ("{who} accepted your terms", "{job}: you can hire now."),
    "BID_COUNTER_DECLINED": ("{who} declined your terms", "{job}: their own bid still stands."),
    "BID_COUNTER_EXPIRED": ("{who} did not answer your terms", "{job}: their own bid stands."),
    "BID_DECLINED": ("Your bid was not chosen", "{job}. More work is in Opportunities."),
    "BID_CLOSED": ("A campaign you bid on has closed", "{job}. Your bid is no longer open."),
    "HIRE_OFFERED": ("{who} wants to hire you", "{job}: answer within 48 hours."),
    "HIRE_HIRED": ("{who} accepted your bid", "{job}: start when the money is secured."),
    "HIRE_ACCEPTED": ("{who} said yes", "{job}: pay now so the work can start."),
    "HIRE_DECLINED": ("{who} declined your offer", "{job}. You can offer it to someone else."),
    "HIRE_WITHDRAWN": ("{who} took the offer back", "{job}. Nothing was paid."),
    "HIRE_OFFER_EXPIRED": ("An offer ran out", "{job}: nobody answered in time."),
    "HIRE_FUNDING_EXPIRED": ("A hire was not paid in time", "{job} has ended. Nothing is owed."),
    "HIRE_FUNDED": ("The money is secured", "{job} for {who}: you can start."),
    "HIRE_CONFIRMED": ("{who} received the advance", "{job}: the work starts now."),
    "HIRE_ADVANCE_MARKED": ("{who} says the advance was sent", "{job}: check and confirm."),
    "HIRE_ADVANCE_NOT_RECEIVED": ("The advance has not arrived", "{who} is waiting: {job}."),
    "HIRE_RETURN_MARKED": ("{who} says the advance was returned", "{job}: check and confirm."),
    "HIRE_RETURN_NOT_RECEIVED": ("The returned advance has not arrived", "{who} waits: {job}."),
    "HIRE_RETURN_RECEIVED": ("{who} received the returned advance", "{job} is closed."),
    "HIRE_CANCELLED": ("{who} cancelled the hire", "{job}: see what happens with the money."),
    "HIRE_DRAFT_DUE": ("Draft due tomorrow", "{job} for {who}."),
    "HIRE_SOCIAL_EXPIRED": (
        "Connect your {who} account again",
        "The connection ran out, so your views cannot be verified.",
    ),
}

BN: dict[str, tuple[str, str]] = {
    "CAMPAIGN_APPROVED": ("আপনার ক্যাম্পেইন চালু হয়েছে", "{job} ক্রিয়েটরদের জন্য খোলা।"),
    "CAMPAIGN_REJECTED": ("ক্যাম্পেইনে কিছু বদলাতে হবে", "{job}: কারণটি পড়ে ঠিক করুন।"),
    "BID_INVITED": ("{who} আপনাকে আমন্ত্রণ জানিয়েছেন", "{job}: ব্রিফ পড়ে আবেদন করুন।"),
    "BID_RECEIVED": ("{who} বিড করেছেন", "{job}-এর জন্য। খুলে তুলনা করুন।"),
    "BID_COUNTERED": ("{who} অন্য শর্ত দিয়েছেন", "{job}: সময়ের মধ্যে উত্তর দিন।"),
    "BID_COUNTER_ACCEPTED": ("{who} আপনার শর্তে রাজি", "{job}: এখন হায়ার করতে পারেন।"),
    "BID_COUNTER_DECLINED": ("{who} আপনার শর্তে রাজি নন", "{job}: তাঁর আগের বিড বহাল আছে।"),
    "BID_COUNTER_EXPIRED": ("{who} আপনার শর্তের উত্তর দেননি", "{job}: তাঁর আগের বিড বহাল আছে।"),
    "BID_DECLINED": ("আপনার বিড বাছাই হয়নি", "{job}। আরও কাজ আছে Opportunities-এ।"),
    "BID_CLOSED": ("আপনার বিড করা ক্যাম্পেইন বন্ধ হয়েছে", "{job}। বিডটি আর খোলা নেই।"),
    "HIRE_OFFERED": ("{who} আপনাকে হায়ার করতে চান", "{job}: ৪৮ ঘণ্টার মধ্যে উত্তর দিন।"),
    "HIRE_HIRED": ("{who} আপনার বিড নিয়েছেন", "{job}: টাকা নিশ্চিত হলে কাজ শুরু করুন।"),
    "HIRE_ACCEPTED": ("{who} রাজি হয়েছেন", "{job}: কাজ শুরু করতে এখন টাকা দিন।"),
    "HIRE_DECLINED": ("{who} অফারটি নেননি", "{job}। অন্য কাউকে অফার দিতে পারেন।"),
    "HIRE_WITHDRAWN": ("{who} অফার ফিরিয়ে নিয়েছেন", "{job}। কোনো টাকা লেনদেন হয়নি।"),
    "HIRE_OFFER_EXPIRED": ("অফারের সময় শেষ", "{job}: সময়ের মধ্যে উত্তর আসেনি।"),
    "HIRE_FUNDING_EXPIRED": ("সময়মতো টাকা দেওয়া হয়নি", "{job} শেষ হয়েছে। কারও কিছু পাওনা নেই।"),
    "HIRE_FUNDED": ("টাকা নিশ্চিত হয়েছে", "{who}-এর {job}: কাজ শুরু করতে পারেন।"),
    "HIRE_CONFIRMED": ("{who} অগ্রিম পেয়েছেন", "{job}: কাজ শুরু হলো।"),
    "HIRE_ADVANCE_MARKED": ("{who} অগ্রিম পাঠিয়েছেন বলছেন", "{job}: দেখে নিশ্চিত করুন।"),
    "HIRE_ADVANCE_NOT_RECEIVED": ("অগ্রিম এখনো পৌঁছায়নি", "{who} অপেক্ষায় আছেন: {job}।"),
    "HIRE_RETURN_MARKED": ("{who} অগ্রিম ফেরত দিয়েছেন বলছেন", "{job}: দেখে নিশ্চিত করুন।"),
    "HIRE_RETURN_NOT_RECEIVED": ("ফেরতের টাকা পৌঁছায়নি", "{who} অপেক্ষায় আছেন: {job}।"),
    "HIRE_RETURN_RECEIVED": ("{who} ফেরতের টাকা পেয়েছেন", "{job} শেষ হলো।"),
    "HIRE_CANCELLED": ("{who} হায়ার বাতিল করেছেন", "{job}: টাকার কী হবে দেখে নিন।"),
    "HIRE_DRAFT_DUE": ("কাল ড্রাফট দেওয়ার শেষ দিন", "{who}-এর {job}।"),
    "HIRE_SOCIAL_EXPIRED": (
        "আপনার {who} অ্যাকাউন্ট আবার যুক্ত করুন",
        "সংযোগের মেয়াদ শেষ, তাই ভিউ যাচাই করা যাচ্ছে না।",
    ),
}
