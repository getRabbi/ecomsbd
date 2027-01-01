import { config } from './config.ts';

/**
 * D28: an invisible bot check (Cloudflare Turnstile) before sign-up, a code or a reset link.
 * Without `NEXT_PUBLIC_TURNSTILE_SITE_KEY` nothing is loaded and nothing is sent. Supabase
 * checks the answer, so the key does something only once its CAPTCHA setting is on; that
 * setting also asks for an answer on a password login, which is why login sends one too.
 */

interface Turnstile {
  render: (into: HTMLElement, options: Record<string, unknown>) => string;
  remove: (id: string) => void;
}

const SCRIPT = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';
const PATIENCE_MS = 15_000;
let loading: Promise<Turnstile | null> | null = null;

function load(): Promise<Turnstile | null> {
  loading ??= new Promise((resolve) => {
    const script = document.createElement('script');
    script.src = SCRIPT;
    script.async = true;
    script.onload = () => resolve((window as unknown as { turnstile?: Turnstile }).turnstile ?? null);
    script.onerror = () => {
      loading = null;
      resolve(null);
    };
    document.head.append(script);
  });
  return loading;
}

/** `{ captchaToken }` for a Supabase call, or nothing. It never stands in the way by itself. */
export async function botCheck(): Promise<{ captchaToken?: string }> {
  if (!config.turnstileSiteKey) return {};
  const turnstile = await load();
  if (!turnstile) return {};
  return new Promise((resolve) => {
    const box = document.createElement('div');
    document.body.append(box);
    let id: string | null = null;
    const done = (captchaToken?: string) => {
      window.clearTimeout(timer);
      if (id) turnstile.remove(id);
      box.remove();
      resolve(captchaToken ? { captchaToken } : {});
    };
    const timer = window.setTimeout(done, PATIENCE_MS);
    id = turnstile.render(box, {
      sitekey: config.turnstileSiteKey,
      size: 'invisible',
      callback: done,
      'error-callback': () => done(),
    });
  });
}
