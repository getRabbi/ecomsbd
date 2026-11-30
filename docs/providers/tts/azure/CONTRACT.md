# Azure AI Speech text to speech — normalized API contract

Provider: Azure AI Speech (Microsoft), text to speech over REST. Used by
`backend/app/voice/azure_tts.py` (the `TtsClient` adapter, `TTS_PROVIDER=azure`) to make
each shop's confirmation-call intro (`app/voice/intro.py`): a WAV that AwajDigital plays
(`docs/providers/voice/awajdigital/CONTRACT.md` §2.1), or an MP3 that Twilio plays with
`<Play>` (`docs/providers/voice/twilio/CONTRACT.md` §4).

**Sources:** Microsoft's own documentation only, read on **2026-12-01**. Page dates are
the pages' own `ms.date` metadata (no page showed a visible "last updated" line). No Speech
SDK is used: one REST call per recording with `httpx`.

Account facts (operator, 2026-12-01): a **Free (F0)** Speech resource. Secrets
`AZURE_SPEECH_KEY` (the resource key) and `AZURE_SPEECH_REGION` (the resource's region,
e.g. `southeastasia`) go in the secret group only. `TTS_PROVIDER=azure` replaces Google
(`GOOGLE_TTS_*` stays empty; the Google adapter remains selectable with `TTS_PROVIDER=google`).

## 1. Endpoint

Source: <https://learn.microsoft.com/en-us/azure/ai-services/speech-service/rest-text-to-speech>
(`ms.date` 2026-05-21)

`POST https://<region>.tts.speech.microsoft.com/cognitiveservices/v1`

- The regions table lists one endpoint per region in this form, e.g. "East US |
  `https://eastus.tts.speech.microsoft.com/cognitiveservices/v1`" and "West Europe |
  `https://westeurope.tts.speech.microsoft.com/cognitiveservices/v1`".
- ecomsbd builds the host from `AZURE_SPEECH_REGION` (lower-case letters and digits only,
  checked at boot), so a wrong value cannot point the key at another host.
- Voices list (not called by the app): "Use the `/tts/cognitiveservices/voices/list` path
  with your resource endpoint."

## 2. Authentication (key + region)

Source: same page, "Authentication".

- "When you're using the `Ocp-Apim-Subscription-Key` header, only your resource key must
  be provided."
- The alternative is a bearer token from `issueToken`, "valid for 10 minutes"; the page
  adds: "If you receive a 401 error when using a Bearer token, use
  `Ocp-Apim-Subscription-Key` with your resource key instead, which works with all
  endpoint formats."
