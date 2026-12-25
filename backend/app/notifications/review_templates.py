"""Words of the review notices, for deals and hires alike (``app.reviews.notify``).

``{who}`` is the other side, ``{job}`` the deal's or hire's title, ``{days}`` what is left
of the window. Never the stars, never a word of the review.
"""

from __future__ import annotations

__all__ = ["BN", "EN", "HIRE_SETTLED"]

EN: dict[str, tuple[str, str]] = {
    "REVIEW_OPEN": (
        "How was it working with {who}?",
        "{job}: give stars. It takes one minute.",
    ),
    "REVIEW_DAY3": (
        "How was it working with {who}?",
        "{job}: give stars. It takes one minute.",
    ),
    "REVIEW_LAST": (
        "{days} days left to review {who}",
        "{job}: give stars. It takes one minute.",
    ),
    "REVIEW_WRITTEN": (
        "{who} reviewed your work together",
        "{job}: write yours to read it; the window is 14 days.",
    ),
    "REVIEWS_IN": ("Both reviews are in", "{job}: you can read them now."),
    "REVIEW_SHOWN": ("You have a new review: {job}", "Open it to read it. You can reply once."),
    "REVIEW_REPLY": ("{who} replied to your review", "{job}: open it to read the reply."),
}

BN: dict[str, tuple[str, str]] = {
    "REVIEW_OPEN": (
        "{who}-এর সঙ্গে কাজ কেমন হলো?",
        "{job}: তারা দিয়ে জানান। এক মিনিট লাগবে।",
    ),
    "REVIEW_DAY3": (
        "{who}-এর সঙ্গে কাজ কেমন হলো?",
        "{job}: তারা দিয়ে জানান। এক মিনিট লাগবে।",
    ),
    "REVIEW_LAST": (
        "{who}-কে রিভিউ দেওয়ার আর {days} দিন বাকি",
        "{job}: তারা দিয়ে জানান। এক মিনিট লাগবে।",
    ),
    "REVIEW_WRITTEN": (
        "{who} আপনাদের কাজের রিভিউ দিয়েছেন",
        "{job}: আপনারটি লিখলে পড়তে পারবেন; সময় ১৪ দিন।",
    ),
    "REVIEWS_IN": ("দুই পক্ষই রিভিউ দিয়েছেন", "{job}: এখন পড়তে পারবেন।"),
    "REVIEW_SHOWN": ("আপনি নতুন রিভিউ পেয়েছেন: {job}", "খুলে পড়ুন। একবার উত্তর দিতে পারবেন।"),
    "REVIEW_REPLY": ("{who} আপনার রিভিউর উত্তর দিয়েছেন", "{job}: খুলে উত্তরটি পড়ুন।"),
}

#: The settled notice of a hire while reviews are on: it is also the first request.
HIRE_SETTLED = {
    "en": "{job}: see what was paid, then rate {who}.",
    "bn": "{job}: কত দেওয়া হলো দেখুন, তারপর {who}-কে রেটিং দিন।",
}
