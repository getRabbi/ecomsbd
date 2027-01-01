'use client';

import { useEffect, useId, useRef, useState, type ReactNode, type Ref } from 'react';

import { inAppBrowser, chromeIntent, carryAddress, meantEmail, passwordLeft, type InApp } from '@/lib/login';
import { loginWords } from '@/lib/login-words';
import { useSession } from '@/lib/session';

import { useAddress } from './arrival';
import s from './login.module.css';

/** The boxes and buttons login, sign-up, code and reset share. */

export const fill = (text: string, values: Record<string, string>): string => text.replace(/\{(\w+)\}/g, (_all, key: string) => values[key] ?? '');

export function useWords() {
  const { locale } = useSession();
  const digits = (value: number | string) => (locale === 'bn' ? String(value).replace(/[0-9]/g, (d) => '০১২৩৪৫৬৭৮৯'[Number(d)]!) : String(value));
  return { t: loginWords[locale], locale, digits };
}

/** What happened. `bad` and the others differ in colour and in words, never in colour alone. */
export type Tone = 'bad' | 'warn' | 'info' | 'good';

export function Note({ tone, children }: { tone: Tone; children: ReactNode }) {
  return (
    <div className={s.note} data-tone={tone} role={tone === 'bad' ? 'alert' : 'status'}>
      {children}
    </div>
  );
}

/**
 * "Please wait 45 seconds", counting. A screen reader hears it once, not every second.
 */
export function Wait({ left }: { left: number }) {
  const { t, digits } = useWords();
  const [first] = useState(left);
  return (
    <div className={s.note} data-tone="warn">
      <span aria-hidden="true">{fill(t.wait, { n: digits(left) })}</span>
      <span className={s.unseen} role="alert">
        {fill(t.wait, { n: digits(first) })}
      </span>
    </div>
  );
}

/**
 * `post`: sent before the page's script runs, a form must not put a password into the address.
 * `tall`: on a phone it fills the page, so its buttons stand at the bottom.
 */
export function Form({ onSend, tall, children, ...rest }: { onSend: () => Promise<void>; tall?: boolean; children: ReactNode; ref?: Ref<HTMLFormElement>; 'data-testid'?: string }) {
  return (
    <form
      {...rest}
      method="post"
      className={s.form}
      data-tall={tall}
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        void onSend();
      }}
    >
      {children}
    </form>
  );
}

/** What a phone filled in, or quick fingers typed, before the page's script ran. */
function useEarlyText(id: string, onChange: (next: string) => void): void {
  const tell = useRef(onChange);
  useEffect(() => {
    const box = document.getElementById(id);
    if (box instanceof HTMLInputElement && box.value) tell.current(box.value);
  }, [id]);
}

/** What is missing stands under its box, and the box names it (D16). */
function Missing({ id, children }: { id: string; children: string | null }) {
  return children ? (
    <p id={id} className={s.missing} role="alert">
      {children}
    </p>
  ) : null;
}

export function EmailField({ value, onChange, problem, ref }: { value: string; onChange: (next: string) => void; problem: string | null; ref?: Ref<HTMLInputElement> }) {
  const { t } = useWords();
  const id = useId();
  useEarlyText(id, onChange);
  const meant = meantEmail(value);
  return (
    <div>
      <label htmlFor={id}>{t.email}</label>
      <input
        ref={ref}
        id={id}
        className={s.box}
        type="email"
        name="email"
        autoComplete="username"
        inputMode="email"
        autoCapitalize="none"
        spellCheck={false}
        aria-invalid={problem ? true : undefined}
        aria-describedby={problem ? `${id}-problem` : undefined}
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
      <Missing id={`${id}-problem`}>{problem}</Missing>
      {meant ? (
        <button type="button" className={s.meant} onClick={() => onChange(meant)}>
          {t.meant[0]}
          <strong>{meant}</strong>
          {t.meant[1]}
        </button>
      ) : null}
    </div>
  );
}

