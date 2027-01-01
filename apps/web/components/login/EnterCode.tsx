'use client';

import { useId, useRef, useState, type FormEvent } from 'react';

import { botCheck } from '@/lib/bot-check';
import { CODE_LENGTH, codeFailure, isCodeComplete, MAX_CODE_LENGTH, normalizeCode, RESEND_COOLDOWN_SECONDS } from '@/lib/email-code';
import { aboutAddress, clock, isGmail, refusal } from '@/lib/login';
import type { SignupRole } from '@/lib/signup';
import { getSupabase } from '@/lib/supabase';

import { goTo } from './arrival';
import { Title } from './Frame';
import { fill, Go, Note, Plain, useWords, Wait } from './parts';
import { Steps } from './SignUp';
import { useCountdown, useRequest, useWhenOnline } from './use-request';
import s from './login.module.css';

/** The address a code went to. Kept in memory only: after a reload, logging in leads here again. */
export interface Pending {
  address: string;
  /** A new account's address, or a login without a password. */
  purpose: 'signup' | 'login';
  /** The password was right a moment ago, so the account is this person's (`oneLeft`). */
  known: boolean;
}

/** The code from the e-mail (D24): one box, Bangla digits, paste, filled in by the phone. */
export function EnterCode({ pending, role }: { pending: Pending; role: SignupRole | null }) {
  const { address, purpose, known } = pending;
  const { t, digits } = useWords();
  const { run } = useRequest();
  const [code, setCode] = useState('');
  const [problem, setProblem] = useState<string | null>(null);
  const [resent, setResent] = useState(false);
  const [offline, setOffline] = useState<'code' | 'resend' | null>(null);
  // One e-mail a minute is what Supabase allows, and one has just gone out.
  const [cooldown, startCooldown] = useCountdown(RESEND_COOLDOWN_SECONDS);
  const [wait, startWait] = useCountdown();
  const box = useRef<HTMLInputElement>(null);
  const id = useId();
  useWhenOnline(offline !== null, () => void (offline === 'resend' ? resend() : confirm()));

  function wrong(text: string) {
    setProblem(text);
    box.current?.focus();
  }

  async function confirm() {
    if (wait > 0) return;
    const token = normalizeCode(code);
    if (!isCodeComplete(token)) return wrong(fill(t.code.short, { n: digits(token.length) }));
    setProblem(null);
    setResent(false);
    setOffline(null);
    await run(async () => {
      const { error } = await getSupabase().auth.verifyOtp({ email: address, token, type: 'email' });
      // Logged in: the session moves the page on.
      if (!error) return;
      const why = refusal(error);
      if (why.kind === 'offline') return setOffline('code');
      if (why.kind === 'wait') return startWait(why.seconds);
      if (codeFailure(error) === 'invalid') {
        setCode('');
        wrong(t.code.wrong);
      } else {
        wrong(t.broken);
      }
    });
  }

  async function resend() {
    setProblem(null);
    setOffline(null);
    await run(async () => {
      const auth = getSupabase().auth;
      const { error } =
        purpose === 'login'
          ? await auth.signInWithOtp({ email: address, options: { shouldCreateUser: false, ...(await botCheck()) } })
          : await auth.resend({ type: 'signup', email: address, options: { emailRedirectTo: `${window.location.origin}/sign-in`, ...(await botCheck()) } });
      const answer = aboutAddress(error);
      if (answer !== 'sent' && answer.kind === 'offline') return setOffline('resend');
      if (answer !== 'sent' && answer.kind === 'wait') return startWait(answer.seconds);
      // The same answer whether or not a code was due: no account is revealed.
      setResent(true);
      startCooldown(RESEND_COOLDOWN_SECONDS);
    });
  }

  const around = purpose === 'login' ? t.code.sentIf : t.code.sent;
  return (
    <>
      {purpose === 'signup' ? <Steps at={1} role={role} /> : null}
      <Title
        moved
        line={
          <>
            {around[0]}
            <strong>{address}</strong>
            {around[1]}{' '}
            <button type="button" className={s.link} onClick={() => goTo(purpose === 'signup' && !known ? 'signup' : 'login')}>
              {t.code.change}
            </button>
          </>
        }
      >
        {t.code.title}
      </Title>
      {known ? <Note tone="info">{t.code.oneLeft}</Note> : null}
      <form
        className={s.form}
        noValidate
        onSubmit={(event: FormEvent) => {
          event.preventDefault();
          void confirm();
        }}
      >
        <div>
          <label htmlFor={id}>{t.code.label}</label>
          <input
            ref={box}
            id={id}
            className={`${s.box} ${s.code}`}
            type="text"
            inputMode="numeric"
            autoComplete="one-time-code"
            aria-invalid={problem ? true : undefined}
            aria-describedby={problem ? `${id}-problem` : `${id}-help`}
            /* Room for spaces and dashes in a pasted code; they are taken out below. */
            maxLength={MAX_CODE_LENGTH + CODE_LENGTH}
            value={code}
            onChange={(event) => {
              setCode(normalizeCode(event.target.value));
              setProblem(null);
            }}
          />
          {problem ? (
            <p id={`${id}-problem`} className={s.missing} role="alert">
              {problem}
            </p>
          ) : null}
        </div>
        {wait > 0 ? <Wait left={wait} /> : null}
        {offline ? <Note tone="warn">{navigator.onLine ? t.noAnswer : t.offline}</Note> : null}
        {resent ? <Note tone="good">{t.code.againDone}</Note> : null}
        <Go held={wait > 0}>
          {purpose === 'login' ? t.code.login : t.code.confirm}
          {wait > 0 ? ` · ${digits(clock(wait))}` : null}
        </Go>
      </form>
      <div className={s.pair}>
        {isGmail(address) ? (
          <a className={s.plain} href="https://mail.google.com/" target="_blank" rel="noopener noreferrer">
            {t.code.gmail}
          </a>
        ) : null}
        <Plain held={cooldown > 0} onClick={() => void resend()}>
          {cooldown > 0 ? fill(t.code.againIn, { n: digits(cooldown) }) : t.code.again}
        </Plain>
      </div>
      <div className={s.help} id={`${id}-help`}>
        <strong>{t.code.nothing}</strong>
        <ul>
          <li>{t.code.spam}</li>
          {purpose === 'signup' && !known ? (
            <li>
              {t.code.exists}{' '}
              <button type="button" className={s.link} onClick={() => goTo('login')}>
                {t.signup.login}
              </button>
            </li>
          ) : null}
        </ul>
      </div>
      {purpose === 'login' ? <Plain onClick={() => goTo('login')}>{t.code.usePassword}</Plain> : null}
    </>
  );
}
