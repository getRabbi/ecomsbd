'use client';

import { useRouter } from 'next/navigation';
import { useRef, useState, type FormEvent } from 'react';

import { Glyph } from '@/components/site/glyphs';
import { api } from '@/lib/api';
import { passwordLeft, refusal } from '@/lib/login';
import { rememberedKind, workspaceKind, type Me } from '@/lib/me';
import { homeHref } from '@/lib/nav';
import { landingFor, signupRole } from '@/lib/signup';
import { useSession } from '@/lib/session';
import { getSupabase } from '@/lib/supabase';

import { Title } from './Frame';
import { Forgot } from './Forgot';
import { Go, Note, PasswordField, useWords } from './parts';
import { useRequest, useWhenOnline } from './use-request';
import s from './login.module.css';

/** D27: a seller goes on to the shop, a creator to the studio. Asks the API only in a new browser. */
async function firstPage(intent: unknown): Promise<string> {
  const known = rememberedKind();
  if (known) return homeHref(known);
  const role = signupRole(intent);
  if (role) return landingFor(role);
  try {
    const me = await api.get<Me>('/me');
    const own = me.tenants.find((shop) => shop.id === (me.tenant_id ?? me.last_tenant_id)) ?? me.tenants[0];
    return homeHref(own ? workspaceKind(own) : 'SELLER');
  } catch {
    return landingFor(null);
  }
}

/** Opened from the e-mail's link: read before Supabase takes the code out of the address. */
const cameWithLink = typeof window !== 'undefined' && /[?&#](code|error|error_code|access_token)=/.test(`${window.location.search}${window.location.hash}`);

/**
 * Where the link from the e-mail lands. Supabase exchanges it as the page loads and reports
 * `PASSWORD_RECOVERY`; only then is a new password taken. A session that happens to open this
 * page has proved nothing about the inbox, and a link opened in another browser cannot be
 * exchanged: both are offered a fresh link instead.
 */
export function NewPassword() {
  const router = useRouter();
  const { session, loading, recovery, endRecovery } = useSession();
  const { t } = useWords();
  const { run } = useRequest();
  const [password, setPassword] = useState('');
  const [others, setOthers] = useState(true);
  const [problem, setProblem] = useState<string | null>(null);
  const [failure, setFailure] = useState<'offline' | 'other' | null>(null);
  const [done, setDone] = useState<'seller' | 'creator' | 'other' | null>(null);
  const [asked, setAsked] = useState<string | null>(null);
  const [wantsLink, setWantsLink] = useState(false);
  const box = useRef<HTMLInputElement>(null);
  useWhenOnline(failure === 'offline', () => void save());

  const address = session?.user.email ?? '';

  async function save() {
    if (passwordLeft(password)) {
      setProblem(t.tooShort);
      box.current?.focus();
      return;
    }
    setProblem(null);
    setFailure(null);
    await run(async () => {
      const auth = getSupabase().auth;
      const { error } = await auth.updateUser({ password });
      // The password this account already has is as good as a new one.
      if (error && error.code !== 'same_password') {
        const why = refusal(error).kind;
        if (why === 'weak') {
          setProblem(t.weak);
          box.current?.focus();
        } else {
          setFailure(why === 'offline' ? 'offline' : 'other');
        }
        return;
      }
      // This browser stays in; every other one has to know the new password.
      if (others) await auth.signOut({ scope: 'others' });
      const land = await firstPage(session?.user.user_metadata?.signup_intent);
      setDone(land === '/studio' ? 'creator' : land === '/home' ? 'seller' : 'other');
      endRecovery();
      router.replace(land);
    });
  }

  if (done) {
    return (
      <>
        <span className={s.done}>
          <Glyph name="check" size={28} />
        </span>
        <Title moved line={t.opening[done]}>
          {t.fresh.done}
        </Title>
      </>
    );
  }

  if (loading) return <p role="status">…</p>;

  if (!session || !recovery || wantsLink) {
    return (
      <Forgot
        email={asked ?? address}
        setEmail={setAsked}
        moved={wantsLink}
        title={cameWithLink || wantsLink ? undefined : t.fresh.title}
        note={cameWithLink && !recovery ? <Note tone="warn">{t.fresh.oldTitle}</Note> : null}
        onLogin={session ? undefined : () => router.push('/sign-in')}
      />
    );
  }

  return (
    <>
      <Title
        moved={false}
        line={
          address ? (
            <>
              {t.fresh.for[0]}
              <strong>{address}</strong>
              {t.fresh.for[1]}
            </>
          ) : undefined
        }
      >
        {t.fresh.title}
      </Title>
      <form
        className={s.form}
        noValidate
        onSubmit={(event: FormEvent) => {
          event.preventDefault();
          void save();
        }}
      >
        {/* Password managers save the new password under this address. */}
        <input type="email" name="email" autoComplete="username" value={address} readOnly hidden />
        <PasswordField ref={box} fresh label={t.fresh.label} value={password} onChange={setPassword} problem={problem} />
        <label className={s.check}>
          <input type="checkbox" checked={others} onChange={(event) => setOthers(event.target.checked)} />
          {t.fresh.others}
        </label>
        {failure ? <Note tone={failure === 'offline' ? 'warn' : 'bad'}>{failure === 'other' ? t.broken : navigator.onLine ? t.noAnswer : t.offline}</Note> : null}
        <Go>{t.fresh.go}</Go>
      </form>
      <p className={s.small}>
        {t.fresh.old}{' '}
        <button type="button" className={s.link} onClick={() => setWantsLink(true)}>
          {t.fresh.ask}
        </button>
      </p>
    </>
  );
}
