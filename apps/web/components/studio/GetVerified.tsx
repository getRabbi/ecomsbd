'use client';

import '@/lib/studio-final-register';
import './studio.css';
import Link from 'next/link';
import { useState } from 'react';

import { useNetworkAccess } from '@/components/network/Access';
import { NetAvatar } from '@/components/network/CreatorCards';
import { PageHeader } from '@/components/shell';
import { ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import { mayEditShopProfile } from '@/lib/features';
import type { CreatorProfileView } from '@/lib/market';
import type { ReceiveMethod } from '@/lib/market-money';
import { VERIFY_HREF, VERIFY_ITEMS, verificationState, type NetworkAccess, type VerificationItem } from '@/lib/personas';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';
import { methodText } from '@/lib/withdraw';

import { Done, Holding, Panel, useSums } from './parts';
import { NotShown } from './Standing';

type Item = Extract<VerificationItem, 'photo' | 'name' | 'handle' | 'niche' | 'city' | 'channel' | 'receive_method'>;
const CAN = ['apply', 'links', 'search', 'message'] as const;

/**
 * Get verified (`Settings › Verification`): the list the API checks, one button when it is
 * complete, then staff look by hand. It promises no time, and no ID card is asked for.
 */
export function GetVerified() {
  const { t } = useSums();
  const access = useNetworkAccess();
  const profile = useApi<CreatorProfileView>('/market/creator/profile');
  const data = access.data;
  return (
    <>
      <PageHeader title={t('gv.title')} subtitle={t('gv.sub')} />
      <div className="content sf-page" data-testid="get-verified">
        <Link className="sf-link sf-back" href="/studio/settings">
          ← {t('nav.settings')}
        </Link>
        {access.error && !data ? <ErrorState error={access.error} onRetry={access.reload} /> : null}
        {!data && !access.error ? <Holding height={480} /> : null}
        {data ? (
          <div className="sf-two">
            <List access={data} profile={profile.data} onSent={access.reload} />
            <Gains profile={profile.data} />
          </div>
        ) : null}
      </div>
    </>
  );
}

function List({ access, profile, onSent }: { access: NetworkAccess; profile: CreatorProfileView | null; onSent: () => void }) {
  const { t, locale } = useSums();
  const { me, can, reload } = useShop();
  const method = useApi<ReceiveMethod>('/market/creator/receive-method');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const state = verificationState(access);
  const missing = new Set<string>(access.verification?.missing ?? []);
  const items = VERIFY_ITEMS.CREATOR as Item[];
  const left = items.filter((item) => missing.has(item));
  const at = state === 'VERIFIED' ? 4 : state === 'IN_REVIEW' ? 2 : 1;
  const mayAct = can('settings.manage') || mayEditShopProfile(me, can);

  const said: Record<Item, string | null | undefined> = {
    photo: t('gv.added'),
    name: profile?.display_name,
    handle: profile?.handle ? `@${profile.handle}` : null,
    niche: profile ? t('gv.topics', { n: profile.niches.length }) : null,
    city: profile?.audience_districts.join(', '),
    channel: t('gv.added'),
    receive_method: methodText(method.data?.masked ?? null, locale),
  };

  async function send() {
    setBusy(true);
    setError(null);
    try {
      await api.post('/network/verification/submit');
      onSent();
      reload();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="sf-card" data-testid="verification" data-state={state} id="verification">
      <ol className="sf-three">
        {([1, 2, 3] as const).map((n) => (
          <li key={n} data-state={n < at ? 'done' : n === at ? 'now' : 'next'} aria-current={n === at ? 'step' : undefined}>
            <Count n={n} done={n < at} />
            {t(`gv.step${n}`)}
          </li>
        ))}
      </ol>
      {state === 'NEEDS_CHANGES' ? (
        <div className="notice notice--warn" role="status" data-testid="verification-reason">
          <div>
            <b>{t('gv.changes')}</b>
            {(access.verification?.reason ?? access.reason) ? <p>{access.verification?.reason ?? access.reason}</p> : null}
            <p>{t('gv.changesBody')}</p>
          </div>
        </div>
      ) : null}
      {state === 'IN_REVIEW' || state === 'VERIFIED' ? (
        <div className="sf-review">
          <h2>{t(state === 'VERIFIED' ? 'gv.verified' : 'gv.checking')}</h2>
          <p className="sf-soft">{t(state === 'VERIFIED' ? 'gv.verifiedBody' : 'gv.checkingBody')}</p>
          {/* The tick says who they are; being found also takes a photo and a channel. */}
          {state === 'VERIFIED' ? <NotShown access={access} /> : null}
        </div>
      ) : (
        <>
          <ul className="sf-checks" data-testid="verification-checklist">
            {items.map((item) => {
              const done = !missing.has(item);
              return (
                <li key={item} data-item={item} data-done={done}>
                  <Done done={done} />
                  <span className="sf-grow">
                    <b>{t(`gv.${item}`)}</b>
                    <span className="sf-soft">{done ? said[item] || t('gv.added') : t(`gv.todo.${item}`)}</span>
                  </span>
                  {done ? null : (
                    <Link className="sf-btn sf-btn--soft" href={VERIFY_HREF[item]} aria-label={`${t(item === 'channel' ? 'gv.connect' : 'gv.add')}: ${t(`gv.${item}`)}`}>
                      {t(item === 'channel' ? 'gv.connect' : 'gv.add')}
                    </Link>
                  )}
                </li>
              );
            })}
          </ul>
          {error ? <ErrorState error={error} /> : null}
          {mayAct ? (
            <div className="sf-end">
              <button type="button" className="sf-btn sf-btn--main" disabled={left.length > 0 || busy} onClick={() => void send()} data-testid="verification-submit">
                {t(busy ? 'gv.sending' : 'gv.send')}
              </button>
              <span className="sf-soft" data-testid="verification-finish-first">
                {left.length ? t('gv.left', { n: left.length, what: left.map((item) => t(`gv.${item}`).toLowerCase()).join(', ') }) : t('gv.ready')}
              </span>
            </div>
          ) : (
            <p className="sf-soft">{t('net.v.ownerOnly')}</p>
          )}
        </>
      )}
    </section>
  );
}

function Count({ n, done }: { n: number; done: boolean }) {
  const { num } = useSums();
  return done ? <Done done /> : <span className="sf-count">{num(n)}</span>;
}

function Gains({ profile }: { profile: CreatorProfileView | null }) {
  const { t } = useSums();
  const { me } = useShop();
  const name = profile?.display_name ?? '';
  return (
    <Panel>
      <div className="sf-who">
        <NetAvatar name={name} url={profile?.avatar_url} large />
        <span className="sf-grow">
          <b>
            {name} <Tick />
          </b>
          <span className="sf-soft">{t('gv.see')}</span>
        </span>
      </div>
      <h3>{t('gv.with')}</h3>
      <ul className="sf-gains">
        {[...CAN, ...(me?.market_escrow ? (['withdraw'] as const) : [])].map((key) => (
          <li key={key}>
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="m5 12.5 4.5 4.5L19 7.5" />
            </svg>
            {t(`gv.can.${key}`)}
          </li>
        ))}
      </ul>
    </Panel>
  );
}

function Tick() {
  return (
    <svg className="sf-tick" width="18" height="18" viewBox="0 0 24 24" aria-hidden="true">
      <path fill="currentColor" d="m12 1.8 2.6 2 3.2-.2 1 3.1 2.6 1.9-.9 3.1.9 3.1-2.6 1.9-1 3.1-3.2-.2-2.6 2-2.6-2-3.2.2-1-3.1-2.6-1.9.9-3.1-.9-3.1 2.6-1.9 1-3.1 3.2.2z" />
      <path fill="none" stroke="#fff" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" d="m8 11.8 2.8 2.8L16 9.4" />
    </svg>
  );
}
