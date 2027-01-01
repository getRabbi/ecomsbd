'use client';

import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';

import { botCheck } from '@/lib/bot-check';
import { LEGAL } from '@/lib/legal-paths';
import { aboutSignUp, clock, emailOk, passwordLeft, type Refusal } from '@/lib/login';
import type { SignupRole } from '@/lib/signup';
import { getSupabase } from '@/lib/supabase';

import { beaconSignupStarted, goTo, keepShopCode, lastWay, queryShopCode, stashRole, tryWay, useAddress } from './arrival';
import { Picture, Title } from './Frame';
import type { Shared } from './LogIn';
import { EmailField, Form, Go, Note, Or, PasswordField, Providers, useWords, Wait } from './parts';
import { leaveFor } from './use-provider';
import { useCountdown, useRequest, useWhenOnline } from './use-request';
import s from './login.module.css';

/** Account, e-mail, shop or page: where somebody is on the way in. */
export function Steps({ at, role }: { at: 0 | 1 | 2; role: SignupRole | null }) {
  const { t } = useWords();
  const names = [t.signup.account, t.signup.yourEmail, t.signup.last[role ?? 'none']];
  return (
    <ol className={s.steps} aria-label={t.signup.steps}>
      {names.map((name, index) => (
        <li key={name} aria-current={index === at ? 'step' : undefined} data-done={index < at ? '' : undefined}>
          {name}
        </li>
      ))}
    </ol>
  );
}

type Problem = { box: 'role' | 'email' | 'password'; text: string };

/** Create an account: who you are first (D21), then Google, Apple or an address and a password. */
export function SignUp({
  email,
  setEmail,
  password,
  setPassword,
  moved,
  role,
  setRole,
  onCode,
}: Shared & { role: SignupRole | null; setRole: (role: SignupRole) => void; onCode: (purpose: 'signup', address: string, known: boolean) => void }) {
  const { t, locale, digits } = useWords();
  const { run } = useRequest();
  const [problem, setProblem] = useState<Problem | null>(null);
  const [failure, setFailure] = useState<Refusal['kind'] | 'stopped' | null>(null);
  const [wait, startWait] = useCountdown();
  const again = useRef<() => void>(() => {});
  const roleBox = useRef<HTMLInputElement>(null);
  const emailBox = useRef<HTMLInputElement>(null);
  const passwordBox = useRef<HTMLInputElement>(null);
  const last = useAddress<string | null>(lastWay, null);
  const shopCode = useAddress<string | null>(queryShopCode, null);
  useWhenOnline(failure === 'offline', () => again.current());

  useEffect(() => {
    if (shopCode) keepShopCode(shopCode);
  }, [shopCode]);

  function missing(found: Problem) {
    setProblem(found);
    ({ role: roleBox, email: emailBox, password: passwordBox })[found.box].current?.focus();
  }

  async function create() {
    if (wait > 0) return;
    if (!role) return missing({ box: 'role', text: t.signup.noRole });
    if (!emailOk(email)) return missing({ box: 'email', text: t.fullEmail });
    if (passwordLeft(password)) return missing({ box: 'password', text: t.tooShort });
    setProblem(null);
    setFailure(null);
    again.current = () => void create();
    await run(async () => {
      const address = email.trim();
      stashRole(role);
      tryWay('password');
      beaconSignupStarted(role, locale);
      const { data, error } = await getSupabase().auth.signUp({
        email: address,
        password,
        options: {
          emailRedirectTo: `${window.location.origin}/sign-in`,
          // WP-S4: kept with the account, so the role survives the e-mail round trip.
          data: { signup_intent: role },
          ...(await botCheck()),
        },
      });
      const answer = aboutSignUp(error);
      if (answer === 'sent') {
        // The same step for a new address and for one that has an account already.
        if (!data.session) onCode('signup', address, false);
      } else if (answer.kind === 'weak') {
        missing({ box: 'password', text: t.weak });
      } else if (answer.kind === 'badEmail') {
        missing({ box: 'email', text: t.fullEmail });
      } else {
        if (answer.kind === 'wait') startWait(answer.seconds);
        setFailure(answer.kind);
      }
    });
  }

  async function provider(name: 'google' | 'apple') {
    if (!role) return missing({ box: 'role', text: t.signup.noRole });
    setProblem(null);
    setFailure(null);
    again.current = () => void provider(name);
    await run(async () => {
      stashRole(role);
      beaconSignupStarted(role, locale);
      setFailure(await leaveFor(name));
    });
  }

  function pick(value: SignupRole) {
    setRole(value);
    if (problem?.box === 'role') setProblem(null);
  }

  // The sentence under a box is about what stood there.
  const typed = (set: (next: string) => void) => (next: string) => {
    set(next);
    setProblem(null);
  };

  return (
    <>
      <Steps at={0} role={role} />
      <Title moved={moved}>{t.signup.title}</Title>
      {shopCode ? (
        <Note tone="good">
          <strong>{t.signup.invited}</strong> {t.signup.invitedKept}
        </Note>
      ) : null}
      <fieldset className={s.roles} data-testid="signup-role" aria-describedby={problem?.box === 'role' ? 'role-problem' : undefined}>
        <legend>{t.signup.role}</legend>
        <div>
          {(['seller', 'creator'] as const).map((value, index) => (
            <label key={value}>
              <Picture name={value === 'seller' ? 'arif' : 'samira'} width={293} height={291} />
              <span>
                <input ref={index === 0 ? roleBox : undefined} type="radio" name="signup-role" value={value} checked={role === value} onChange={() => pick(value)} />
                <span>
                  <strong>{t.signup[value].title}</strong>
                  <span>{t.signup[value].line}</span>
                </span>
              </span>
            </label>
          ))}
        </div>
        {problem?.box === 'role' ? (
          <p id="role-problem" className={s.missing} role="alert">
            {problem.text}
          </p>
        ) : null}
      </fieldset>
      {failure === 'stopped' ? <Note tone="warn">{t.login.googleStopped}</Note> : null}
      <Providers onPick={(name) => void provider(name)} last={last} role={role} />
      <Or />
      <Form onSend={create}>
        <EmailField ref={emailBox} value={email} onChange={typed(setEmail)} problem={problem?.box === 'email' ? problem.text : null} />
        <PasswordField ref={passwordBox} fresh label={t.signup.password} value={password} onChange={typed(setPassword)} problem={problem?.box === 'password' ? problem.text : null} />
        {wait > 0 ? <Wait left={wait} /> : null}
        {failure === 'offline' ? <Note tone="warn">{navigator.onLine ? t.noAnswer : t.offline}</Note> : null}
        {failure === 'other' || failure === 'mismatch' ? <Note tone="bad">{t.broken}</Note> : null}
        <Go held={wait > 0}>{wait > 0 ? `${t.signup.go} · ${digits(clock(wait))}` : t.signup.go}</Go>
        <p className={s.small} data-testid="signup-terms">
          {t.signup.agree[0]}
          <Link prefetch={false} href={LEGAL.terms[locale]}>{t.signup.terms}</Link>
          {t.signup.agree[1]}
          <Link prefetch={false} href={LEGAL.privacy[locale]}>{t.signup.privacy}</Link>
          {t.signup.agree[2]}
        </p>
      </Form>
      <p className={s.center}>
        {t.signup.have}{' '}
        <button type="button" className={s.link} onClick={() => goTo('login')}>
          {t.signup.login}
        </button>
      </p>
    </>
  );
}
