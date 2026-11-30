# AwajDigital voice surveys — normalized API contract

Provider: AwajDigital, `api.awajdigital.com`. Used by `backend/app/voice/awajdigital.py`
(the `VoiceTransport` adapter), `backend/app/voice/awaj_flow.py` (webhook hint, result
poll, cost), the route `backend/app/api/v1/voice_awaj.py`, and the manifest
`backend/app/voice/manifests/awajdigital.yaml`.

**Sources:** AwajDigital's own public pages only, read on **2026-11-30**. Each section
names the page it comes from. No SDK, Postman collection, blog or third-party package was
used. Anything these pages do not state is `unknown` in the manifest and is not used.

| Page | URL |
|---|---|
| Index (base URL) | <https://www.awajdigital.com/api-docs> |
| Authentication | <https://www.awajdigital.com/api-docs/authentication> |
| Direct survey | <https://www.awajdigital.com/api-docs/surveys/direct> |
| Survey result | <https://www.awajdigital.com/api-docs/surveys/result> |
| Survey webhooks | <https://www.awajdigital.com/api-docs/surveys/webhooks> |
| Senders | <https://www.awajdigital.com/api-docs/senders> |
| Balance | <https://www.awajdigital.com/api-docs/balance> |
| Errors | <https://www.awajdigital.com/api-docs/errors> |
| Pricing | <https://www.awajdigital.com/pricing> |

## 1. Authentication

Source: <https://www.awajdigital.com/api-docs/authentication>.

- Every request carries the account's API token as a Bearer token in the `Authorization`
  header, plus `Accept: application/json`; a POST also sends
  `Content-Type: application/json`.
- The token comes from the dashboard's account settings. ecomsbd reads it from
  `AWAJ_API_TOKEN` (secret group only; never in the database, the console or a log).
- Base URL (index page): `https://api.awajdigital.com/api`. ecomsbd's `AWAJ_BASE_URL` is the
  host, `https://api.awajdigital.com`; each path below is written in full.

## 2. Place a call — direct survey

Source: <https://www.awajdigital.com/api-docs/surveys/direct>.

`POST /api/v1/surveys/direct-order` (note the `/api/v1/` prefix; the other paths are `/api/`).

| Field | Documented | ecomsbd sends |
|---|---|---|
| `request_id` | string, required, 16-64 characters, unique ("Use UUID or random string") | `confirmation:{confirmation_id}:{attempt}` (51+ characters; padded to 16 if ever shorter) |
| `sender` | string, required, "Your active caller sender number" (example `8801234567890`) | `AWAJ_SENDER` |
| `phone_numbers` | array, required, 1-999 numbers, Bangladeshi format `01XXXXXXXXX`, no duplicates | exactly one: the customer, `01XXXXXXXXX` |
| `start_voices` | array, optional, 0-10 voice entries, played before the question | not sent |
| `question_voices` | array, required, 1-10 voice entries | one: the shop's intro (§2.1) |
| `invalid_voice` | voice entry, optional; played on a key matching no option, before the question repeats; without it the question repeats after silence | the INVALID prompt |
| `end_voices` | array, optional, 0-10 voice entries | not sent |
| `dtmf_options` | array, required, 1-9 items | keys 1, 2, 3 (§2.2) |
| `dtmf_options[].key` | string, required, `1`-`9` only (`0`, `*`, `#` not allowed), unique | `"1"`, `"2"`, `"3"` |
| `dtmf_options[].option_type` | `voice` (default) or `transfer` | 1, 2: `voice`; 3: `transfer` (or `voice`, §2.2) |
| `dtmf_options[].voices` | array, optional, 0-10 voice entries | 1: THANKS, 2: CANCELLED |
| `dtmf_options[].transfer_numbers` | array, required for `transfer` | the shop's customer contact number, `01XXXXXXXXX` |
| `dtmf_options[].ringback_voice` | voice entry, optional, transfer only, "played while connecting" | the RINGBACK prompt |
| `dtmf_options[].all_busy_voice` | voice entry, optional, transfer only, played when all transfer numbers are busy | the ALL_BUSY prompt |
| `metadata` | object, optional; "Returned in results and webhook payload" | `confirmation_id`, `attempt`, `tenant_id` |
| `webhook_url` | string, optional; webhook sent on survey completion | `{PUBLIC_BASE_URL}/v1/webhooks/voice/awajdigital/{AWAJ_WEBHOOK_SECRET}` |
| `config.retry_count` | number, optional, `0`-`3`, default `0` | `0`: ecomsbd retries, the provider never re-rings |

Success (copied from the page):

