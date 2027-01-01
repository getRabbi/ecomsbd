# Supabase auth email templates

Supabase sends the sign-up email; FastAPI never does. These are the templates
pasted into the Supabase dashboard, kept here so the wording and design are
versioned with the code that depends on them.

## Confirm signup — `confirm-signup.html`

Sign-up is confirmed with the one-time code (`{{ .Token }}`, 8 digits in this
project), typed into the web sign-in page or the app's verify-email screen.
Both clients call Supabase `verifyOtp` with `type: 'email'`; the code is never
put in a URL, stored or logged.

**Where:** Supabase dashboard → Authentication → Emails → Templates →
**Confirm signup**.

| Field | Value |
|---|---|
| Subject | `{{ .Token }} — আপনার ecomsbd ভেরিফিকেশন কোড` |
| Message body | the whole of `confirm-signup.html` |

The code in the subject shows in the notification and lets iOS and Android
offer it as autofill. Drop it from the subject if that is not wanted.

## Log in with a code — `magic-link.html`

The same kind of code for somebody who already has an account ("Email me a code
instead" on the login page). Supabase sends it from its **Magic link** template
when a client calls `signInWithOtp`; both clients call it with
`shouldCreateUser: false`, so it never opens an account.

**Where:** Authentication → Emails → Templates → **Magic link**.

| Field | Value |
|---|---|
| Subject | `{{ .Token }} — আপনার ecomsbd লগ ইন কোড` |
| Message body | the whole of `magic-link.html` |

**Order matters.** Until this template is in the dashboard, Supabase sends its
own English e-mail with a link and no code. So: paste the template first, then
build the web app with `NEXT_PUBLIC_EMAIL_CODE_LOGIN=true` and the phone app with
`--dart-define=EMAIL_CODE_LOGIN=true`. Both are off by default.

### No links

The email carries the code and nothing to click: sellers distrust links in
email, and Brevo rewrites every link to its own tracking domain
(`*.sendibt3.com`), which looks like phishing. Keep it that way.

App versions older than 3.0.6 have no code box. A seller on one of those can
still confirm: sign in at `https://app.ecomsbd.com/sign-in` with the email and
password, enter the code there, then sign in on the phone.

### Prerequisites

- Custom SMTP (Brevo, sender `no-reply@ecomsbd.com`) under Authentication →
  Emails → SMTP Settings, and `ecomsbd.com` authenticated in Brevo (brevo-code
  TXT, `brevo1`/`brevo2._domainkey` CNAMEs with the Cloudflare proxy off,
  `_dmarc` TXT).
- Authentication → Sign In / Providers → Email → **Confirm email** on.
- Authentication → Rate Limits → emails per hour within Brevo's free 300/day.

- Authentication → Sign In / Providers → Email: **code length 8**, expiry 3600
  seconds, **minimum password length 8**. The login pages say these numbers.

### Bot check

The login page can show Cloudflare Turnstile before a sign-up, a code or a reset
link (`NEXT_PUBLIC_TURNSTILE_SITE_KEY`). Supabase's own switch for it
(Authentication → Attack Protection → CAPTCHA) asks for a token on **every**
password login too, and the phone apps people already have cannot send one: they
would be locked out. Leave that switch off until an app version that sends the
token has reached everybody.

### Checking a change

1. Use the dashboard's preview pane, then save.
2. Create an account on `https://app.ecomsbd.com/sign-in` with an inbox you can
   read. The email should come from `no-reply@ecomsbd.com` with the code in the
   subject and body.
3. Enter the code (Bangla digits work too). The workspace should open.
4. For the login code: log out, write the address, choose "Email me a code
   instead", and enter the code from the newest e-mail.

The logo is loaded from `https://ecomsbd.com/apple-icon.png`; keep that file
served by the web app.
