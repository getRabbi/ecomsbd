"""Error taxonomy.

Master spec section 46: the API returns a stable machine code, a Bangla user
message, a retryable flag and a reference id::

    {
      "code": "COURIER_PROVIDER_UNAVAILABLE",
      "message_bn": "...",
      "retryable": true,
      "reference_id": "..."
    }

Two rules shape this module:

*   ``retryable`` is part of the contract because the mobile client uses it to
    decide whether a retry is safe. Anything that could duplicate external work
    or money is ``retryable=False`` even when the underlying cause is transient
    (master spec sections 62.7 and 126).
*   A cross-tenant reference is reported to the client as a plain 404. Returning
    403 would confirm that another tenant's record exists.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

__all__ = [
    "AppError",
    "AuthenticationError",
    "BillingVerificationError",
    "ConflictError",
    "EntitlementRequiredError",
    "ErrorCode",
    "ErrorResponse",
    "ForbiddenError",
    "IdempotencyConflictError",
    "NotFoundError",
    "RateLimitedError",
    "ServiceUnavailableError",
    "TenantIsolationError",
    "ValidationError",
    "WebhookSignatureError",
]


class ErrorCode(StrEnum):
    """Stable machine codes. Values are part of the public API contract.

    Never rename a member: the mobile client branches on these strings and an
    older app build must keep working against a newer server (section 110).
    """

    # --- generic -----------------------------------------------------------
    VALIDATION_ERROR = "VALIDATION_ERROR"
    NOT_FOUND = "NOT_FOUND"
    CONFLICT = "CONFLICT"
    RATE_LIMITED = "RATE_LIMITED"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
    UNSUPPORTED_APP_VERSION = "UNSUPPORTED_APP_VERSION"
    FEATURE_DISABLED = "FEATURE_DISABLED"

    # --- auth / session ----------------------------------------------------
    UNAUTHENTICATED = "UNAUTHENTICATED"
    INVALID_TOKEN = "INVALID_TOKEN"
    TOKEN_EXPIRED = "TOKEN_EXPIRED"
    SESSION_REVOKED = "SESSION_REVOKED"
    FORBIDDEN = "FORBIDDEN"

    # --- otp ---------------------------------------------------------------
    OTP_INVALID = "OTP_INVALID"
    OTP_EXPIRED = "OTP_EXPIRED"
    OTP_MAX_ATTEMPTS = "OTP_MAX_ATTEMPTS"
    OTP_RATE_LIMITED = "OTP_RATE_LIMITED"
    OTP_RESEND_TOO_SOON = "OTP_RESEND_TOO_SOON"
    OTP_DELIVERY_FAILED = "OTP_DELIVERY_FAILED"

    # --- phone / identity --------------------------------------------------
    INVALID_PHONE_NUMBER = "INVALID_PHONE_NUMBER"
    AMBIGUOUS_PHONE_NUMBER = "AMBIGUOUS_PHONE_NUMBER"
    #: Email or password was wrong. Deliberately one code for both, so the
    #: response cannot be used to discover which addresses have accounts.
    INVALID_CREDENTIALS = "INVALID_CREDENTIALS"
    EMAIL_ALREADY_REGISTERED = "EMAIL_ALREADY_REGISTERED"
    EMAIL_NOT_VERIFIED = "EMAIL_NOT_VERIFIED"
    IDENTITY_LINK_REFUSED = "IDENTITY_LINK_REFUSED"

    # --- money / external safety -------------------------------------------
    IDEMPOTENCY_KEY_CONFLICT = "IDEMPOTENCY_KEY_CONFLICT"
    ENTITLEMENT_REQUIRED = "ENTITLEMENT_REQUIRED"

    # --- inventory (V2.2) --------------------------------------------------
    #: A sale or a decrease would take stock below zero. Never clamped: the
    #: seller is told how many are available instead.
    INSUFFICIENT_STOCK = "INSUFFICIENT_STOCK"

    # --- billing (phase F) -------------------------------------------------
    BILLING_VERIFICATION_FAILED = "BILLING_VERIFICATION_FAILED"
    WEBHOOK_SIGNATURE_INVALID = "WEBHOOK_SIGNATURE_INVALID"

    # --- reserved for later phases -----------------------------------------
    # Declared now so the client contract and Bangla copy are stable before the
    # matching behaviour ships. Master spec section 46.
    BOOKING_AMBIGUOUS = "BOOKING_AMBIGUOUS"
    COURIER_PROVIDER_UNAVAILABLE = "COURIER_PROVIDER_UNAVAILABLE"
    INVALID_COURIER_CREDENTIALS = "INVALID_COURIER_CREDENTIALS"
    #: The courier refused to create a parcel with credentials that still pass
    #: its safe read (Steadfast ``get_balance``): the key works, the account may
    #: not create orders through the API. Not a credentials failure, so the
    #: account is not sent to reconnect (launch run 18).
    COURIER_CREATE_REFUSED = "COURIER_CREATE_REFUSED"
    #: A create was refused for credentials and the one safe re-check got no
    #: answer (timeout, 5xx, network). Nothing says the key is wrong, so the
    #: account is neither marked bad nor sent to reconnect. Retryable.
    COURIER_CHECK_UNAVAILABLE = "COURIER_CHECK_UNAVAILABLE"
    ADDRESS_REJECTED = "ADDRESS_REJECTED"
    ORDER_NOT_BOOKABLE = "ORDER_NOT_BOOKABLE"
    #: The provider answered with something that is not its documented shape —
    #: an HTML error page, a truncated body, JSON of the wrong type. Distinct
    #: from "unavailable" because the request probably *did* arrive.
    PROVIDER_PROTOCOL_ERROR = "PROVIDER_PROTOCOL_ERROR"
    #: A provider failure that matched no other classification. Deliberately
    #: not folded into INTERNAL_ERROR: the fault is theirs, and support needs
    #: to be able to count these separately.
    UNKNOWN_PROVIDER_ERROR = "UNKNOWN_PROVIDER_ERROR"
    #: A return was already requested for this parcel. Blocking the second tap
    #: is ecomsbd's own guarantee — Steadfast documents no idempotency.
    RETURN_ALREADY_REQUESTED = "RETURN_ALREADY_REQUESTED"
    #: The courier account's credentials were rejected repeatedly and the
    #: account needs a person to reconnect it. Separate from
    #: INVALID_COURIER_CREDENTIALS, which is one rejected attempt.
    COURIER_ACCOUNT_NEEDS_RECONNECT = "COURIER_ACCOUNT_NEEDS_RECONNECT"
    RISK_PROVIDER_UNAVAILABLE = "RISK_PROVIDER_UNAVAILABLE"
    #: V4 WP3.1: no manifest (no verified contract) for this voice provider.
    VOICE_PROVIDER_UNKNOWN = "VOICE_PROVIDER_UNKNOWN"
    #: V4 WP3.1: the voice provider cannot be turned on yet (manifest, credentials
    #: or callback secret missing).
    VOICE_PROVIDER_NOT_READY = "VOICE_PROVIDER_NOT_READY"
    #: V4 WP7.1: no manifest (no verified contract) for this SMS provider.
    SMS_PROVIDER_UNKNOWN = "SMS_PROVIDER_UNKNOWN"
    #: V4 WP7.1: the SMS provider cannot be turned on yet (credentials missing).
    SMS_PROVIDER_NOT_READY = "SMS_PROVIDER_NOT_READY"
    #: V4 WP3.3: the recording is not a WAV/MP3 we can use (size, length, format).
    VOICE_AUDIO_INVALID = "VOICE_AUDIO_INVALID"
    #: V4 WP3.3: an intro can be turned on only after a seller played it.
    VOICE_INTRO_NOT_PREVIEWED = "VOICE_INTRO_NOT_PREVIEWED"
    #: V4 WP3.3: the intro speaks a shop name the shop no longer has.
    VOICE_INTRO_OUTDATED = "VOICE_INTRO_OUTDATED"
    #: V4 WP3.3: no TTS provider; the ecomsbd team records the intro.
    TTS_PROVIDER_REQUIRED = "TTS_PROVIDER_REQUIRED"
    #: V4 WP3.3: recordings need R2, which this deployment has not configured.
    AUDIO_STORAGE_NOT_CONFIGURED = "AUDIO_STORAGE_NOT_CONFIGURED"
    #: V4 WP3.4: a call pack can only be granted against an approved payment of
    #: the shop that no other pack used.
    VOICE_PACK_PAYMENT_INVALID = "VOICE_PACK_PAYMENT_INVALID"
    PAYOUT_IMPORT_INVALID = "PAYOUT_IMPORT_INVALID"
    RECONCILIATION_MISMATCH = "RECONCILIATION_MISMATCH"
    SYNC_CONFLICT = "SYNC_CONFLICT"

    # --- V5 Creator Marketplace (MARKET_* / DISCOVERY_*) --------------------
    #: The active workspace is the wrong kind for this route: a creator
    #: workspace (or the platform row) on a seller-only router (ADR 0006).
    MARKET_WRONG_WORKSPACE = "MARKET_WRONG_WORKSPACE"
    #: The shop's ``market_enabled`` flag is off (WP-M0.5).
    MARKET_DISABLED = "MARKET_DISABLED"
    #: The listing is paused, ended or its seller is overdue: no new contract.
    MARKET_LISTING_NOT_ACTIVE = "MARKET_LISTING_NOT_ACTIVE"
    #: A shop and a creator workspace with a shared owner cannot contract (M16).
    MARKET_SELF_DEAL = "MARKET_SELF_DEAL"
    #: ``POST /v1/creators``: the user already owns a creator workspace.
    MARKET_CREATOR_EXISTS = "MARKET_CREATOR_EXISTS"
    #: The creator does not meet the deal's level or district rule (WP-M2.1).
    MARKET_NOT_ELIGIBLE = "MARKET_NOT_ELIGIBLE"
    #: The deal has no room for another creator (``max_creators`` or the
    #: seller's plan).
    MARKET_DEAL_FULL = "MARKET_DEAL_FULL"
    #: The creator already has an active or paused contract on this deal.
    MARKET_CONTRACT_EXISTS = "MARKET_CONTRACT_EXISTS"
    #: The offer was already accepted, declined, countered or replaced.
    MARKET_OFFER_CLOSED = "MARKET_OFFER_CLOSED"
    #: WP-M4.1: a market journal entry did not balance (a bug; never posted).
    MARKET_LEDGER_UNBALANCED = "MARKET_LEDGER_UNBALANCED"
    #: WP-M4.1: a ledger business key was posted before with other lines.
    MARKET_LEDGER_KEY_REUSED = "MARKET_LEDGER_KEY_REUSED"
    #: WP-M4.2: the statement or fee invoice is not in a state for this action.
    MARKET_STATEMENT_STATE = "MARKET_STATEMENT_STATE"
    #: WP-M4.3: ESCROW is off or no payment rail is configured.
    MARKET_RAIL_UNAVAILABLE = "MARKET_RAIL_UNAVAILABLE"
    #: WP-M4.3: a withdrawal below ``MARKET_MIN_PAYOUT_PAISA``.
    MARKET_PAYOUT_BELOW_MINIMUM = "MARKET_PAYOUT_BELOW_MINIMUM"
    #: WP-M4.3: more than the available balance (or wallet).
    MARKET_INSUFFICIENT_BALANCE = "MARKET_INSUFFICIENT_BALANCE"
    #: WP-M4.3: the rail needs the creator's KYC before a payout.
    MARKET_KYC_REQUIRED = "MARKET_KYC_REQUIRED"
    #: WP-M4.3/M4.5: set where you receive money first.
    MARKET_RECEIVE_METHOD_REQUIRED = "MARKET_RECEIVE_METHOD_REQUIRED"
    #: The last withdrawal was less than N days ago (``details.next_payout_at``).
    MARKET_PAYOUT_COOLDOWN = "MARKET_PAYOUT_COOLDOWN"
    #: The payout method was changed lately (``details.ready_at``).
    MARKET_PAYOUT_METHOD_WAIT = "MARKET_PAYOUT_METHOD_WAIT"
    #: WP-M4.4: 3 disputes opened in 30 days without a support override.
    MARKET_DISPUTE_LIMIT = "MARKET_DISPUTE_LIMIT"
    #: WP-M6.1: a contract can be reviewed once it ended, or 14 days after its
    #: first released / settled commission.
    MARKET_REVIEW_NOT_YET = "MARKET_REVIEW_NOT_YET"
    #: WP-M6.1: this side already reviewed the contract (a review is final).
    MARKET_REVIEW_EXISTS = "MARKET_REVIEW_EXISTS"
    #: WP-M6.1: the other side's review was revealed after 14 days; the
    #: double-blind window is closed.
    MARKET_REVIEW_CLOSED = "MARKET_REVIEW_CLOSED"
    #: Only the reviewed side answers or reports a review, not the one who wrote it.
    MARKET_REVIEW_NOT_ABOUT_YOU = "MARKET_REVIEW_NOT_ABOUT_YOU"
    #: One reply per review, and it is final.
    MARKET_REVIEW_REPLY_EXISTS = "MARKET_REVIEW_REPLY_EXISTS"
    #: 30 days after the review was shown, or once staff removed it.
    MARKET_REVIEW_REPLY_CLOSED = "MARKET_REVIEW_REPLY_CLOSED"
    #: One report per review.
    MARKET_REVIEW_REPORTED = "MARKET_REVIEW_REPORTED"
    #: Marketplace V2: as many Today cards as one workspace may show at once.
    MARKET_TODAY_LIMIT = "MARKET_TODAY_LIMIT"
    #: The discovery engine cannot answer right now; safe to retry.
    DISCOVERY_UNAVAILABLE = "DISCOVERY_UNAVAILABLE"
    #: V6: Hires are off for this workspace (``hire_enabled``).
    HIRE_DISABLED = "HIRE_DISABLED"
    #: V6: The hire, bid or campaign is not in a state that allows this step.
    HIRE_INVALID_STATE = "HIRE_INVALID_STATE"
    #: V6: CPM needs API-verified views on this platform and format (spec H3).
    HIRE_CPM_NOT_ALLOWED = "HIRE_CPM_NOT_ALLOWED"
    #: V6: The platform adapter is off, not approved yet, or its API is down; safe to retry.
    SOCIAL_PLATFORM_UNAVAILABLE = "SOCIAL_PLATFORM_UNAVAILABLE"
    #: V6: Today's platform API budget is used up; readings continue tomorrow.
    SOCIAL_QUOTA_EXHAUSTED = "SOCIAL_QUOTA_EXHAUSTED"
    #: V6: The link is not a video or channel link this platform's adapter reads.
    SOCIAL_URL_UNSUPPORTED = "SOCIAL_URL_UNSUPPORTED"
    #: V6: The ownership code was not found where the creator said it would be.
    SOCIAL_OWNERSHIP_UNPROVEN = "SOCIAL_OWNERSHIP_UNPROVEN"
    #: V6: Another creator workspace has already proven this channel.
    SOCIAL_CHANNEL_CLAIMED = "SOCIAL_CHANNEL_CLAIMED"


#: code -> (http status, Bangla message, English message, retryable)
_CATALOG: dict[ErrorCode, tuple[int, str, str, bool]] = {
    ErrorCode.VALIDATION_ERROR: (
        422,
        "দেওয়া তথ্যে সমস্যা আছে। দয়া করে যাচাই করে আবার চেষ্টা করুন।",
        "Some of the submitted values are not valid.",
        False,
    ),
    ErrorCode.NOT_FOUND: (
        404,
        "এই তথ্যটি পাওয়া যায়নি।",
        "The requested resource was not found.",
        False,
    ),
    ErrorCode.CONFLICT: (
        409,
        "এই কাজটি এখনকার অবস্থার সাথে মিলছে না। স্ক্রিন রিফ্রেশ করে দেখুন।",
        "The request conflicts with the current state.",
        False,
    ),
    ErrorCode.RATE_LIMITED: (
        429,
        "অনেক বেশি চেষ্টা হয়েছে। একটু পরে আবার চেষ্টা করুন।",
        "Too many requests. Please try again shortly.",
        True,
    ),
    ErrorCode.INTERNAL_ERROR: (
        500,
        "আমাদের সার্ভারে একটি সমস্যা হয়েছে। আমরা বিষয়টি দেখছি।",
        "An unexpected server error occurred.",
        True,
    ),
    ErrorCode.SERVICE_UNAVAILABLE: (
        503,
        "সার্ভিসটি এখন সাময়িকভাবে পাওয়া যাচ্ছে না। একটু পরে চেষ্টা করুন।",
        "The service is temporarily unavailable.",
        True,
    ),
    ErrorCode.UNSUPPORTED_APP_VERSION: (
        426,
        "অ্যাপটি আপডেট করা প্রয়োজন।",
        "This app version is no longer supported. Please update.",
        False,
    ),
    ErrorCode.FEATURE_DISABLED: (
        403,
        "এই ফিচারটি এখন বন্ধ আছে।",
        "This feature is currently disabled.",
        False,
    ),
    ErrorCode.UNAUTHENTICATED: (
        401,
        "আবার লগইন করুন।",
        "Authentication is required.",
        False,
    ),
    ErrorCode.INVALID_TOKEN: (
        401,
        "সেশনটি আর ব্যবহারযোগ্য নয়। আবার লগইন করুন।",
        "The provided token is not valid.",
        False,
    ),
    ErrorCode.TOKEN_EXPIRED: (
        401,
        "সেশনের সময় শেষ হয়েছে। আবার লগইন করুন।",
        "The token has expired.",
        False,
    ),
    ErrorCode.SESSION_REVOKED: (
        401,
        "এই ডিভাইসের সেশন বাতিল করা হয়েছে। আবার লগইন করুন।",
        "This session has been revoked.",
        False,
    ),
    ErrorCode.FORBIDDEN: (
        403,
        "এই কাজটি করার অনুমতি আপনার নেই।",
        "You do not have permission to perform this action.",
        False,
    ),
    ErrorCode.OTP_INVALID: (
        400,
        "কোডটি ঠিক নয়। আবার দেখুন।",
        "The verification code is incorrect.",
        False,
    ),
    ErrorCode.INVALID_CREDENTIALS: (
        401,
        "ইমেইল বা পাসওয়ার্ড ঠিক নয়।",
        "That email and password do not match an account.",
        False,
    ),
    ErrorCode.EMAIL_ALREADY_REGISTERED: (
        409,
        "এই ইমেইলে ইতিমধ্যে একটি অ্যাকাউন্ট আছে।",
        "An account already exists for this email. Sign in instead.",
        False,
    ),
    ErrorCode.EMAIL_NOT_VERIFIED: (
        403,
        "আগে আপনার ইমেইল যাচাই করুন।",
        "Verify your email address first.",
        False,
    ),
    ErrorCode.IDENTITY_LINK_REFUSED: (
        409,
        "এই সাইন-ইন পদ্ধতি অন্য অ্যাকাউন্টের সাথে যুক্ত।",
        "That sign-in method belongs to a different account.",
        False,
    ),
    ErrorCode.OTP_EXPIRED: (
        400,
        "কোডের মেয়াদ শেষ। নতুন কোড নিন।",
        "The verification code has expired.",
        False,
    ),
    ErrorCode.OTP_MAX_ATTEMPTS: (
        429,
        "অনেকবার ভুল কোড দেওয়া হয়েছে। নতুন কোড নিন।",
        "Too many incorrect attempts. Request a new code.",
        False,
    ),
    ErrorCode.OTP_RATE_LIMITED: (
        429,
        "অনেকবার কোড চাওয়া হয়েছে। কিছুক্ষণ পরে আবার চেষ্টা করুন।",
        "Too many verification codes requested. Try again later.",
        True,
    ),
    ErrorCode.OTP_RESEND_TOO_SOON: (
        429,
        "একটু অপেক্ষা করুন, তারপর আবার কোড চান।",
        "Please wait before requesting another code.",
        True,
    ),
    ErrorCode.OTP_DELIVERY_FAILED: (
        502,
        "কোড পাঠানো যায়নি। একটু পরে আবার চেষ্টা করুন।",
        "The verification code could not be delivered.",
        True,
    ),
    ErrorCode.INVALID_PHONE_NUMBER: (
        422,
        "বাংলাদেশি মোবাইল নম্বরটি সঠিক নয়। যেমন: 01712345678",
        "Not a valid Bangladeshi mobile number.",
        False,
    ),
    ErrorCode.AMBIGUOUS_PHONE_NUMBER: (
        422,
        "একাধিক নম্বর পাওয়া গেছে। কোনটি ব্যবহার করবেন তা বেছে নিন।",
        "Multiple phone numbers were found; an explicit choice is required.",
        False,
    ),
    ErrorCode.IDEMPOTENCY_KEY_CONFLICT: (
        409,
        "একই রিকোয়েস্ট আলাদা তথ্য নিয়ে আবার পাঠানো হয়েছে।",
        "This idempotency key was already used with a different request body.",
        False,
    ),
    ErrorCode.INSUFFICIENT_STOCK: (
        409,
        "পর্যাপ্ত স্টক নেই।",
        "There is not enough stock for this.",
        False,
    ),
    ErrorCode.ENTITLEMENT_REQUIRED: (
        402,
        "এই ফিচারটি আপনার বর্তমান প্ল্যানে নেই।",
        "Your current plan does not include this feature.",
        False,
    ),
    ErrorCode.BILLING_VERIFICATION_FAILED: (
        402,
        "পেমেন্টটি যাচাই করা যায়নি। টাকা কেটে থাকলে চিন্তা করবেন না—সাপোর্টে জানান।",
        "The purchase could not be verified with the billing provider.",
        False,
    ),
    ErrorCode.WEBHOOK_SIGNATURE_INVALID: (
        401,
        "অনুরোধটি যাচাই করা যায়নি।",
        "The webhook signature could not be verified.",
        False,
    ),
    # Reserved-for-later codes still get final copy so the client can ship it.
    ErrorCode.BOOKING_AMBIGUOUS: (
        409,
        "কুরিয়ার বুকিং নিশ্চিত করা যায়নি। আবার বুক করবেন না—আমরা আগের চেষ্টাটি যাচাই করছি।",
        "The booking outcome is unconfirmed. Do not rebook; the attempt is being verified.",
        False,
    ),
    ErrorCode.COURIER_PROVIDER_UNAVAILABLE: (
        503,
        "কুরিয়ার সার্ভার এখন সাড়া দিচ্ছে না। অর্ডারটি আবার বুক করবেন না—আমরা আগে আগের চেষ্টা যাচাই করছি।",
        "The courier provider is not responding.",
        False,
    ),
    ErrorCode.INVALID_COURIER_CREDENTIALS: (
        400,
        "কুরিয়ার অ্যাকাউন্টের তথ্য ঠিক নয়। আবার সংযুক্ত করুন।",
        "The courier credentials were rejected by the provider.",
        False,
    ),
    ErrorCode.COURIER_CREATE_REFUSED: (
        422,
        "কুরিয়ার আপনার API key গ্রহণ করে, কিন্তু এই অ্যাকাউন্টে পার্সেল তৈরি করতে দেয়নি।",
        "The courier accepts the API key but refused to create the parcel for this account.",
        False,
    ),
    ErrorCode.COURIER_CHECK_UNAVAILABLE: (
        503,
        "কুরিয়ার এখন উত্তর দিচ্ছে না। কিছুক্ষণ পর আবার বুক করুন। কিছু বুক হয়নি।",
        "The courier is not answering right now. Book again in a little while. Nothing was booked.",
        True,
    ),
    ErrorCode.ADDRESS_REJECTED: (
        422,
        "ঠিকানাটি কুরিয়ার গ্রহণ করেনি। আরও পরিষ্কার ঠিকানা দিন।",
        "The provider rejected the delivery address.",
        False,
    ),
    ErrorCode.ORDER_NOT_BOOKABLE: (
        409,
        "এই অর্ডারটি এখন বুক করা যাবে না।",
        "This order cannot be booked in its current state.",
        False,
    ),
    ErrorCode.PROVIDER_PROTOCOL_ERROR: (
        502,
        "কুরিয়ার সার্ভার অপ্রত্যাশিত উত্তর দিয়েছে। আবার বুক করবেন না—আমরা যাচাই করছি।",
        "The provider returned a response that does not match its documented shape.",
        False,
    ),
    ErrorCode.UNKNOWN_PROVIDER_ERROR: (
        502,
        "কুরিয়ার সার্ভারে অজানা সমস্যা হয়েছে। আবার বুক করবেন না—আমরা যাচাই করছি।",
        "The provider failed in a way we could not classify.",
        False,
    ),
    ErrorCode.RETURN_ALREADY_REQUESTED: (
        409,
        "এই পার্সেলের জন্য রিটার্ন রিকোয়েস্ট আগেই পাঠানো হয়েছে।",
        "A return has already been requested for this parcel.",
        False,
    ),
    ErrorCode.COURIER_ACCOUNT_NEEDS_RECONNECT: (
        409,
        "কুরিয়ার অ্যাকাউন্টটি আবার সংযুক্ত করতে হবে। সেটিংস থেকে API Key ও Secret Key দিন।",
        "This courier account needs to be reconnected before it can be used.",
        False,
    ),
    ErrorCode.RISK_PROVIDER_UNAVAILABLE: (
        503,
        "ঝুঁকি যাচাইয়ের তথ্য এখন পাওয়া যাচ্ছে না।",
        "The risk data source is unavailable.",
        True,
    ),
    ErrorCode.VOICE_PROVIDER_UNKNOWN: (
        404,
        "এই ভয়েস প্রোভাইডারের যাচাই করা চুক্তি নেই।",
        "This voice provider has no verified contract.",
        False,
    ),
    ErrorCode.VOICE_PROVIDER_NOT_READY: (
        409,
        "ভয়েস প্রোভাইডার এখনো চালু করা যাবে না। তথ্য সম্পূর্ণ করুন।",
        "This voice provider cannot be turned on yet.",
        False,
    ),
    ErrorCode.SMS_PROVIDER_UNKNOWN: (
        404,
        "এই SMS প্রোভাইডারের যাচাই করা চুক্তি নেই।",
        "This SMS provider has no verified contract.",
        False,
    ),
    ErrorCode.SMS_PROVIDER_NOT_READY: (
        409,
        "SMS প্রোভাইডার এখনো চালু করা যাবে না। তথ্য সম্পূর্ণ করুন।",
        "This SMS provider cannot be turned on yet.",
        False,
    ),
    ErrorCode.VOICE_AUDIO_INVALID: (
        422,
        "অডিও ফাইলটি ব্যবহার করা যাবে না। ২ MB-এর ছোট WAV বা MP3 দিন।",
        "This recording cannot be used. Send a WAV or MP3 under 2 MB.",
        False,
    ),
    ErrorCode.VOICE_INTRO_NOT_PREVIEWED: (
        409,
        "চালু করার আগে কলের ভূমিকাটি একবার শুনে নিন।",
        "Listen to the call intro once before turning it on.",
        False,
    ),
    ErrorCode.VOICE_INTRO_OUTDATED: (
        409,
        "এই রেকর্ডিংয়ে দোকানের পুরনো নাম আছে। নতুন রেকর্ডিং লাগবে।",
        "This recording speaks the shop's old name. A new one is needed.",
        False,
    ),
    ErrorCode.TTS_PROVIDER_REQUIRED: (
        409,
        "স্বয়ংক্রিয় ভয়েস এখনো চালু নেই। ecomsbd টিম আপনার রেকর্ডিং তৈরি করে দেবে।",
        "Automatic voice is not available yet. The ecomsbd team records your intro.",
        False,
    ),
    ErrorCode.AUDIO_STORAGE_NOT_CONFIGURED: (
        503,
        "রেকর্ডিং রাখার জায়গা এখনো চালু হয়নি।",
        "Recording storage is not configured.",
        False,
    ),
    ErrorCode.VOICE_PACK_PAYMENT_INVALID: (
        409,
        "এই পেমেন্টে কল প্যাক দেওয়া যাবে না।",
        "A call pack cannot be granted for this payment.",
        False,
    ),
    ErrorCode.PAYOUT_IMPORT_INVALID: (
        422,
        "পেআউট ফাইলটি পড়া যায়নি। ফরম্যাট যাচাই করুন।",
        "The payout statement could not be parsed.",
        False,
    ),
    ErrorCode.RECONCILIATION_MISMATCH: (
        409,
        "হিসাব মিলছে না। ম্যানুয়াল রিভিউ প্রয়োজন।",
        "The reconciliation amounts do not match.",
        False,
    ),
    ErrorCode.SYNC_CONFLICT: (
        409,
        "এই তথ্যটি অন্য জায়গা থেকেও বদলানো হয়েছে।",
        "This record changed on the server since your device last synced.",
        False,
    ),
    ErrorCode.MARKET_WRONG_WORKSPACE: (
        403,
        "এই কাজটি এই ওয়ার্কস্পেস থেকে করা যাবে না। শপে সুইচ করে আবার চেষ্টা করুন।",
        "This action is not available in this workspace. Switch to a shop and try again.",
        False,
    ),
    ErrorCode.MARKET_DISABLED: (
        403,
        "এই শপে ক্রিয়েটর মার্কেটপ্লেস এখনো চালু হয়নি।",
        "The creator marketplace is not on for this shop.",
        False,
    ),
    ErrorCode.MARKET_LISTING_NOT_ACTIVE: (
        409,
        "এই ডিলটি এখন চালু নেই, তাই নতুন চুক্তি করা যাবে না।",
        "This deal is not active, so no new contract can start.",
        False,
    ),
    ErrorCode.MARKET_SELF_DEAL: (
        409,
        "নিজের শপের সাথে নিজের ক্রিয়েটর অ্যাকাউন্টের চুক্তি করা যায় না।",
        "A shop and a creator workspace with the same owner cannot make a deal.",
        False,
    ),
    ErrorCode.MARKET_CREATOR_EXISTS: (
        409,
        "আপনার আগে থেকেই একটি ক্রিয়েটর অ্যাকাউন্ট আছে।",
        "You already have a creator workspace.",
        False,
    ),
    ErrorCode.MARKET_NOT_ELIGIBLE: (
        403,
        "এই ডিলের শর্ত (লেভেল বা জেলা) এখনো আপনার সাথে মেলে না।",
        "You do not meet this deal's level or district rule yet.",
        False,
    ),
    ErrorCode.MARKET_DEAL_FULL: (
        409,
        "এই ডিলে এখন আর নতুন ক্রিয়েটর নেওয়া যাচ্ছে না।",
        "This deal has no room for another creator right now.",
        False,
    ),
    ErrorCode.MARKET_CONTRACT_EXISTS: (
        409,
        "এই ডিলে আপনার একটি চুক্তি আগে থেকেই আছে।",
        "There is already a contract for this deal.",
        False,
    ),
    ErrorCode.MARKET_OFFER_CLOSED: (
        409,
        "এই অফারটি আর খোলা নেই।",
        "This offer is no longer open.",
        False,
    ),
    ErrorCode.MARKET_LEDGER_UNBALANCED: (
        500,
        "হিসাবে একটি সমস্যা হয়েছে। আমাদের টিমকে জানানো হয়েছে।",
        "A bookkeeping problem stopped this. Our team has been told.",
        False,
    ),
    ErrorCode.MARKET_LEDGER_KEY_REUSED: (
        409,
        "এই লেনদেনটি আগে অন্যভাবে লেখা হয়েছে।",
        "This transaction was already recorded differently.",
        False,
    ),
    ErrorCode.MARKET_STATEMENT_STATE: (
        409,
        "এই স্টেটমেন্টে এখন এই কাজটি করা যাবে না।",
        "This statement is not in a state for that right now.",
        False,
    ),
    ErrorCode.MARKET_RAIL_UNAVAILABLE: (
        503,
        "ওয়ালেট পেমেন্ট এখনো চালু হয়নি।",
        "Wallet payments are not available yet.",
        False,
    ),
    ErrorCode.MARKET_PAYOUT_BELOW_MINIMUM: (
        422,
        "উত্তোলনের জন্য সর্বনিম্ন টাকার চেয়ে কম।",
        "This is below the minimum withdrawal.",
        False,
    ),
    ErrorCode.MARKET_INSUFFICIENT_BALANCE: (
        409,
        "ব্যালেন্সে এত টাকা নেই।",
        "The balance is not enough for this.",
        False,
    ),
    ErrorCode.MARKET_KYC_REQUIRED: (
        409,
        "টাকা তোলার আগে পরিচয় যাচাই (KYC) শেষ করুন।",
        "Finish identity verification (KYC) before withdrawing.",
        False,
    ),
    ErrorCode.MARKET_RECEIVE_METHOD_REQUIRED: (
        409,
        "আগে টাকা নেওয়ার নম্বর বা অ্যাকাউন্ট দিন।",
        "Add where you receive money first.",
        False,
    ),
    ErrorCode.MARKET_PAYOUT_COOLDOWN: (
        409,
        "শেষবার টাকা তোলার পর এখনো নির্দিষ্ট দিন পার হয়নি।",
        "It is too soon after your last withdrawal.",
        False,
    ),
    ErrorCode.MARKET_PAYOUT_METHOD_WAIT: (
        409,
        "নতুন নম্বর বা অ্যাকাউন্ট এখনো ব্যবহার করা যাবে না। একটু পরে চেষ্টা করুন।",
        "Your new number or account cannot be used yet. Try again later.",
        False,
    ),
    ErrorCode.MARKET_DISPUTE_LIMIT: (
        429,
        "৩০ দিনে ৩টির বেশি অভিযোগ করা যায় না। দরকার হলে সাপোর্টে যোগাযোগ করুন।",
        "You can open at most 3 disputes in 30 days. Contact support if you need more.",
        False,
    ),
    ErrorCode.MARKET_REVIEW_NOT_YET: (
        409,
        "ডিল শেষ হলে, বা প্রথম কমিশন রিলিজের ১৪ দিন পর রিভিউ দেওয়া যাবে।",
        "You can review this deal once it ends, or 14 days after its first released commission.",
        False,
    ),
    ErrorCode.MARKET_REVIEW_EXISTS: (
        409,
        "এই ডিলের রিভিউ আপনি আগেই দিয়েছেন।",
        "You already reviewed this deal.",
        False,
    ),
    ErrorCode.MARKET_REVIEW_CLOSED: (
        409,
        "রিভিউর সময় শেষ: অন্য পক্ষের রিভিউ ১৪ দিন পর প্রকাশ হয়ে গেছে।",
        "The review window closed: the other side's review was published after 14 days.",
        False,
    ),
    ErrorCode.MARKET_REVIEW_NOT_ABOUT_YOU: (
        403,
        "যাঁকে নিয়ে রিভিউ, শুধু তিনিই উত্তর দিতে বা অভিযোগ করতে পারেন।",
        "Only the side the review is about can reply to it or report it.",
        False,
    ),
    ErrorCode.MARKET_REVIEW_REPLY_EXISTS: (
        409,
        "আপনি এই রিভিউর উত্তর আগেই দিয়েছেন।",
        "You already replied to this review.",
        False,
    ),
    ErrorCode.MARKET_REVIEW_REPLY_CLOSED: (
        409,
        "এই রিভিউর উত্তর দেওয়ার সময় শেষ।",
        "It is too late to reply to this review.",
        False,
    ),
    ErrorCode.MARKET_REVIEW_REPORTED: (
        409,
        "আপনি এই রিভিউ নিয়ে আগেই অভিযোগ করেছেন।",
        "You already reported this review.",
        False,
    ),
    ErrorCode.MARKET_TODAY_LIMIT: (
        409,
        "একসাথে ৩টি আজকের কার্ড দেখানো যায়। একটি সরিয়ে নতুনটি দিন।",
        "You can show 3 Today cards at once. End one to add another.",
        False,
    ),
    ErrorCode.DISCOVERY_UNAVAILABLE: (
        503,
        "সুপারিশ এখন লোড করা যাচ্ছে না। একটু পরে আবার চেষ্টা করুন।",
        "Recommendations are unavailable right now. Try again shortly.",
        True,
    ),
    ErrorCode.HIRE_DISABLED: (
        403,
        "এই ওয়ার্কস্পেসে ক্রিয়েটর হায়ার এখনো চালু হয়নি।",
        "Creator hires are not on for this workspace.",
        False,
    ),
    ErrorCode.HIRE_INVALID_STATE: (
        409,
        "এই ধাপটি এখন করা যাবে না। স্ক্রিন রিফ্রেশ করে অবস্থা দেখুন।",
        "This step is not possible in the current state. Refresh to see where it stands.",
        False,
    ),
    ErrorCode.HIRE_CPM_NOT_ALLOWED: (
        422,
        "এই প্ল্যাটফর্মে ভিউ যাচাই করা যায় না, তাই প্রতি হাজার ভিউ (CPM) দামে হায়ার করা যাবে না। ফ্ল্যাট, ক্লিক বা সেল-ভিত্তিক দাম বেছে নিন।",
        "Views cannot be verified on this platform, so CPM is not available. Choose flat, per-click or per-sale pricing.",
        False,
    ),
    ErrorCode.SOCIAL_PLATFORM_UNAVAILABLE: (
        503,
        "এই প্ল্যাটফর্মের সাথে এখন যোগাযোগ করা যাচ্ছে না। একটু পরে আবার চেষ্টা করুন।",
        "This platform cannot be reached right now. Try again later.",
        True,
    ),
    ErrorCode.SOCIAL_QUOTA_EXHAUSTED: (
        503,
        "আজকের প্ল্যাটফর্ম রিডিং-এর সীমা শেষ। কাল আবার চেষ্টা হবে।",
        "Today's platform reading budget is used up. It continues tomorrow.",
        True,
    ),
    ErrorCode.SOCIAL_URL_UNSUPPORTED: (
        422,
        "এই লিংকটি চেনা যায়নি। চ্যানেল বা পাবলিক ভিডিওর পুরো লিংক দিন।",
        "This link is not recognised. Paste the full link of the channel or a public video.",
        False,
    ),
    ErrorCode.SOCIAL_OWNERSHIP_UNPROVEN: (
        409,
        "চ্যানেলের বিবরণে বা ভিডিওর বিবরণে কোডটি পাওয়া যায়নি। কোডটি বসিয়ে সেভ করে আবার চেষ্টা করুন।",
        "The code was not found in the channel or video description. Add it, save, and try again.",
        False,
    ),
    ErrorCode.SOCIAL_CHANNEL_CLAIMED: (
        409,
        "এই চ্যানেলটি অন্য একটি ক্রিয়েটর অ্যাকাউন্টে যাচাই করা আছে। ভুল মনে হলে সাপোর্টে জানান।",
        "This channel is already verified by another creator account. Contact support if this is wrong.",
        False,
    ),
}


class ErrorResponse(BaseModel):
    """Wire format for every non-2xx response."""

    code: ErrorCode
    message_bn: str
    message_en: str
    retryable: bool
    reference_id: str
    details: dict[str, Any] | None = Field(default=None)


class AppError(Exception):
    """Base class for every error the API deliberately returns.

    Anything that is *not* an ``AppError`` is treated as a bug: it is logged with
    a stack trace and returned as ``INTERNAL_ERROR`` with no internal detail.
    """

    code: ErrorCode = ErrorCode.INTERNAL_ERROR

    def __init__(
        self,
        message: str | None = None,
        *,
        code: ErrorCode | None = None,
        details: dict[str, Any] | None = None,
        retryable: bool | None = None,
        http_status: int | None = None,
        message_bn: str | None = None,
    ) -> None:
        self.code = code or type(self).code
        status, default_bn, default_en, default_retryable = _CATALOG[self.code]
        self.http_status = http_status if http_status is not None else status
        self.message_bn = message_bn or default_bn
        self.message_en = message or default_en
        self.retryable = default_retryable if retryable is None else retryable
        self.details = details
        super().__init__(self.message_en)

    def to_response(self, reference_id: str) -> ErrorResponse:
        return ErrorResponse(
            code=self.code,
            message_bn=self.message_bn,
            message_en=self.message_en,
            retryable=self.retryable,
            reference_id=reference_id,
            details=self.details,
        )


class ValidationError(AppError):
    code = ErrorCode.VALIDATION_ERROR


class NotFoundError(AppError):
    code = ErrorCode.NOT_FOUND


class ConflictError(AppError):
    code = ErrorCode.CONFLICT


class AuthenticationError(AppError):
    code = ErrorCode.UNAUTHENTICATED


class ForbiddenError(AppError):
    code = ErrorCode.FORBIDDEN


class RateLimitedError(AppError):
    code = ErrorCode.RATE_LIMITED

    def __init__(
        self, message: str | None = None, *, retry_after_seconds: int | None = None, **kwargs: Any
    ) -> None:
        super().__init__(message, **kwargs)
        self.retry_after_seconds = retry_after_seconds


class EntitlementRequiredError(AppError):
    code = ErrorCode.ENTITLEMENT_REQUIRED

    def __init__(self, entitlement: str, message: str | None = None, **kwargs: Any) -> None:
        details = dict(kwargs.pop("details", None) or {})
        details["entitlement"] = entitlement
        super().__init__(message, details=details, **kwargs)


class IdempotencyConflictError(AppError):
    code = ErrorCode.IDEMPOTENCY_KEY_CONFLICT


class BillingVerificationError(AppError):
    """A purchase claim could not be turned into a verified entitlement.

    ``retryable`` stays False: re-sending the same unverifiable token produces
    the same answer, and a client that retries in a loop turns one confused
    seller into a load problem.
    """

    code = ErrorCode.BILLING_VERIFICATION_FAILED

    def __init__(self, result: str, message: str | None = None, **kwargs: Any) -> None:
        details = dict(kwargs.pop("details", None) or {})
        details["verification_result"] = result
        super().__init__(message, details=details, **kwargs)


class WebhookSignatureError(AppError):
    code = ErrorCode.WEBHOOK_SIGNATURE_INVALID


class ServiceUnavailableError(AppError):
    code = ErrorCode.SERVICE_UNAVAILABLE


class TenantIsolationError(AppError):
    """A cross-tenant access was attempted.

    Presented to the client as a 404 so the response cannot be used to probe
    whether another tenant's record exists. The real reason is logged at
    ``WARNING`` with the requested and active tenant ids, and is a P0 incident
    signal (master spec section 117).
    """

    code = ErrorCode.NOT_FOUND

    def __init__(
        self,
        message: str,
        *,
        requested_tenant_id: object = None,
        active_tenant_id: object = None,
        entity: str | None = None,
    ) -> None:
        super().__init__(message)
        self.requested_tenant_id = requested_tenant_id
        self.active_tenant_id = active_tenant_id
        self.entity = entity

    def audit_fields(self) -> dict[str, Any]:
        return {
            "violation": "cross_tenant_access",
            "entity": self.entity,
            "requested_tenant_id": str(self.requested_tenant_id),
            "active_tenant_id": str(self.active_tenant_id),
        }