- ecomsbd sends `Ocp-Apim-Subscription-Key: <AZURE_SPEECH_KEY>` on the regional endpoint
  (§1) and never fetches a token. The key is never logged or echoed (`SecretStr`, the
  client's `repr` names only region and voice).
- 401 meaning (status table, §6): "Make sure your Speech resource key or token is valid
  and in the correct region." A key from one region does not work in another, so the
  region is part of the credential.

## 3. Request headers

Source: same page, "Request headers" ("This table lists required and optional headers for
text to speech requests").

| Header | Microsoft's description | ecomsbd sends |
|---|---|---|
| `Authorization` | "An authorization token preceded by the word `Bearer`." Required | not sent: the key header of §2 instead |
| `Content-Type` | "Accepted value: `application/ssml+xml`." Required | `application/ssml+xml` |
| `X-Microsoft-OutputFormat` | "Specifies the audio output format." Required | §5 |
| `User-Agent` | "The application name. The provided value must be fewer than 255 characters." Required | `ecomsbd` |

## 4. Body: SSML

Sources: the REST page ("the body of each `POST` request is sent as SSML"), and
<https://learn.microsoft.com/en-us/azure/ai-services/speech-service/speech-synthesis-markup-structure>
(`ms.date` 2026-02-25),
<https://learn.microsoft.com/en-us/azure/ai-services/speech-service/speech-synthesis-markup-voice>
(`ms.date` 2026-01-30).

```xml
<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='bn-BD'><voice name='bn-BD-NabanitaNeural'>…the Bangla script…</voice></speak>
```

- "The `speak` element is the root element that's required for all SSML documents."
  Attributes, all "Required": `version` ("The current version is "1.0"."), `xml:lang`
  ("The language of the root document"), `xmlns` ("The current URI is
  "http://www.w3.org/2001/10/synthesis".").
- "The `speak` element must contain at least one voice element." `voice` `name`: "The
  voice used for text to speech output." Required.
- Escaping: "To use the characters `&`, `<`, and `>` within the SSML element's value or
  text, you must use the entity format … Otherwise the SSML isn't parsed correctly."
  "Special characters such as quotation marks, apostrophes, and brackets, must be
  escaped." ecomsbd escapes `& < > " '` in the script (a shop name may hold any of them).
- `xml:lang` is the voice's own locale (its first two parts: `bn-BD`).

## 5. Output formats

Source: REST page, "Audio outputs" ("sent in each request as the
`X-Microsoft-OutputFormat` header"). The page lists a "Streaming" and a "NonStreaming" set.

| Use | Format sent | From the list |
|---|---|---|
| AwajDigital (`audio_format: wav_pcm16_8000_mono`) | `riff-8khz-16bit-mono-pcm` | NonStreaming: "riff-8khz-16bit-mono-pcm" |
| Twilio `<Play>` (MP3) | `audio-16khz-32kbitrate-mono-mp3` | Streaming: "audio-16khz-32kbitrate-mono-mp3" |

- "The Speech service supports 48-kHz, 24-kHz, 16-kHz, and 8-kHz audio outputs." "The
  sample rates other than 24kHz and 48kHz can be obtained through upsampling or
  downsampling when synthesizing". "If your selected voice and output format have
  different bit rates, the audio is resampled as necessary."
- The page does not say which formats carry a RIFF header beyond the `riff-` prefix, so
  ecomsbd checks the WAV bytes itself (RIFF/WAVE, PCM, 16-bit, 8000 Hz, one channel,
  `app.voice.tts.is_wav_8k_mono`) and refuses anything else (`AZURE_TTS_NOT_WAV_8K_MONO`).
  An MP3 must start with `ID3` or an MPEG frame sync (`app.voice.intro.inspect_audio`).
- Which of the two is made: WAV when AwajDigital is the voice provider or its fallback,
  MP3 when Twilio alone places calls (`app.voice.intro.tts_format`). With AwajDigital
  primary and Twilio as fallback, the one WAV serves both (Twilio plays WAV too).

## 6. Responses

Source: REST page, "HTTP status codes".

| Status | Microsoft's "Possible reason" | ecomsbd |
|---|---|---|
| 200 | "The request was successful. The response body is an audio file." | the bytes are the recording |
| 400 | "A required parameter is missing, empty, or null. Or, the value passed to either a required or optional parameter is invalid. A common reason is a header that's too long." | `AZURE_TTS_400`, not retried |
| 401 | "The request isn't authorized. Make sure your Speech resource key or token is valid and in the correct region." | `AZURE_TTS_401`, not retried |
| 415 | "It's possible that the wrong `Content-Type` value was provided." | `AZURE_TTS_415`, not retried |
| 429 | "You exceeded the quota or rate of requests allowed for your resource." | `AZURE_TTS_429`, retried, **quota** (§8) |
| 502 | "There's a network or server-side problem. This status might also indicate invalid headers." | `AZURE_TTS_502`, retried |
| 503 | "There's a server-side problem for various reasons." | `AZURE_TTS_503`, retried |

- "If the HTTP status is `200 OK`, the body of the response contains an audio file in the
  requested format."
- Any other status (403, other 4xx) is not documented: not retried; other 5xx: retried.
  A network error is `AZURE_TTS_UNREACHABLE`, retried. An empty 200 body is
  `AZURE_TTS_EMPTY_AUDIO`, retried.

## 7. Bangla voices

Source: <https://learn.microsoft.com/en-us/azure/ai-services/speech-service/language-support?tabs=tts>
(`ms.date` 2026-11-18), "Text to speech voices" table, verbatim rows:

```
| `bn-BD` | Bangla (Bangladesh) | Standard | `bn-BD-NabanitaNeural`^3^ (Female) |  | ❌ |
| `bn-BD` | Bangla (Bangladesh) | Standard | `bn-BD-PradeepNeural`^3^ (Male) |  | ❌ |
| `bn-IN` | Bengali (India) | Standard | `bn-IN-TanishaaNeural`^3^ (Female) |  | ❌ |
| `bn-IN` | Bengali (India) | Standard | `bn-IN-BashkarNeural`^3^ (Male) |  | ❌ |
```

- Default `AZURE_TTS_VOICE=bn-BD-NabanitaNeural` (operator's choice; the name is in the
  table above). `bn-BD-PradeepNeural` is the documented alternative.
- The voice `name` attribute links to this table: "For a complete list of supported
  standard voices, see Language support."

## 8. Free tier (F0) limits

Sources: <https://learn.microsoft.com/en-us/azure/ai-services/speech-service/speech-services-quotas-and-limits>
(`ms.date` 2026-10-02) and
<https://azure.microsoft.com/en-us/pricing/details/cognitive-services/speech-services/>
(no date shown).

| Limit (real-time text to speech) | Free (F0) | Standard (S0) |
|---|---|---|
| "Maximum number of transactions per time period for standard voices and custom voices" | "20 transactions per 60 seconds" — "This limit isn't adjustable." | "30 transactions per second (TPS) (default value)" |
| "Maximum audio length produced per request" | 10 minutes | 10 minutes |
| "Maximum total number of distinct `<voice>` and `<audio>` tags in SSML" | 50 | 50 |

- Pricing page, Free (F0), Text to Speech, Neural: "0.5 million characters free per month".
- "The quotas and limits for Free (F0) Azure Speech resources aren't adjustable."
- REST page: "If the body length is long, and the resulting audio exceeds 10 minutes, it's
  truncated to 10 minutes." No request-size limit is documented for REST; ecomsbd refuses
  scripts over 2,000 characters itself (`AZURE_TTS_TEXT_SIZE`, our cap, not Azure's). The
  intro is about 150 characters and is made once per shop name.
- On 429 the quotas page says: "Most HTTP 429 errors with text-to-speech standard voice are
  caused by limited backend service capacity for a specific voice in the selected region,
  not by quota limits." and "every implementation should gracefully handle 429 errors with
  retry logic".

### What ecomsbd does on 429 (operator rule, 2026-12-01)

1. A shop that already has an intro on keeps it. Nothing is retired or replaced.
2. A shop with none gets the **generic intro**: the same script without the shop's name
   ("আসসালামু আলাইকুম। আপনি একটি অর্ডার করেছেন। …"). It is made **once** per TTS provider and
   format, kept in R2 at `voice/platform/intro-generic-<provider>-<digest>.<wav|mp3>`, and
   made ahead of need by the first successful shop intro, so it exists when the monthly
   quota runs out. The shop's row points at that shared file (source `GENERIC`, on at
   once: it names no shop, so it cannot name the wrong one). A seller who turned a generic
   intro off is never switched back on.
3. The operator's shop (`FEEDBACK_NOTIFY_TENANT_ID`) gets one `TTS_QUOTA_EXCEEDED` push per
   provider per calendar month (the F0 allowance is monthly).
4. The outbox retries the shop's own intro (backoff 10 s … 1 h, 12 attempts). When it is
   made, the seller listens and turns it on, which retires the generic one.
