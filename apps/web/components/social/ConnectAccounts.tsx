'use client';

import Link from 'next/link';
import { useState, type ReactNode } from 'react';

import { PlatformMark } from '@/components/market-v2/icons';
import { Card, Chip, ErrorState, LoadingBlock } from '@/components/ui';
import { api } from '@/lib/api';
import { useSession } from '@/lib/session';
import {
  accountNumbers, atName, plainNumber, type SocialAccount, type SocialAccounts, type SocialPlatform,
} from '@/lib/social';
import { safeUrl, whenLine } from '@/lib/tiktok';
import { useApi, type AsyncState } from '@/lib/useApi';

import '@/components/market-v2/market-v2.css';
import styles from './social.module.css';

function Avatar({ url, name }: { url: string | null; name: string }) {
  const [broken, setBroken] = useState<string | null>(null);
  const src = safeUrl(url);
  return src && broken !== src ? (
    // eslint-disable-next-line @next/next/no-img-element
    <img className={styles.avatar} src={src} alt="" referrerPolicy="no-referrer" onError={() => setBroken(src)} />
  ) : (
    <span className={`${styles.avatar} ${styles.letter}`} aria-hidden="true">{(name[0] ?? '?').toUpperCase()}</span>
  );
}

function Account({
  account, platform, manage, onConnect, onChanged, onLeft,
}: {
  account: SocialAccount;
  platform: SocialPlatform;
  manage: boolean;
  onConnect: () => void;
  onChanged: () => void;
  onLeft?: () => void;
}) {
  const { t, locale } = useSession();
  const [busy, setBusy] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const username = atName(account.username);
  const name = account.name ?? username ?? platform.name;
  const link = safeUrl(account.url);
  const live = account.state === 'LIVE';
  const numbers = accountNumbers(platform.code, account);

  async function run(work: () => Promise<unknown>, done: string | null, after?: () => void) {
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      await work();
      setNote(done);
      after?.();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
      // Also after an error: a refresh keeps the numbers it could read.
      onChanged();
    }
  }

  return (
    <section className={styles.account} aria-label={`${platform.name}: ${name}`}>
      <div className={styles.who}>
        <Avatar url={account.avatar_url} name={name.replace(/^@/, '')} />
        <div>
          <div className={styles.name}>
            <strong>{name}</strong>
            <Chip label={t(live ? 'sc.live' : account.state === 'EXPIRED' ? 'sc.expired' : 'sc.pending')} tone={live ? 'good' : 'warn'} />
            {account.sandbox ? <Chip label={t('sc.sandbox')} tone="warn" /> : null}
          </div>
          {username && username !== name ? <span className="muted">{username}</span> : null}
        </div>
      </div>
      {numbers.length ? (
        <dl className={styles.numbers}>
          {numbers.map(([key, value]) => (
            <div key={key}>
              <dt>{t(key)}</dt>
              <dd>{plainNumber(value, locale)}</dd>
            </div>
          ))}
        </dl>
      ) : null}
      {account.state === 'EXPIRED' ? <p className="notice notice--warn">{t('sc.expiredNote', { name: platform.name })}</p> : null}
      {live && account.missing_scopes.length ? <p className="notice notice--warn">{t('sc.missing')}</p> : null}
      <p className="muted">
        {t('sc.read', { time: whenLine(account.read_at, locale) })}
        {link ? <>{' · '}<a className={styles.link} href={link} target="_blank" rel="noopener noreferrer">{t('sc.open')}</a></> : null}
      </p>
      {note ? <p className="notice notice--good" role="status">{note}</p> : null}
      {error ? <ErrorState error={error} /> : null}
      {!manage ? null : leaving ? (
        <div className="notice notice--warn" role="alertdialog" aria-label={t('sc.disconnect')}>
          <p>{t('sc.sure')}</p>
          <div className="toolbar toolbar--flat">
            <button type="button" className="btn btn--sm" autoFocus onClick={() => setLeaving(false)}>{t('sc.no')}</button>
            <button
              type="button" className="btn btn--sm btn--danger" disabled={busy}
              onClick={() => void run(() => api.delete(`/social/accounts/${account.id}`), null, onLeft)}
            >
              {t('sc.yes')}
            </button>
          </div>
        </div>
      ) : (
        <div className={`toolbar toolbar--flat ${styles.actions}`}>
          {live ? (
            <button
              type="button" className="btn btn--sm" disabled={busy}
              onClick={() => void run(() => api.post(`/social/accounts/${account.id}/refresh`, {}), t('sc.refreshed'))}
            >
              {t('sc.refresh')}
            </button>
          ) : null}
          {platform.connect === 'login' && (account.state !== 'LIVE' || account.missing_scopes.length) ? (
            <button type="button" className="btn btn--sm btn--primary" onClick={onConnect}>{t('sc.expired')}</button>
          ) : null}
          <button type="button" className="btn btn--ghost btn--sm" onClick={() => setLeaving(true)}>{t('sc.disconnect')}</button>
        </div>
      )}
    </section>
  );
}

