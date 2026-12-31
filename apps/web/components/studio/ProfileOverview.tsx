'use client';

import '@/lib/network-screen-register';
import '@/lib/studio-final-register';
import './studio.css';
import Link from 'next/link';
import type { ReactNode } from 'react';

import { NetAvatar } from '@/components/network/CreatorCards';
import { PlatformMark } from '@/components/market-v2/icons';
import { ErrorState } from '@/components/ui';
import { formatName, platformName } from '@/lib/channel';
import type { PlatformStatus, RateCardView, SocialChannelView } from '@/lib/hire';
import type { StringKey } from '@/lib/i18n';
import type { ChannelView, CreatorProfileView } from '@/lib/market';
import type { CreatorTrust } from '@/lib/market-trust';
import { fromPaisa, channelRows, type ChannelRow } from '@/lib/profile-overview';
import { scoreRows, type ScoreRow, type Setup } from '@/lib/setup-line';
import type { TikTokOverview } from '@/lib/tiktok';
import { useApi } from '@/lib/useApi';

import { Done, Holding, Nothing, Panel, Pill, useSums } from './parts';

/** Who the creator is, as a brand reads it, and the few numbers that exist for it. */
export function ProfileCard({ profile, onEdit }: { profile: CreatorProfileView; onEdit: () => void }) {
  const { t, locale, num, count } = useSums();
  const trust = useApi<CreatorTrust>('/market/trust').data;
  const views = useApi<{ days: number; shops: number | null }>('/network/profile-views').data;
  const bio = (locale === 'bn' ? profile.bio_bn || profile.bio_en : profile.bio_en || profile.bio_bn) ?? '';
  const creator = trust?.kind === 'CREATOR' ? trust : null;
  const facts: [string, string][] = [
    ...(creator
      ? ([
          [t('pf.level'), t('pf.levelOf', { n: creator.level, name: t(`trust.level.${creator.level_name}` as StringKey) })],
          [t('pf.delivered'), t('pf.orders', { n: count(creator.progress.delivered) })],
        ] as [string, string][])
      : []),
    // Under five shops the API says none, so nobody can be guessed.
    ...(views && views.shops !== null ? ([[t('pf.looked', { n: views.days }), num(views.shops)]] as [string, string][]) : []),
  ];
  return (
    <Panel testId="profile-card">
      <div className="sf-me">
        <NetAvatar name={profile.display_name} url={profile.avatar_url} large />
        <div className="sf-grow">
          <h2>{profile.display_name}</h2>
          <p className="sf-soft">{[profile.handle ? `@${profile.handle}` : null, profile.audience_districts[0]].filter(Boolean).join(', ')}</p>
          <p className="sf-wide">{bio || <span className="sf-soft">{t('pf.noBio')}</span>}</p>
        </div>
        <button type="button" className="sf-btn" onClick={onEdit} data-testid="profile-edit">
          {t('pf.edit')}
        </button>
      </div>
      {facts.length ? (
        <dl className="sf-facts">
          {facts.map(([name, value]) => (
            <div key={name}>
              <dt>{name}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      ) : null}
    </Panel>
  );
}

/** The four platforms, what is there on each and how a brand can trust it. */
export function ProfileChannels({ links, children }: { links: ChannelView[]; children?: ReactNode }) {
  const { t, count } = useSums();
  const social = useApi<{ items: SocialChannelView[] }>('/social/channels');
  const platforms = useApi<{ items: PlatformStatus[] }>('/social/platforms');
  const tiktok = useApi<TikTokOverview>('/social/tiktok');
  // The other answers may fail (a switch is off); the links the creator wrote are still there.
  const ready = (social.data || social.error) && (tiktok.data || tiktok.error);
  const rows = channelRows(social.data?.items ?? [], tiktok.data?.accounts ?? [], links, platforms.data?.items ?? []);
  const pill = (row: ChannelRow) =>
    row.state === 'connected' ? <Pill tone="good">{t('pf.connected')}</Pill>
      : row.state === 'checked' ? <Pill tone="good">{t('pf.checked')}</Pill>
        : row.state === 'test' ? <Pill tone="wait">{t('pf.testMode')}</Pill>
          : row.state === 'waiting' ? <Pill tone="wait">{t('pf.waiting')}</Pill>
            : row.state === 'link' ? <Pill tone="plain">{t('pf.linkOnly')}</Pill>
              : null;
  return (
    <Panel
      title={t('pf.channels')}
      testId="profile-channels"
      aside={
        <Link className="sf-link" href="/studio/channels">
          {t('pf.channelsAll')}
        </Link>
      }
    >
      {ready ? (
        <ul className="sf-checks">
          {rows.map((row) => (
            <li key={row.platform} data-platform={row.platform}>
              <PlatformMark code={row.platform} size={28} />
              <span className="sf-grow">
                <b>{platformName(row.platform)}</b>
                <span className="sf-soft">{row.name ?? t(`pf.why.${row.platform}`)}</span>
              </span>
              {row.followers !== null ? (
                <span className="sf-fans">
                  <b>{count(row.followers)}</b>
                  <span className="sf-soft">{t('pf.followers')}</span>
                </span>
              ) : null}
              {pill(row) ?? (
                <Link className="sf-btn sf-btn--soft" href="/studio/channels" aria-label={`${t(row.state === 'expired' ? 'pf.expired' : 'pf.connect')}: ${platformName(row.platform)}`}>
                  {t(row.state === 'expired' ? 'pf.expired' : 'pf.connect')}
                </Link>
              )}
            </li>
          ))}
        </ul>
      ) : (
        <Holding height={240} />
      )}
      {children}
    </Panel>
  );
}

export function ProfileRates() {
  const { t, locale, money, num } = useSums();
  const card = useApi<RateCardView>('/rate-card');
  const packages = card.data?.packages ?? [];
  return (
    <Panel
      title={t('pf.rate')}
      testId="profile-rates"
      aside={
        packages.length ? (
          <Link className="sf-link" href="/studio/rate-card">
            {t('pf.rateEdit')}
          </Link>
        ) : null
      }
    >
      {card.error && !card.data ? <ErrorState error={card.error} onRetry={card.reload} /> : null}
      {!card.data && !card.error ? <Holding height={160} /> : null}
      {card.data && !packages.length ? (
        <Nothing title={t('pf.rateNone')} hint={t('pf.rateNoneHint')}>
          <Link className="sf-btn sf-btn--soft" href="/studio/rate-card">
            {t('pf.rateAdd')}
          </Link>
        </Nothing>
      ) : null}
      {packages.length ? (
        <>
          {card.data?.published ? null : <p className="sf-soft">{t('pf.rateHidden')}</p>}
          <div className="sf-list sf-list--rates" role="table" aria-label={t('pf.rate')}>
            <div className="sf-row sf-row--head" role="row">
              <span role="columnheader">{t('pf.col.what')}</span>
              <span role="columnheader">{t('pf.col.with')}</span>
              <span role="columnheader">{t('pf.col.from')}</span>
            </div>
            {packages.map((row) => {
              const from = fromPaisa(row.terms);
              return (
                <div key={row.id} className="sf-row" role="row">
                  <b role="cell">{row.title || num(formatName(row.format, locale))}</b>
                  <span role="cell" className="sf-soft">
                    {row.revisions > 0 ? t('pf.with', { changes: row.revisions, days: row.delivery_days }) : t('pf.withDays', { days: row.delivery_days })}
                  </span>
                  <b role="cell" className="sf-num">
                    {from === null ? '—' : money(from)}
                  </b>
                </div>
              );
            })}
          </div>
        </>
      ) : null}
    </Panel>
  );
}

/** What is left first, then what is done; each open step leads to where it is done. */
export function ProfileScore({ setup, basics }: { setup: Setup; basics: boolean }) {
  const { t, num } = useSums();
  const rows = scoreRows(setup, basics);
  const open = rows.filter((row) => !row.done);
  const waiting = open.some((row) => row.waiting);
  return (
    <Panel testId="profile-score">
      <div className="sf-score">
        <span className="sf-ring sf-ring--big" style={{ '--score': setup.score } as React.CSSProperties} aria-hidden="true">
          <span>{num(setup.score)}%</span>
        </span>
        <span className="sf-grow">
          <h2>{open.length ? t('pf.toGo', { n: open.length }) : t('pf.full')}</h2>
          <p className="sf-soft">{open.length ? t(waiting ? 'pf.tickHint' : 'pf.toGoHint') : t('pf.fullHint')}</p>
        </span>
      </div>
      <ul className="sf-checks sf-checks--score">
        {rows.map((row) => (
          <li key={row.key} data-step={row.key} data-done={row.done}>
            <Done done={row.done} />
            <span className="sf-grow">{t(`pf.row.${row.key}`)}</span>
            <StepEnd row={row} />
            {row.gain ? <span className={row.done ? 'sf-soft' : 'sf-gain'}>{`${row.done ? '' : '+'}${num(row.gain)}%`}</span> : null}
          </li>
        ))}
      </ul>
    </Panel>
  );
}

function StepEnd({ row }: { row: ScoreRow }) {
  const { t } = useSums();
  if (row.done) return null;
  if (row.waiting) return <Pill tone="brand">{t('pf.inReview')}</Pill>;
  if (row.locked) {
    return (
      <Link className="sf-link" href={row.href}>
        {t('pf.needs')}
      </Link>
    );
  }
  const word = row.key === 'channel' ? t('pf.connect') : t('pf.add');
  return (
    <Link className="sf-btn sf-btn--soft" href={row.href} aria-label={`${word}: ${t(`pf.row.${row.key}`)}`}>
      {word}
    </Link>
  );
}