/** One password box with Show and Hide. A new password counts down what is missing (D23). */
export function PasswordField({
  value,
  onChange,
  problem,
  label,
  fresh = false,
  beside,
  ref,
}: {
  value: string;
  onChange: (next: string) => void;
  problem: string | null;
  label: string;
  fresh?: boolean;
  beside?: ReactNode;
  ref?: Ref<HTMLInputElement>;
}) {
  const { t, digits } = useWords();
  const id = useId();
  useEarlyText(id, onChange);
  const [shown, setShown] = useState(false);
  const left = passwordLeft(value);
  const described = [problem ? `${id}-problem` : null, fresh ? `${id}-left` : null].filter(Boolean).join(' ');
  return (
    <div>
      <div className={s.labels}>
        <label htmlFor={id}>{label}</label>
        {beside}
      </div>
      <div className={s.secret}>
        <input
          ref={ref}
          id={id}
          className={s.box}
          type={shown ? 'text' : 'password'}
          name="password"
          autoComplete={fresh ? 'new-password' : 'current-password'}
          autoCapitalize="none"
          spellCheck={false}
          aria-invalid={problem ? true : undefined}
          aria-describedby={described || undefined}
          value={value}
          onChange={(event) => onChange(event.target.value)}
        />
        <button type="button" aria-pressed={shown} aria-controls={id} onClick={() => setShown(!shown)}>
          {shown ? t.hide : t.show}
        </button>
      </div>
      {fresh ? (
        <p id={`${id}-left`} className={s.left} data-done={value && !left ? '' : undefined}>
          {!value ? t.atLeast : left ? fill(t.moreToGo, { n: digits(left) }) : t.longEnough}
        </p>
      ) : null}
      <Missing id={`${id}-problem`}>{problem}</Missing>
    </div>
  );
}

/** The main button: always alive. Only a wait that counts down holds it. */
export function Go({ children, held = false }: { children: ReactNode; held?: boolean }) {
  return (
    <button type="submit" className={held ? s.held : s.go} aria-disabled={held || undefined}>
      {children}
    </button>
  );
}

export function Plain({ children, onClick, held = false }: { children: ReactNode; onClick: () => void; held?: boolean }) {
  return (
    <button type="button" className={held ? s.held : s.plain} aria-disabled={held || undefined} onClick={held ? undefined : onClick}>
      {children}
    </button>
  );
}

export function Or() {
  const { t } = useWords();
  return (
    <p className={s.or}>
      <span>{t.or}</span>
    </p>
  );
}

function GoogleMark() {
  return (
    <svg width="20" height="20" viewBox="0 0 48 48" aria-hidden="true" focusable="false">
      <path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z" />
      <path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z" />
      <path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z" />
      <path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z" />
    </svg>
  );
}

const readInApp = (): string | null => {
  const inside = inAppBrowser(navigator.userAgent);
  return inside ? JSON.stringify(inside) : null;
};

/** The app this page was opened in, or null in a browser of its own. */
export function useInApp(): InApp | null {
  const inside = useAddress<string | null>(readInApp, null);
  return inside ? (JSON.parse(inside) as InApp) : null;
}

/**
 * Google and Apple. Inside Facebook, Messenger and Instagram the Google button gives way to the
 * way out of that app, with the page's role and destination in the link (D19).
 */
export function Providers({ onPick, last, role }: { onPick: (provider: 'google' | 'apple') => void; last: string | null; role: string | null }) {
  const { t, locale } = useWords();
  const inside = useInApp();
  const badge = (way: string) => (last === way ? <span className={s.last}>{t.lastTime}</span> : null);
  return (
    <div className={s.providers}>
      {inside ? (
        <>
          <Note tone="warn">
            <strong>{fill(t.inApp.title, { app: inside.app })}</strong>
            {t.inApp.line}
          </Note>
          {inside.android ? (
            <a className={s.go} href={chromeIntent(carryAddress(window.location.href, { role, lang: locale }))}>
              {t.inApp.chrome}
            </a>
          ) : null}
          <p className={s.small}>{inside.android ? t.inApp.android : t.inApp.iphone}</p>
        </>
      ) : (
        <div>
          <button type="button" className={s.google} onClick={() => onPick('google')}>
            <GoogleMark />
            {t.google}
          </button>
          {badge('google')}
        </div>
      )}
      <div>
        <button type="button" className={s.apple} onClick={() => onPick('apple')}>
          {t.apple}
        </button>
        {badge('apple')}
      </div>
    </div>
  );
}
