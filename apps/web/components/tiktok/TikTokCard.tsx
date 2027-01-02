'use client';

import { useState } from 'react';

import { Chip, ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import { useSession } from '@/lib/session';
import {
  given, safeUrl, tiktokProblem, whenLine, type TikTokAccount, type TikTokKey,
} from '@/lib/tiktok';

import styles from './tiktok.module.css';
import { VideoPicker } from './VideoPicker';

const scopeKey = (scope: string) => `tt.scope.${scope}` as TikTokKey;

function Avatar({ url, name }: { url: string | null; name: string }) {
  const [broken, setBroken] = useState<string | null>(null);
  const src = safeUrl(url);
  return src && broken !== src ? (
    // eslint-disable-next-line @next/next/no-img-element
    <img className={styles.avatar} src={src} alt="" referrerPolicy="no-referrer" onError={() => setBroken(src)} />
  ) : (
    <span className={`${styles.avatar} ${styles.letter}`} aria-hidden="true">{(name[0] ?? 'T').toUpperCase()}</span>
  );
}

/**
 * One connected TikTok account, the only place on Channels where it stands: who it is, the
 * account's own numbers with their time, the chosen videos with theirs, and every control.
 */
export function TikTokAccountCard({
  account, canConnect, onConnect, onChanged, onLeft,
}: {
  account: TikTokAccount;
  canConnect: boolean;
  onConnect: () => void;
  onChanged: () => void;
  /** The account was disconnected. */
  onLeft?: () => void;
}) {
  const { t, locale } = useSession();
  const [busy, setBusy] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const [picking, setPicking] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const profile = account.profile;
  const name = profile?.display_name ?? profile?.username ?? t('tt.title');
  const live = account.status === 'LIVE';
  const link = safeUrl(profile?.profile_url);
  const known = error ? tiktokProblem(error) : null;

  async function run(work: () => Promise<unknown>, done: string | null, after?: () => void) {
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      await work();
      setNote(done);
      after?.();
      onChanged();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  const numbers: [TikTokKey, number | null | undefined][] = [
    ['tt.followers', profile?.followers],
    ['tt.following', profile?.following],
    ['tt.likesTotal', profile?.likes_total],
    ['tt.videosTotal', profile?.video_count],
  ];
  return (
    <section className={styles.account} aria-label={name}>
      <div className={styles.who}>
        <Avatar url={profile?.avatar_url ?? null} name={name} />
        <div>
          <div className={styles.name}>
            <strong>{name}</strong>
            {profile?.is_verified ? <Chip label={t('tt.verified')} tone="good" /> : null}
            <Chip label={t(live ? 'tt.live' : 'tt.expired')} tone={live ? 'good' : 'warn'} />
            {account.sandbox ? <Chip label={t('tt.sandbox')} tone="warn" /> : null}
          </div>
          {profile?.username ? <span className="muted">@{profile.username}</span> : null}
        </div>
      </div>
      {profile?.bio ? <p className={styles.bio}>{profile.bio}</p> : null}
      {!live ? <p className="notice notice--warn">{t('tt.expiredNote')}</p> : null}
      {account.sandbox ? <p className="notice">{t('tt.sandboxNote')}</p> : null}
      <div className={styles.part}>
        <strong>{t('tt.account')}</strong>
        {numbers.some(([, value]) => typeof value === 'number') ? (
          <dl className={styles.numbers}>
            {numbers.map(([key, value]) => (
              <div key={key}>
                <dt>{t(key)}</dt>
                <dd>{given(value, locale)}</dd>
              </div>
            ))}
          </dl>
        ) : null}
        <p className="muted">
          {t('tt.synced', { time: whenLine(profile?.read_at ?? null, locale) })}
          {link ? <>{' · '}<a className={styles.link} href={link} target="_blank" rel="noopener noreferrer">{t('tt.profile')}</a></> : null}
        </p>
      </div>
      {account.videos ? (
        <div className={styles.part}>
          <strong>{t('tt.chosen', { n: given(account.videos.count, locale) })}</strong>
          <p className="muted">
            {account.videos.count
              ? `${t('tt.chosenRead', { time: whenLine(account.videos.read_at, locale) })} ${t('tt.chosenHow')}`
              : t('tt.chosenNone')}
          </p>
        </div>
      ) : null}
      {account.missing_scopes.length ? (
        <div className="notice notice--warn">
          {t('tt.missing')}
          <ul className={styles.list}>
            {account.missing_scopes.map((scope) => <li key={scope}>{t(scopeKey(scope))}</li>)}
          </ul>
        </div>
      ) : null}
      {note ? <p className="notice notice--good" role="status">{note}</p> : null}
      {error ? (known ? <p className="notice notice--warn" role="alert">{t(known)}</p> : <ErrorState error={error} />) : null}
      {leaving ? (
        <div className="notice notice--warn" role="alertdialog" aria-label={t('tt.disconnect')}>
          <p>{t('tt.sure')}</p>
          <div className="toolbar toolbar--flat">
            <button type="button" className="btn btn--sm" autoFocus onClick={() => setLeaving(false)}>{t('tt.no')}</button>
            <button
              type="button" className="btn btn--sm btn--danger" disabled={busy}
              onClick={() => void run(() => api.delete(`/social/connections/${account.id}`), null, onLeft)}
            >
              {t('tt.yes')}
            </button>
          </div>
        </div>
      ) : (
        <div className={`toolbar toolbar--flat ${styles.actions}`}>
          {live && !account.missing_scopes.includes('video.list') ? (
            <button type="button" className="btn btn--primary btn--sm" onClick={() => setPicking(true)}>{t('tt.choose')}</button>
          ) : null}
          {live ? (
            <button
              type="button" className="btn btn--sm" disabled={busy}
              onClick={() => void run(() => api.post(`/social/tiktok/${account.id}/refresh`, {}), t('tt.refreshed'))}
            >
              {t('tt.refresh')}
            </button>
          ) : null}
          {canConnect && (!live || account.missing_scopes.length) ? (
            <button type="button" className={`btn btn--sm ${live ? '' : 'btn--primary'}`} onClick={onConnect}>{t('tt.reconnect')}</button>
          ) : null}
          <button type="button" className="btn btn--ghost btn--sm" onClick={() => setLeaving(true)}>{t('tt.disconnect')}</button>
        </div>
      )}
      {picking ? (
        <VideoPicker
          accountId={account.id} onClose={() => setPicking(false)}
          onAdded={(added) => { setPicking(false); setNote(added); onChanged(); }}
        />
      ) : null}
    </section>
  );
}