/**
 * Facebook, YouTube, Instagram and TikTok in one card: connect by signing in at the platform,
 * and see what is connected with its numbers. On Studio → Channels (`manage`) an account can be
 * refreshed and disconnected; elsewhere the card links there. An account stands here once:
 * where the page has a fuller card for it (TikTok, with its videos), that one takes its place.
 */
export function ConnectAccounts({
  accounts, manage = false, instead = {}, onChanged, onLeft, children,
}: {
  /** The page's own read, so that it can reload the card. */
  accounts?: AsyncState<SocialAccounts>;
  manage?: boolean;
  /** By the account's id: the page's own card for it. */
  instead?: Readonly<Record<string, ReactNode>>;
  onChanged?: () => void;
  /** An account was disconnected. */
  onLeft?: () => void;
  children?: ReactNode;
}) {
  const { t } = useSession();
  const own = useApi<SocialAccounts>(accounts ? null : '/social/accounts');
  const { data, error, reload } = accounts ?? own;
  const [problem, setProblem] = useState<unknown>(null);
  const [going, setGoing] = useState<string | null>(null);

  async function connect(code: string) {
    setProblem(null);
    setGoing(code);
    try {
      const started = await api.post<{ authorize_url: string }>(`/social/connections/${code}/start`, {});
      window.location.assign(started.authorize_url);
    } catch (caught) {
      setProblem(caught);
      setGoing(null);
    }
  }

  const some = data?.platforms.some((p) => p.accounts.length);
  return (
    <Card title={t('sc.title')}>
      <p className="muted">{t('sc.lead')}</p>
      {error && !data ? <ErrorState error={error} onRetry={reload} /> : null}
      {problem ? <ErrorState error={problem} /> : null}
      {!data && !error ? <LoadingBlock rows={4} columns={2} /> : null}
      {data ? (
        <ul className={styles.list} data-testid="connect-accounts">
          {data.platforms.map((platform) => (
            <li key={platform.code} className={styles.platform}>
              <div className={styles.head}>
                <PlatformMark code={platform.code} size={28} />
                <strong>{platform.name}</strong>
                {platform.connect === 'login' ? (
                  <button
                    type="button" className={`btn btn--sm ${platform.accounts.length ? '' : 'btn--primary'}`} disabled={going !== null}
                    aria-label={t('sc.connectName', { name: platform.name })} onClick={() => void connect(platform.code)}
                  >
                    {t(platform.accounts.length ? 'sc.another' : 'sc.connect')}
                  </button>
                ) : platform.accounts.length ? null : (
                  <Chip label={t(platform.connect === 'code' && manage ? 'sc.byCode' : 'sc.soon')} />
                )}
              </div>
              {platform.accounts.map((account) => (account.id in instead ? (
                <div key={account.id} className={styles.account}>{instead[account.id]}</div>
              ) : (
                <Account
                  key={account.id} account={account} platform={platform} manage={manage && platform.code !== 'tiktok'}
                  onConnect={() => void connect(platform.code)} onChanged={() => { reload(); onChanged?.(); }} onLeft={onLeft}
                />
              )))}
              {!platform.accounts.length && platform.connect === null ? <p className="card__hint">{t('sc.soonNote', { name: platform.name })}</p> : null}
            </li>
          ))}
        </ul>
      ) : null}
      {some && !manage ? <p><Link className={styles.link} href="/studio/channels">{t('sc.manage')}</Link></p> : null}
      {data ? (
        <details className={styles.more}>
          <summary>{t('sc.what')}</summary>
          {data.platforms.map((p) => <p key={p.code} className="muted"><strong>{p.name}:</strong> {t(`sc.what.${p.code}`)}</p>)}
          <p className="muted">
            {t('sc.never')}{' '}
            <a className={styles.link} href="https://ecomsbd.com/privacy-policy" target="_blank" rel="noopener noreferrer">{t('sc.privacy')}</a>
          </p>
        </details>
      ) : null}
      {children}
    </Card>
  );
}
