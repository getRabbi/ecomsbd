'use client';

import { useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';

import { clearNext, goTo, hasMoved, keepWay, queryRole, readNext, readRole, readStep, stashRole, useAddress } from '@/components/login/arrival';
import { EnterCode, type Pending } from '@/components/login/EnterCode';
import { Forgot } from '@/components/login/Forgot';
import { Frame, Title, type Aside } from '@/components/login/Frame';
import { LogIn } from '@/components/login/LogIn';
import { Note, Plain, useWords } from '@/components/login/parts';
import { SignUp } from '@/components/login/SignUp';
import { useRequest } from '@/components/login/use-request';
import { api } from '@/lib/api';
import { startWorkspace } from '@/lib/boot';
import type { Step } from '@/lib/login';
import type { LoginWords } from '@/lib/login-words';
import { readyKey, rememberedKind } from '@/lib/me';
import { homeHref } from '@/lib/nav';
import { readPref } from '@/lib/prefs';
import { useSession } from '@/lib/session';
import { landingFor, signupRole, type SignupRole } from '@/lib/signup';

/** R2 R1: tell the API the role picked at sign-up; false when it could not be saved. */
async function saveIntent(intent: SignupRole): Promise<boolean> {
  try {
    await api.put('/me/signup-intent', { role: intent });
    return true;
  } catch {
    return false;
  }
}

function asideFor(step: Step, purpose: Pending['purpose'] | undefined, role: SignupRole | null, words: LoginWords['aside']): Aside {
  if (step === 'reset') return { picture: 'nabil', ...words.safe, help: true };
  if (step === 'login' || purpose === 'login') return { picture: 'farah-large', ...words.login };
  const after = role === 'seller' ? words.nextSeller : role === 'creator' ? words.nextCreator : words.nextNone;
  const coding = step === 'verify';
  return { picture: 'maya', title: words.next, items: coding ? after : [words.nextCode, ...after], foot: coding ? words.nextFootCode : words.nextFoot, numbered: true };
}

/**
 * Log in, create an account, type a code or ask for a new password, all with Supabase: the same
 * identity the phone app uses, so one account works on both, and the JWT is the one FastAPI
 * verifies. Each step is a file in `components/login`; this page holds what they share and
 * decides where a person lands. Nothing about a shop is read here.
 */
export default function SignInPage() {
  const router = useRouter();
  const { session, loading } = useSession();
  const { t } = useWords();
  const { run } = useRequest();

  const asked = useAddress<Step>(readStep, 'login');
  const moved = useAddress(hasMoved, false);
  const linkedRole = useAddress<SignupRole | null>(queryRole, null);
  const [pickedRole, setRole] = useState<SignupRole | null>(null);
  const role = pickedRole ?? linkedRole;
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [pending, setPending] = useState<Pending | null>(null);
  // The address a code went to is not stored: after a reload, logging in leads there again.
  const step: Step = asked === 'verify' && !pending ? 'login' : asked;
  /** Where the person lands; `unsaved` is a role the API does not have yet: try again, never guess. */
  const [landing, setLanding] = useState<{ land: string; unsaved: SignupRole | null } | null>(null);

  useEffect(() => {
    if (loading || !session) return;
    const next = readNext();
    // The role picked in this tab decides; a confirmation in another browser still has it in
    // Supabase `user_metadata`.
    const picked = readRole();
    const told = picked ?? signupRole(session.user?.user_metadata?.signup_intent);
    // Supabase keeps that role for good. Who has a finished shop or Studio here does not need it
    // saved again, and would wait for it at every login.
    const intent = picked || !readPref(readyKey(session.user.id)) ? told : null;
    clearNext();
    stashRole(null);
    keepWay();
    // D1: a safe `next` wins; else the Studio for a creator, the Network for a seller.
    const remembered = rememberedKind();
    const land = next ?? (picked ? landingFor(picked) : remembered ? homeHref(remembered) : landingFor(told));
    let cancelled = false;
    void (async () => {
      const saved = intent ? await saveIntent(intent) : true;
      if (cancelled) return;
      setLanding({ land, unsaved: saved ? null : intent });
      if (!saved) return;
      const [path = '/', search] = land.split('?');
      startWorkspace(session.user.id, path, search ? `?${search}` : '');
      router.replace(land);
    })();
    return () => {
      cancelled = true;
    };
  }, [loading, session, router]);

  function toCode(purpose: Pending['purpose'], address: string, known: boolean) {
    setPending({ purpose, address, known });
    goTo('verify');
  }

  const shared = { email, setEmail, password, setPassword, moved };
  const opening = landing?.land === '/studio' ? 'creator' : landing?.land === '/home' ? 'seller' : 'other';

  return (
    <Frame aside={asideFor(step, pending?.purpose, role, t.aside)}>
      {session ? (
        <>
          <Title moved line={landing?.unsaved ? undefined : t.opening[opening]}>
            {t.inside}
          </Title>
          {landing?.unsaved ? (
            <div data-testid="signup-intent-failed">
              <Note tone="bad">{t.roleNotSaved}</Note>
              <Plain
                onClick={() =>
                  void run(async () => {
                    if (await saveIntent(landing.unsaved!)) router.replace(landing.land);
                  })
                }
              >
                {t.tryAgain}
              </Plain>
            </div>
          ) : null}
        </>
      ) : step === 'verify' && pending ? (
        <EnterCode key={pending.address} pending={pending} role={role} />
      ) : step === 'reset' ? (
        <Forgot email={email} setEmail={setEmail} moved={moved} onLogin={() => goTo('login')} onCode={() => goTo('login')} />
      ) : step === 'signup' ? (
        <SignUp {...shared} role={role} setRole={setRole} onCode={toCode} />
      ) : (
        <LogIn {...shared} onCode={toCode} />
      )}
    </Frame>
  );
}
