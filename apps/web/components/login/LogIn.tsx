'use client';

import { useRef, useState, type FormEvent } from 'react';

import { botCheck } from '@/lib/bot-check';
import { config } from '@/lib/config';
import { translate } from '@/lib/i18n';
import { aboutAddress, clock, emailOk, refusal, TRIES_BEFORE_HELP, type Refusal } from '@/lib/login';
import { pageName } from '@/lib/nav';
import { getSupabase } from '@/lib/supabase';

import { cameExpired, cameWithError, goTo, lastWay, queryNext, queryRole, stashRole, triedWay, tryWay, useAddress } from './arrival';
import { Title } from './Frame';
import { EmailField, fill, Go, Note, Or, PasswordField, Plain, Providers, useWords, Wait } from './parts';
import { leaveFor } from './use-provider';
import { useCountdown, useRequest, useWhenOnline } from './use-request';
import s from './login.module.css';

export interface Shared {
  email: string;
  setEmail: (next: string) => void;
  password: string;
  setPassword: (next: string) => void;
  /** The step changed in this visit: its heading takes the focus. */
  moved: boolean;
}

type Problem = { box: 'email' | 'password'; text: string };

/** On a phone the button is far below the note that answers it. */
const intoView = (note: HTMLElement | null) => note?.scrollIntoView({ block: 'center' });

/**
 * Log in. The answer to a wrong try never says which part was wrong, nor that an account
 * exists; after three of them Google and the code come first (D18).
 */
export function LogIn({
  email,
  setEmail,
  password,
  setPassword,
  moved,
  onCode,
}: Shared & { onCode: (purpose: 'login' | 'signup', address: string, known: boolean) => void }) {
  const { t, locale, digits } = useWords();
  const { run } = useRequest();
  const [problem, setProblem] = useState<Problem | null>(null);
  const [failure, setFailure] = useState<Refusal['kind'] | 'stopped' | null>(null);
  const [tries, setTries] = useState(0);
  const [wait, startWait] = useCountdown();
  const again = useRef<() => void>(() => {});
  const emailBox = useRef<HTMLInputElement>(null);
  const passwordBox = useRef<HTMLInputElement>(null);

  const last = useAddress<string | null>(lastWay, null);
  const expired = useAddress(cameExpired, false);
  const stopped = useAddress(cameWithError, false);
  const tried = useAddress<string | null>(triedWay, null);
  const next = useAddress<string | null>(queryNext, null);
  const role = useAddress<string | null>(queryRole, null);
  useWhenOnline(failure === 'offline', () => again.current());

  const helpFirst = tries >= TRIES_BEFORE_HELP;
  const codes = config.emailCodeLogin;

  function missing(found: Problem) {
    setProblem(found);
    (found.box === 'email' ? emailBox : passwordBox).current?.focus();
  }

  function told(why: Refusal) {
    if (why.kind === 'wait') startWait(why.seconds);
    setFailure(why.kind);
  }

  async function logIn() {
    if (wait > 0) return;
    if (!emailOk(email)) return missing({ box: 'email', text: t.fullEmail });
    if (!password) return missing({ box: 'password', text: codes ? t.login.noPasswordCode : t.login.noPassword });
    setProblem(null);
    setFailure(null);
    again.current = () => void logIn();
    await run(async () => {
      const address = email.trim();
      tryWay('password');
      stashRole(queryRole());
      const { error } = await getSupabase().auth.signInWithPassword({ email: address, password, options: await botCheck() });
      // Nobody is thanked here: the session moves the page on.
      if (!error) return;
      const why = refusal(error);
      if (why.kind === 'unconfirmed') {
        // Said only after the password matched, so it tells the account's owner. A new code goes out.
        await getSupabase().auth.resend({ type: 'signup', email: address, options: await botCheck() });
        onCode('signup', address, true);
        return;
      }
      if (why.kind === 'mismatch') setTries((count) => count + 1);
      told(why);
    });
  }

  async function emailCode() {
    if (!emailOk(email)) return missing({ box: 'email', text: email.trim() ? t.fullEmail : t.login.emailFirst });
    setProblem(null);
    setFailure(null);
    again.current = () => void emailCode();
    await run(async () => {
      const address = email.trim();
      tryWay('code');
      stashRole(queryRole());
      const { error } = await getSupabase().auth.signInWithOtp({ email: address, options: { shouldCreateUser: false, ...(await botCheck()) } });
      const answer = aboutAddress(error);
      if (answer === 'sent') onCode('login', address, false);
      else told(answer);
    });
  }

  async function provider(name: 'google' | 'apple') {
    setProblem(null);
    setFailure(null);
    again.current = () => void provider(name);
    await run(async () => setFailure(await leaveFor(name)));
  }

  const page = next ? pageName(next) : null;
  const words: Partial<Record<NonNullable<typeof failure>, string>> = {
    mismatch: t.login.mismatch,
    badEmail: t.login.mismatch,
    offline: typeof navigator !== 'undefined' && navigator.onLine ? t.noAnswer : t.offline,
    other: t.broken,
    mailWait: t.broken,
  };
  const providerStopped = failure === 'stopped' || (stopped && failure === null);

  return (
    <>
      <Title moved={moved}>{t.login.title}</Title>
      {expired ? (
        <Note tone="info">{page ? fill(t.login.endedAt, { page: translate(locale, page) }) : t.login.ended}</Note>
      ) : null}
      {providerStopped ? <Note tone="warn">{tried === 'apple' ? t.login.appleStopped : t.login.googleStopped}</Note> : null}
      {helpFirst && failure === 'mismatch' ? (
        <div ref={intoView}>
          <Note tone="bad">{t.login.still}</Note>
        </div>
      ) : null}
      <Providers onPick={(name) => void provider(name)} last={last} role={role} />
      {helpFirst && codes ? <Plain onClick={() => void emailCode()}>{t.emailMe}</Plain> : null}
      <Or />
      <form
        className={s.form}
        noValidate
        onSubmit={(event: FormEvent) => {
          event.preventDefault();
          void logIn();
        }}
      >
        <EmailField ref={emailBox} value={email} onChange={setEmail} problem={problem?.box === 'email' ? problem.text : null} />
        <PasswordField
          ref={passwordBox}
          label={t.login.password}
          value={password}
          onChange={setPassword}
          problem={problem?.box === 'password' ? problem.text : null}
          beside={
            <button type="button" className={s.link} onClick={() => goTo('reset')}>
              {t.login.forgot}
            </button>
          }
        />
        {wait > 0 ? <Wait left={wait} /> : null}
        {failure && failure !== 'wait' && !(helpFirst && failure === 'mismatch') && words[failure] ? (
          <Note tone={failure === 'offline' ? 'warn' : 'bad'}>{words[failure]}</Note>
        ) : null}
        <Go held={wait > 0}>{wait > 0 ? fill(t.login.goIn, { time: digits(clock(wait)) }) : t.login.go}</Go>
        {codes && !helpFirst ? (
          <div className={s.providers}>
            <div>
              <Plain onClick={() => void emailCode()}>{t.login.codeInstead}</Plain>
              {last === 'code' ? <span className={s.last}>{t.lastTime}</span> : null}
            </div>
          </div>
        ) : null}
      </form>
      <p className={s.center}>
        {t.login.isNew}{' '}
        <button type="button" className={s.link} onClick={() => goTo('signup')}>
          {t.login.create}
        </button>
      </p>
    </>
  );
}
