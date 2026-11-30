# Google Cloud Text-to-Speech — normalized API contract

Provider: Google Cloud Text-to-Speech, `texttospeech.googleapis.com`. Used by
`backend/app/voice/google_tts.py` (the `TtsClient` adapter) to make each shop's
confirmation-call intro (`app/voice/intro.py`), which Twilio then plays with `<Play>`
(`docs/providers/voice/twilio/CONTRACT.md` §4).

**Sources:** Google's own public documentation only, read on **2026-11-30**
(`cloud.google.com/text-to-speech/...` redirects to `docs.cloud.google.com/...`; no page
showed a "last updated" date). No SDK for Text-to-Speech is used: one REST call with an
access token from `google-auth` (already a dependency for FCM).

Account facts (operator, 2026-11-30): the key is a service account of the **Firebase GCP
project** (`GOOGLE_TTS_CREDENTIALS_JSON`, secret group). The Text-to-Speech API must be
enabled on that project.

## 1. Synthesize

Source: <https://docs.cloud.google.com/text-to-speech/docs/reference/rest/v1/text/synthesize>

`POST https://texttospeech.googleapis.com/v1/text:synthesize`

```json
{
  "input": {"text": "<the Bangla script>"},
  "voice": {"languageCode": "bn-IN", "name": "bn-IN-Wavenet-A"},
  "audioConfig": {"audioEncoding": "MP3"}
}
```

- `input`: "Either `text` or `ssml` must be supplied." ecomsbd sends `text`.
- `voice.languageCode` is "Required"; `name` is "The name of the voice".
- `audioConfig.audioEncoding` is "Required. The format of the audio byte stream."
- Response: `{"audioContent": string}` — "A base64-encoded string." MP3 output includes
  its container header.
- "Requires the following OAuth scope: `https://www.googleapis.com/auth/cloud-platform`".

## 2. Limits

Sources: <https://docs.cloud.google.com/text-to-speech/docs/reference/rest/v1/text/synthesize>
(SynthesisInput), <https://docs.cloud.google.com/text-to-speech/quotas>

- "The input size is limited to 5000 bytes." (Quotas: "Total bytes per request | 5,000".)
  The intro script is about 200 bytes of UTF-8 Bangla plus the shop name; ecomsbd refuses
  anything over 5000 bytes before calling.
- "RequestsPerMinutePerProject | 1,000" (voices without their own row, WaveNet included).
  ecomsbd makes one request per shop name.

## 3. Voice and audio

Sources: <https://docs.cloud.google.com/text-to-speech/docs/voices>,
<https://docs.cloud.google.com/text-to-speech/docs/reference/rest/Shared.Types/AudioEncoding>

- "| Bengali (India) | Premium | bn-IN | bn-IN-Wavenet-A | FEMALE |" (WaveNet). Other
  `bn-IN` WaveNet voices: B (male), C (female), D (male). `GOOGLE_TTS_VOICE` picks one;
  default `bn-IN-Wavenet-A` (operator, run 19).
- No `bn-BD` voice was found (the page was read in part; treated as absent). The script's
  own tag is `bn-BD`; Google is asked for the voice's language, `bn-IN`.
- "`MP3` | MP3 audio at 32kbps." Twilio's `<Play>` accepts `audio/mpeg`. The file is
  stored in R2 (`voice/<tenant>/intro-v<n>.mp3`) and played from a presigned link.

## 4. Authentication

Sources: <https://docs.cloud.google.com/docs/authentication/rest>,
<https://developers.google.com/identity/protocols/oauth2/service-account>

- "including … an `Authorization` HTTP header `Bearer` value. When possible, the HTTP
  header is preferable".
- Service-account JWT bearer flow: token URL `https://oauth2.googleapis.com/token`,
  `grant_type` `urn:ietf:params:oauth:grant-type:jwt-bearer`, claims `iss`, `scope`, `aud`
  (`https://oauth2.googleapis.com/token`), `exp` ("a maximum of 1 hour after the issued
  time"), `iat`; "`"alg": "RS256"`". `google-auth` (`service_account.Credentials`) does
  this; the token is reused until it expires.

## 5. Errors

No synthesize error table was found on the pages read. ecomsbd's rule (not Google text):
`200` with audio → stored; `429` / `5xx` / no answer → retry later (the outbox retries);
`400` / `401` / `403` (bad voice, bad key, API not enabled) → not retried, logged
`GOOGLE_TTS_<status>`, and the operator can still upload a recording.

## 6. Price

<https://cloud.google.com/text-to-speech/pricing> could not be read (the page returned no
text). Not recorded; one intro per shop name is a few hundred characters.

## 7. Telephone audio: `LINEAR16` at 8000 Hz (AwajDigital, launch run 19)

Sources: <https://docs.cloud.google.com/text-to-speech/docs/reference/rest/v1/AudioConfig>
(fetched in run 19 through its search summary only: the page refused a direct read) and
Google's generated API client, which carries the reference text verbatim:
<https://code.googlesource.com/google-api-go-client/+/master/texttospeech/v1/texttospeech-gen.go>.

- `audioEncoding` `LINEAR16`: "Uncompressed 16-bit signed little-endian samples (Linear
  PCM). Audio content returned as LINEAR16 also contains a WAV header."
- `sampleRateHertz` (optional): without it "the synthesizer will use the default sample
  rate based on the audio encoding"; a rate other than the voice's natural one is reached
  by "converting to the desired sample rate, which might result in worse audio quality".
- The channel count is not stated. ecomsbd therefore checks every returned file itself:
  RIFF/WAVE, 1 channel, 16-bit, 8000 Hz (`app/voice/tts.py` `is_wav_8k_mono`); anything
  else is refused (`GOOGLE_TTS_NOT_WAV_8K_MONO`, not retried).

Used when the voice provider's manifest says `audio_format: wav_pcm16_8000_mono`
(AwajDigital, `docs/providers/voice/awajdigital/CONTRACT.md` §2.1): the shop's intro is
then made as `audioConfig {"audioEncoding": "LINEAR16", "sampleRateHertz": 8000}` and
stored as `voice/<tenant>/intro-v<n>.wav`; Twilio's `<Play>` plays the same WAV
(`audio/wav`, Twilio CONTRACT.md §4). The call's fixed prompts (thanks, cancelled,
connecting, busy, invalid key) are made the same way, once per text.
