'use client';

import { useRef, useState, type FormEvent, type ReactNode } from 'react';

import { botCheck } from '@/lib/bot-check';
import { config } from '@/lib/config';
import { aboutAddress, clock, emailOk, isGmail, type Refusal } from '@/lib/login';
import { getSupabase } from '@/lib/supabase';

import { Title } from './Frame';
import { EmailField, Go, Note, Plain, useWords, Wait } from './parts';
import { useCountdown, useRequest, useWhenOnline } from './use-request';
import s from './login.module.css';

/** Ask for the link to a new password. The answer is the same for every address. */
export function Forgot({
  email,
  setEmail,
  moved,
  onLogin,
  onCode,
  title,
  note,
}: {
  email: string;
  setEmail: (next: string) => void;
  moved: boolean;
  /** Absent for somebody who is logged in and only changes the password. */
  onLogin?: () => void;
  /** Log in with a code instead; absent where nobody is logging in. */
  onCode?: () => void;
  title?: string;
  note?: ReactNode;
}) {
  const { t, digits } = useWords();
  const { run } = useRequest();
  const [problem, setProblem] = useState<string | null>(null);
  const [failure, setFailure] = useState<Refusal['kind'] | null>(null);
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [wait, startWait] = useCountdown();
  const box = useRef<HTMLInputElement>(null);
  useWhenOnline(failure === 'offline', () => void send());

  async function send() {
    if (wait > 0) return;
    if (!emailOk(email)) {
      setProblem(t.fullEmail);
      box.current?.focus();
      return;
    }
    setProblem(null);
    setFailure(null);
    await run(async () => {
      const address = email.trim();
      const { error } = await getSupabase().auth.resetPasswordForEmail(address, {
        redirectTo: `${window.location.origin}/reset-password`,
        ...(await botCheck()),
      });
      const answer = aboutAddress(error);
      if (answer === 'sent') return setSentTo(address);
      if (answer.kind === 'badEmail') {
        setProblem(t.fullEmail);
        box.current?.focus();
        return;
      }
      if (answer.kind === 'wait') startWait(answer.seconds);
      setFailure(answer.kind);
    });
  }

  if (sentTo) {
    return (
      <>
        <Title
          moved
          line={
            <>
              {t.reset.sentIf[0]}
              <strong>{sentTo}</strong>
              {t.reset.sentIf[1]}
            </>
          }
        >
          {t.reset.sentTitle}
        </Title>
        {isGmail(sentTo) ? (
          <a className={s.go} href="https://mail.google.com/" target="_blank" rel="noopener noreferrer">
            {t.code.gmail}
          </a>
        ) : null}
        <Plain onClick={() => setSentTo(null)}>{t.reset.another}</Plain>
        <p className={s.small}>{t.reset.same}</p>
      </>
    );
  }

  return (
    <>
      <Title moved={moved} line={t.reset.line}>
        {title ?? t.reset.title}
      </Title>
      {note}
      <form
        className={s.form}
        noValidate
        onSubmit={(event: FormEvent) => {
          event.preventDefault();
          void send();
        }}
      >
        <EmailField ref={box} value={email} onChange={setEmail} problem={problem} />
        {wait > 0 ? <Wait left={wait} /> : null}
        {failure === 'offline' ? <Note tone="warn">{navigator.onLine ? t.noAnswer : t.offline}</Note> : null}
        <Go held={wait > 0}>{wait > 0 ? `${t.reset.go} · ${digits(clock(wait))}` : t.reset.go}</Go>
      </form>
      {config.emailCodeLogin && onCode ? (
        <div className={s.help}>
          <strong>{t.reset.hurry}</strong> {t.reset.hurryLine}
          <p>
            <button type="button" className={s.link} onClick={onCode}>
              {t.emailMe}
            </button>
          </p>
        </div>
      ) : null}
      {onLogin ? (
        <p className={s.center}>
          <button type="button" className={s.link} onClick={onLogin}>
            {t.reset.back}
          </button>
        </p>
      ) : null}
    </>
  );
}