```json
{
  "success": true,
  "survey": {
    "id": 789,
    "name": "direct_order_v1_1_1705312800000",
    "status": "surveying",
    "totalCount": 2,
    "createdAt": "2026-09-25T14:30:00.000+06:00",
    "metadata": { "campaign_id": "delivery_confirm_2026" }
  }
}
```

ecomsbd stores `survey.id` (an integer) as the call's `provider_ref`, as a string.

### 2.1 Audio entries

- A library voice: `{"type": "voice", "name": "welcome-intro"}` — an approved voice of the
  account (name matched case-insensitively; approved, not archived, fully static).
- **A CDN URL string**, e.g. `"https://cdn.example.com/audio/part1.wav"`. "Requires extra
  account permission; otherwise 403." The file must be **WAV, 8000 Hz, mono, `pcm_s16le`**
  (G.711-compatible) and is validated before the survey starts.
- `{"type": "tts"}` is reserved and currently fails with **422**.
- Entry forms can be mixed in one array.

ecomsbd sends URL strings only: presigned R2 links (60 minutes) to WAV files made by
Google TTS as `LINEAR16` at 8000 Hz (`docs/providers/tts/google/CONTRACT.md` §7). Our own
check of each file's header (RIFF/WAVE, 1 channel, 16-bit, 8000 Hz) runs before any link
is handed over. **Account fact to confirm:** the URL permission ("send-direct-survey") must
be on for the operator's account, or every call is refused with 403 (and falls back, §9).

### 2.2 The keys

| Key | `option_type` | What the customer hears | ecomsbd's action |
|---|---|---|---|
| 1 | `voice` | THANKS | CONFIRM |
| 2 | `voice` | CANCELLED | CANCEL |
| 3 | `transfer` to the shop's contact number (with RINGBACK / ALL_BUSY) — only with `voice_routing_enabled` on and a contact number; otherwise `voice` ALL_BUSY | the shop | CALLBACK (seller review + push) |
| other 1-9 | — | INVALID, then the question again | none |

### 2.3 Errors of this request

Source: the same page and <https://www.awajdigital.com/api-docs/errors>.

| Status | Documented meaning | ecomsbd |
|---|---|---|
| 2xx + `survey.id` | created | `PLACED` |
| 400 | duplicate phone numbers or DTMF keys; audio not G.711-compatible; voice not found / not approved / archived / dynamic; multi-part voice in a single-file field | `REJECTED` (our request is wrong; seller review) |
| 401 | `{"success": false, "message": "Unauthorized"}` (errors page) | `FAILED`, account problem, falls back |
| 402 | insufficient balance | `FAILED`, falls back, one push to the operator |
| 403 | audio URL entries without URL permission, or sender not found / not active | `FAILED`, account problem, falls back |
| 409 | `request_id` already used within 15 minutes | `DUPLICATE` (this attempt is already at AwajDigital; never a second call) |
| 422 | invalid parameters, including `tts` or unknown voice entry types | `REJECTED` |
| 5xx | errors page example: `{"success": false, "message": "Failed to create OTP broadcast"}` | `FAILED` (not created), falls back |
| no answer (read timeout) | not documented | the same `request_id` is sent once more: 2xx = `PLACED`, 409 = `DUPLICATE`, anything else = `UNKNOWN` (seller review, no fallback) |
| connection refused / connect timeout | — | `FAILED` (never sent), falls back |

Idempotency: "same request_id within 15 minutes is rejected with 409"; "A 403 for URL
entries is not recorded, so the same request_id can be retried." Error bodies are
`{"success": false, "message": "...", "errors": [{"field": "...", "issue": "..."}]}`;
ecomsbd keeps only the status code (`AWAJ_<status>`), never the text.

## 3. Survey result — the verification

Source: <https://www.awajdigital.com/api-docs/surveys/result>.

`GET /api/surveys/:id/result` — `id` is the integer survey id from §2.

```json
{
  "success": true,
  "survey": { "id": 456, "status": "broadcasting", "totalCount": 3, "completeCount": 1,
              "createdAt": "2025-12-30T10:00:00.000Z",
              "metadata": { "campaign_id": "summer2025" } },
  "isComplete": false,
  "statusDistribution": { "pending": 2, "answered": 1, "not_answered": 0, "failed": 0 },
  "numbers": [
    { "number": "019XXXXXXXX", "status": "pending", "duration": null, "pressedKeys": [] },
    { "number": "018XXXXXXXX", "status": "answered", "duration": 45, "pressedKeys": ["1", "5"] }
  ]
}
```

- `isComplete` is true when the survey status is `completed` or `cancelled`.
- Per number: `status` `pending` | `answered` | `not_answered` | `failed`; `duration` in
  seconds (`null` when not answered); `pressedKeys` an **array of strings**, in the order
  pressed (the completed example shows `["2", "4", "1"]`).
