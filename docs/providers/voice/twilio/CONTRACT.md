# Twilio Programmable Voice — normalized API contract

Provider: Twilio, `api.twilio.com`. Used by `backend/app/voice/twilio.py` (the
`VoiceTransport` adapter), the TwiML routes in `backend/app/api/v1/voice_twilio.py`, and
the manifest `backend/app/voice/manifests/twilio.yaml`.

**Sources:** Twilio's own public documentation only, read on **2026-11-30**. Each section
names the page it comes from and the page's `dateModified` where the page shows one. No
SDK, blog, forum or third-party package was used; the adapter calls the REST API with
`httpx` and validates signatures itself.

Anything these pages do not state is `unknown` in the manifest and is not used.

Account facts (operator, 2026-11-30): calls go out with a **verified caller ID** (the
operator's own number), not a purchased Twilio number. So `inbound_calls` is `false`:
nothing a customer dials reaches Twilio for this account.

## 1. Authentication

Source: <https://www.twilio.com/docs/voice/api/call-resource> (dateModified 2026-06-22).

- Every REST request is HTTP Basic auth. The page's examples use
  `-u $TWILIO_API_KEY:$TWILIO_API_SECRET`; the account form is `AccountSid:AuthToken`.
  ecomsbd sends `TWILIO_ACCOUNT_SID` : `TWILIO_AUTH_TOKEN`.
- `AccountSid` is 34 characters, pattern `^AC[0-9a-fA-F]{32}$`, and is part of every path.
- Request bodies are `application/x-www-form-urlencoded`.
- Error 20003 "Permission Denied": "the credentials on your request are incorrect,
  expired, deleted, scoped to the wrong account, or not valid for the resource"
  (<https://www.twilio.com/docs/api/errors/20003>, dateModified 2026-08-31).

## 2. Create a call

Source: <https://www.twilio.com/docs/voice/api/call-resource> — "Create a Call".

`POST https://api.twilio.com/2010-04-01/Accounts/{AccountSid}/Calls.json`

| Parameter | Use in ecomsbd | Documented meaning |
|---|---|---|
| `To` | customer, E.164 | "The phone number, SIP address, or client identifier to call." |
| `From` | `TWILIO_CALLER_ID` | "it must be a Twilio number or a Verified outgoing caller id for your account" |
| `Url` | our signed TwiML URL | "The absolute URL that returns the TwiML instructions for the call." |
| `Method` | `POST` | "`GET` or `POST` and the default is `POST`" |
| `StatusCallback` | our status URL | where status information is sent; "If no `status_callback_event` is specified, we will send the `completed` status." |
| `StatusCallbackEvent` | `ringing`, `answered`, `completed` (one parameter each) | "Can be: `initiated`, `ringing`, `answered`, and `completed`." |
| `StatusCallbackMethod` | `POST` | default `POST` |
| `Timeout` | 30 | ring time; "The default is `60` seconds and the maximum is `600` seconds." |
| `TimeLimit` | `TWILIO_TIME_LIMIT_SECONDS` (600) | "The maximum duration of the call in seconds. Constraints depend on account and configuration." |

- `Twiml` (inline instructions) exists but "If both `twiml` and `url` are provided then
  `twiml` parameter will be ignored. Max 4000 characters." ecomsbd always sends `Url`.
- `MachineDetection` exists (`Enable`, `DetectMessageEnd`); not used.
- **No idempotency key** is documented for this request, and the page documents no
  provider-side retry of a placement. ecomsbd never re-sends an ambiguous create (rule in
  `app/confirmations/calls.py`: ambiguous → the seller).
- Rate: "Calls are rate limited at the account level by Calls Per Second (CPS). Calls
  beyond your account's CPS limit will be queued and will execute at the CPS rate." —
  "By default, each account is granted one CPS".
- Response: the Call resource (`sid`, `status`, `price`, `price_unit`, `duration`,
  `start_time`, `end_time`, …). ecomsbd stores `sid` as the call's `provider_ref`.

Status values (same page, "Call Status values"): `queued`, `ringing`, `in-progress`,
`canceled`, `completed` ("answered and has ended normally"), `busy`, `no-answer` ("no
answer or the call was rejected"), `failed` ("could not be completed as dialed, most likely
because the provided number was invalid"). "Completed calls, regardless of the outcome, are
charged against your project balance."

### Errors (what "not placed" means)

Source: <https://www.twilio.com/docs/api/errors> (dateModified 2026-03-10) and the single
error pages named.

| Code | Meaning (as documented) | ecomsbd outcome |
|---|---|---|
| 20003 | Permission Denied | `REJECTED`, auth failure → `NEEDS_RECONNECT` |
| 21210 | "'From' phone number not verified" (<https://www.twilio.com/docs/api/errors/21210>) | `REJECTED`, account-level → `NEEDS_RECONNECT` (every call would fail) |
| 21211 | "Invalid 'To' Phone Number" (<https://www.twilio.com/docs/api/errors/21211>) | `REJECTED` |
| 21214 | "'To' phone number cannot be reached" (<https://www.twilio.com/docs/api/errors/21214>) | `REJECTED` |
| 21215 / 13227 | "Geo Permission configuration is not permitting call" | `REJECTED`, account-level → `NEEDS_RECONNECT` |
| 21216 | "Call blocked by Twilio" | `REJECTED` |
| 21217 | "Phone number does not appear to be valid" | `REJECTED` |
| 21219 | "'To' phone number not verified" — trial accounts call only verified numbers (<https://www.twilio.com/docs/api/errors/21219>) | `REJECTED` |

Mapping by HTTP status (ecomsbd's rule, not Twilio text): `201` → `PLACED`; `401`/`403` →
`REJECTED` + auth failure; other `4xx` with a body → `REJECTED`; `429` → `FAILED` (refused,
not queued); `5xx`, a timeout after the request was sent, or an unreadable answer →
`UNKNOWN` (may have dialled); no connection → `FAILED`.

## 3. Fetch a call (price)

Source: <https://www.twilio.com/docs/voice/api/call-resource> — "Fetch a Call".

`GET https://api.twilio.com/2010-04-01/Accounts/{AccountSid}/Calls/{Sid}.json`

- "This resource is eventually consistent."
- `price`: "The charge for this call, in the currency associated with the account.
  Populated after the call is completed. May not be immediately available. The price
  associated with a call only reflects the charge for connectivity."
- `price_unit`: "The currency in which `Price` is measured, in ISO 4127 format (e.g.,
  `USD`, `EUR`, `JPY`). Always capitalized for calls."
- The page's samples show the charge as a negative decimal string (`"price": "-0.03000"`,
  `"price_unit": "USD"`). ecomsbd stores the absolute value.
- **Price is not a status-callback parameter** (§5 lists none), so ecomsbd fetches the call
  after its `completed` callback: 1, 5 and 30 minutes later, then gives up
  (`cost_quality = "UNPRICED"`).
- Conversion: `cost_paisa` is BDT. A `BDT` price is stored as reported
  (`cost_quality = "REPORTED"`); a `USD` price is converted with the operator's
  `VOICE_COST_BDT_PER_USD` (`cost_quality = "FX"`); without that rate it is not converted
  (`"NO_FX_RATE"`, the raw value goes to the log).

Bangladesh price (<https://www.twilio.com/en-us/voice/pricing/bd>, no date shown, read
2026-11-30): "Make Calls" — "Bangladesh | $0.0600 / min", "Bangladesh - Mobile | $0.0600 /
min". The billing increment is not stated on that page. Manifest fact
`price_per_minute_paisa` is **not** set from it (the page is in USD and undated); the
reported `price` of each call is what is recorded.

## 4. TwiML: what the call does

### `<Play>` — <https://www.twilio.com/docs/voice/twiml/play> (dateModified 2026-10-08)

- MIME types include `audio/mpeg` (mp3) and `audio/wav`.
- "Twilio retrieves the file from a URL that you provide." "Twilio does not send its
  standard HTTP parameters when making requests to `<Play>` URLs."
- Caching: "Twilio will cache files when HTTP headers allow it (via ETag and Last-Modified
  headers)." ecomsbd's intro URL is a short-lived presigned R2 URL per call.
- `loop` default `1`. No verbs nest inside `<Play>`.

### `<Gather>` — <https://www.twilio.com/docs/voice/twiml/gather> (dateModified 2026-10-08)

| Attribute | ecomsbd | Documented default |
|---|---|---|
| `input` | `dtmf` | `dtmf` |
| `numDigits` | `1` | unlimited |
| `timeout` | `6` | `5` (seconds) |
| `action` | our signed gather URL | current document URL |
| `method` | `POST` | `POST` |
| `actionOnEmptyResult` | not set | `false` |

- "If you gathered *digits* from the caller, Twilio includes the `Digits` attribute
  containing the numbers your caller entered."
- `<Play>` nests inside `<Gather>`; "the `timeout` begins either after the audio completes
  or when the caller presses their first key."
- "If the caller didn't enter any digits or speech, the call flow in the original TwiML
  document continues, unless `actionOnEmptyResult` is set to `true`." So the intro repeats
  once with a second `<Gather>` in the same document, followed by `<Hangup/>`.
- "The current call continues using the TwiML document returned from the `action` URL."
  That reply is how a key press is answered: `<Hangup/>` for 1 and 2, `<Dial>` for 3.

### `<Dial>` — <https://www.twilio.com/docs/voice/twiml/dial> (dateModified 2026-11-05)

- `callerId`: "Any phone number you have verified with Twilio" is allowed (also the call's
  `To`/`From` and purchased numbers). ecomsbd sends `TWILIO_CALLER_ID`.
- `timeout` default 30 seconds; `answerOnBridge` default `false`; `timeLimit` default 14400.
- Nouns: `<Number>`.
- "If you do not provide an `action` URL, `<Dial>` will finish and Twilio will move on to
  the next TwiML verb in the document. If there is no further verb, Twilio will end the
  phone call." ecomsbd sends no `action`: when the shop does not answer, the call ends.
- DialCallStatus values (for an `action`): `completed`, `answered`, `busy`, `no-answer`,
  `failed`, `canceled`. Not used.

### Redirecting a live call — "Update a Call"

Source: <https://www.twilio.com/docs/voice/api/call-resource> — "Update a Call" (read as a
summary, not verbatim). `POST .../Calls/{Sid}.json` with `Twiml` (or `Url`) "allows you to
modify an active call". `VoiceTransport.transfer_call` uses it with a `<Dial>` document;
the press-3 path does not need it (the gather reply already carries the `<Dial>`).

## 5. Callbacks

Sources: <https://www.twilio.com/docs/voice/api/call-resource> — "StatusCallback";
<https://www.twilio.com/docs/voice/twiml> (dateModified 2026-06-22) — "Twilio's request to
your application".

- Every request to our URLs is a form POST carrying `CallSid`, `AccountSid`, `From`, `To`,
  `CallStatus`, `ApiVersion`, `Direction`, …
- Status callbacks add `CallDuration` (seconds, terminal events), `Timestamp` (RFC 2822),
  `CallbackSource` (`call-progress-events`) and `SequenceNumber` ("there is no guarantee
  they will arrive in the same order").
- `answered` arrives as `CallStatus=in-progress`; `completed` "regardless of the
  termination status".
- ecomsbd maps `ringing` → `RINGING`, `in-progress` → `ANSWERED`, `completed` →
  `COMPLETED`, `busy` → `BUSY`, `no-answer` → `NO_ANSWER`, `failed`/`canceled` → `FAILED`;
  `queued`/`initiated` are ignored. Events are deduplicated on
  `(provider, CallSid, kind)` like every provider's.
- Reply to status callbacks: "use status code `204 No Content` or `200 OK` with
  `Content-Type: text/xml` and an empty `<Response/>`". TwiML replies use `text/xml`.
- Retries and the webhook timeout were **not** found on the pages read: ecomsbd's dedupe
  (body hash + event key) makes a repeat harmless either way.

## 6. Signature (`X-Twilio-Signature`)

Sources: <https://www.twilio.com/docs/usage/security> (dateModified 2026-10-14) —
"Validating requests"; <https://www.twilio.com/docs/usage/webhooks/webhooks-security>
(dateModified 2026-11-18).

1. "Take the full URL of the request URL you specify … from the protocol (https...)
   through the end of the query string".
2. "sort all the POST parameters alphabetically (using Unix-style case-sensitive sorting
   order)" and "append the variable name and value (with no delimiters) to the end of the
   URL string."
3. "Sign the resulting string with HMAC-SHA1 using your AuthToken as the key".
4. "Base64-encode the resulting hash value." Compare with `X-Twilio-Signature`.

- "use the exact URL from Twilio including any URL-encoded characters … If you decode or
  re-encode the URL, signature validation fails." For voice over HTTPS Twilio drops the
  port before signing.
- The docs' own test vector is in `backend/tests/test_voice_twilio.py`
  (`https://example.com/myapp.php?foo=1&bar=2`, token `12345` →
  `L/OH5YylLD5NRKLltdqwSvS0BnU=`).
- Twilio recommends its SDK helper; ecomsbd implements the documented algorithm (no SDK
  dependency) and checks it against that vector.
- ecomsbd rebuilds the URL from `PUBLIC_BASE_URL` + the request path + the raw query
  string, because it generated that URL itself. TwiML and gather URLs also carry our own
  HMAC (`sig`) over the call reference, so a URL cannot be reused for another call.

## 7. Trial and account limits

Source: <https://www.twilio.com/docs/usage/tutorials/how-to-use-your-free-trial-account>
(dateModified 2026-09-25).

- "You can only send to verified phone numbers (up to 5 per account)."
- "During your trial, SMS messages and voice calls are restricted to your sign-up country."
- Error 13805: "Trial account call duration exceeded 10 minute limit".
- Calling +880 needs Bangladesh allowed in the account's Voice geographic permissions
  (error 13227 / 21215 otherwise; the help article could not be read).

## 8. Verified caller ID

Source: <https://www.twilio.com/docs/voice/api/outgoing-caller-ids> (dateModified
2026-06-22): "Each OutgoingCallerId represents a single verified number that you can use as
a caller ID when making outgoing calls, either via the REST API or within the TwiML <Dial>
verb."

- So the same number is `From` on our calls and `callerId` on the press-3 `<Dial>`.
- Inbound: no page read says a verified caller ID receives calls through Twilio; with no
  purchased Twilio number there is no inbound webhook to configure → `inbound_calls:
  false`.

## 9. What ecomsbd does not use

`MachineDetection`, recordings, `<Say>` (Twilio TTS), conferences, SIP, inbound numbers,
connection overrides. Bangla text-to-speech for the intro is Google Cloud TTS
(`app/voice/tts.py`), played with `<Play>`.
