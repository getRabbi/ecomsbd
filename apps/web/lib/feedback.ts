/**
 * "Feedback pathan" (launch run 19): `POST /v1/feedback`, any member.
 * The text and an optional PNG/JPEG screenshot (≤ 2 MB); the page fills in the
 * app version, the platform (`web`) and the screen it was opened from.
 *
 * Same meaning as the phone's `fb.*` strings.
 */

/** `web-<package.json version>`; the page passes the bundled version in. */
export function webAppVersion(version: string): string {
  return `web-${version}`;
}
export const MAX_FEEDBACK_TEXT = 2000;
export const MIN_FEEDBACK_TEXT = 3;
export const MAX_SCREENSHOT_BYTES = 2 * 1024 * 1024;

/** The screen a seller came from (`?from=/orders`), if it is one of ours. */
export function feedbackScreen(from: string | null | undefined): string | null {
  if (!from) return null;
  const path = from.split('?')[0]?.split('#')[0] ?? '';
  return /^\/[A-Za-z0-9_./\-[\]]{0,79}$/.test(path) ? path : null;
}

export type FeedbackProblem = 'TOO_SHORT' | 'TOO_LONG' | 'NOT_AN_IMAGE' | 'TOO_LARGE' | null;

/** What the form says before sending; the API checks again. */
export function feedbackProblem(text: string, file: { type: string; size: number } | null): FeedbackProblem {
  const length = text.trim().length;
  if (length < MIN_FEEDBACK_TEXT) return 'TOO_SHORT';
  if (length > MAX_FEEDBACK_TEXT) return 'TOO_LONG';
  if (file) {
    if (!['image/png', 'image/jpeg'].includes(file.type)) return 'NOT_AN_IMAGE';
    if (file.size > MAX_SCREENSHOT_BYTES) return 'TOO_LARGE';
  }
  return null;
}

export function feedbackForm(
  text: string,
  screen: string | null,
  file: Blob | null,
  appVersion: string,
): FormData {
  const form = new FormData();
  form.set('text', text.trim());
  form.set('platform', 'web');
  form.set('app_version', appVersion);
  if (screen) form.set('screen', screen);
  if (file) form.set('screenshot', file);
  return form;
}

export const feedbackEn = {
  'nav.feedback': 'Send feedback',
  'fb.subtitle': 'Tell the ecomsbd team what is wrong or what you need. We read every one.',
  'fb.label': 'Your feedback',
  'fb.placeholder': 'What happened, and what did you expect?',
  'fb.screenshot': 'Screenshot (optional, PNG or JPEG, up to 2 MB)',
  'fb.attached': 'Sent with it: app version {version} and the page you came from.',
  'fb.send': 'Send feedback',
  'fb.sent': 'Thank you. Your reference: {reference}',
  'fb.p.TOO_SHORT': 'Write a few words first.',
  'fb.p.TOO_LONG': 'Keep it under 2000 characters.',
  'fb.p.NOT_AN_IMAGE': 'The screenshot must be a PNG or JPEG image.',
  'fb.p.TOO_LARGE': 'The screenshot is larger than 2 MB.',
} as const;

export type FeedbackKey = keyof typeof feedbackEn;

export const feedbackBn: Record<FeedbackKey, string> = {
  'nav.feedback': 'ফিডব্যাক পাঠান',
  'fb.subtitle': 'কী সমস্যা হচ্ছে বা কী দরকার, ecomsbd টিমকে জানান। আমরা প্রতিটি পড়ি।',
  'fb.label': 'আপনার ফিডব্যাক',
  'fb.placeholder': 'কী হয়েছে, আর আপনি কী আশা করেছিলেন?',
  'fb.screenshot': 'স্ক্রিনশট (ইচ্ছা হলে, PNG বা JPEG, ২ MB পর্যন্ত)',
  'fb.attached': 'সাথে যাবে: অ্যাপ ভার্সন {version} এবং যে পেজ থেকে এসেছেন।',
  'fb.send': 'ফিডব্যাক পাঠান',
  'fb.sent': 'ধন্যবাদ। আপনার রেফারেন্স: {reference}',
  'fb.p.TOO_SHORT': 'আগে কয়েকটি কথা লিখুন।',
  'fb.p.TOO_LONG': '২০০০ অক্ষরের মধ্যে লিখুন।',
  'fb.p.NOT_AN_IMAGE': 'স্ক্রিনশটটি PNG বা JPEG ছবি হতে হবে।',
  'fb.p.TOO_LARGE': 'স্ক্রিনশটটি ২ MB-এর বেশি বড়।',
};