- Status codes of this endpoint are not documented beyond the errors page (404 "not found").

ecomsbd applies a result only when `isComplete` is true (mid-call, `answered` may show an
invalid key that the customer then corrects). The one number's result becomes:

| Result | Event(s) | Confirmation |
|---|---|---|
| `answered`, a key 1-3 in `pressedKeys` | DTMF = the **last** key that is 1, 2 or 3 | 1 confirm, 2 cancel, 3 seller review |
| `answered`, no key 1-3 | COMPLETED (no input) | the existing no-answer path |
| `not_answered` | NO_ANSWER | the existing no-answer path |
| `failed`, or `pending` in a cancelled survey | FAILED | the existing no-answer path |

The survey's `metadata` in this authenticated answer must name the same confirmation and
attempt; otherwise the result is ignored.

## 4. Webhook — a hint only

Source: <https://www.awajdigital.com/api-docs/surveys/webhooks>.

- A POST to the `webhook_url` of the create request, "once when the survey status becomes
  'completed'".
- Payload: `survey_id` (integer), `metadata` (object), `results[]` with `phone_number`,
  `status`, `duration` (0 if not answered), `response` (first key), `responses` (all keys).
- **No signature, secret or auth is documented**, nor retries, the expected answer or a
  timeout.

So ecomsbd treats it as a hint: the route carries a secret path token
(`AWAJ_WEBHOOK_SECRET`, compared in constant time; any other path is 404), reads only
`survey_id`, fetches §3 with our own token and applies that. Nothing in the webhook body is
trusted. Because no retry is documented, every `CALLING` row older than 3 minutes is also
polled (§3) by the dispatcher every 30 s; the webhook and the poll are deduplicated per
survey id (each event once per survey).

## 5. Senders

Source: <https://www.awajdigital.com/api-docs/senders>.

`GET /api/senders` → `{"success": true, "senders": [{"id": 1, "callingNumber":
"8801234567890", "status": "active"}, ...]}`. "Only active senders can be used for
broadcasts." `AWAJ_SENDER` is one of these `callingNumber` values, copied unchanged. The
docs show the `880…` form; the production account (checked 2026-12-01) lists its one active
sender as `09…` (11 digits, no country code), so ecomsbd accepts both and never rewrites it.

## 6. Balance

Source: <https://www.awajdigital.com/api-docs/balance>.

`GET /api/balance` → `{"success": true, "balance": 1250.75}`, "the amount in your account
currency (BDT)". Used only by the operator's checks (smoke), not per call: a 402 on a call
is what raises the "top up AwajDigital" push.

## 7. Errors

Source: <https://www.awajdigital.com/api-docs/errors>. Standard body
`{"success": false, "message": "..."}`; status codes listed: 400, 401, 402, 403, 404, 409,
500 (422 appears on the direct survey page only). See §2.3 for what each means here.

## 8. Price

Source: <https://www.awajdigital.com/pricing> (Bangla page).

- "প্রতি মিনিট ৳০.৫৫" — **৳0.55 per minute**, the same on every plan (Starter ৳0,
  Growth ৳500, Enterprise ৳2,000 a month; a dedicated sender ৳150 a month).
- "যত মিনিট কথা হয়েছে, ততটুকুই বিল" (billed for the minutes talked). **The billing
  increment (per second, per minute, pulse) is not stated.**

ecomsbd estimates each call as `ceil(duration / 60)` minutes × 55 paisa, `cost_quality`
`ESTIMATED`, until AwajDigital confirms the increment (manifest `price_per_minute_paisa`).

## 9. What ecomsbd decides on top (not provider facts)

- **Primary + fallback:** `VOICE_TRANSPORT=awajdigital`, `VOICE_FALLBACK_TRANSPORT=twilio`.
  Twilio places an attempt only when AwajDigital certainly did not: connection refused /
  connect timeout, 5xx, 401, 402, 403, or AwajDigital's breaker open. Never after a 2xx, a
  409, or an answer lost after sending (read timeout), so one attempt never rings twice.
  The attempt row records the provider that placed it.
- 402 → one push a day to the operator's shop (`FEEDBACK_NOTIFY_TENANT_ID`):
  "Top up AwajDigital".
- The press-3 transfer happens inside AwajDigital's call (`option_type: transfer`), so
  ecomsbd never calls a separate transfer API for this provider.

## 10. Not documented (unknown, unused)

Rate limits, request timeouts, the billing increment, a maximum call length (the press-3
transfer leg is not time-capped by anything we send), webhook signature, webhook retries,
inbound calls, spoken numbers (`dynamic_audio`).
