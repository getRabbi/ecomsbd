'use client';

import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { Suspense, useState } from 'react';

import { Badges } from '@/components/hire/Growth';
import { GatedAction } from '@/components/network/Access';
import { NetAvatar, PlatformChips } from '@/components/network/CreatorCards';
import { PageHeader } from '@/components/shell';
import { Card, Chip, EmptyState, ErrorState, LoadingBlock } from '@/components/ui';
import { api } from '@/lib/api';
import {
  availabilityLine, count, formatName, money, percent, platformName, termsLine, word, type ChannelProfile,
} from '@/lib/channel';
import type { Shortlist } from '@/lib/hire-explore';
import type { StringKey } from '@/lib/i18n';
import { SITE } from '@/lib/network';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

/**
 * WP "Two personas" (B3): a creator's profile in the app, as a shop sees it.
 * Header (cover, avatar, badges, verified level, district, languages,
 * availability), the numbers with where each came from, five tabs, and the
 * actions: Save is open to every shop; Invite to deal, Hire and Message need
 * network access and say so in place. Contact details are never shown here.
 */

interface CreatorAnswer {
  handle: string;
  display_name: string;
  bio_en: string | null;
  bio_bn: string | null;
  avatar_urls: string[];
  niches: string[];
  level: number;
  delivered_band: string | null;
  rating: string | null;
  channel: ChannelProfile | null;
}

const TABS = ['overview', 'videos', 'rates', 'reviews', 'results'] as const;
type Tab = (typeof TABS)[number];

export default function CreatorProfilePage() {
  return (
    <Suspense fallback={null}>
      <Profile />
    </Suspense>
  );
}

function Profile() {
  const { t, locale } = useSession();
  const { me } = useShop();
  const handle = (useSearchParams().get('handle') ?? '').replace(/^@/, '');
  const answer = useApi<CreatorAnswer>(handle ? `/network/creators/${encodeURIComponent(handle)}` : null);
  const lists = useApi<{ items: Shortlist[] }>('/shortlists');
  const [tab, setTab] = useState<Tab>('overview');
  const [error, setError] = useState<unknown>(null);

  const list = lists.data?.items[0];
  const saved = (list?.items ?? []).some((item) => item.creator?.handle === handle);

  async function save() {
    setError(null);
    try {
      // A first save makes the list and the item in one request (no race with its commit).
      if (list) await api.post(`/shortlists/${list.id}/items`, { handle });
      else await api.post<Shortlist>('/shortlists', { name: t('hire.ex.lists'), handle });
      lists.reload();
    } catch (caught) {
      setError(caught);
    }
  }

  if (!handle) {
    // P2 #4: the page keeps its heading, and offers the way to find a creator.
    return (
      <>
        <PageHeader title={t('nav.exploreCreators')} />
        <div className="content">
          <Card>
            <EmptyState
              icon="search"
              title={t('net.p.notFound')}
              action={
                <Link className="btn btn--primary" href="/creators/explore">
                  {t('nav.exploreCreators')}
                </Link>
              }
            />
          </Card>
        </div>
      </>
    );
  }
  const creator = answer.data;
  const channel = creator?.channel ?? null;
  const verified = (channel?.stats ?? []).some((s) => s.source === 'L1' || s.source === 'L2');
  const bio = creator ? (locale === 'bn' ? creator.bio_bn ?? creator.bio_en : creator.bio_en ?? creator.bio_bn) : null;

  return (
    <>
      <PageHeader title={creator?.display_name ?? t('nav.exploreCreators')} subtitle={`@${handle}`} />
      <div className="content" data-testid="creator-profile">
        {answer.error ? <ErrorState error={answer.error} onRetry={answer.reload} /> : null}
        {error ? <ErrorState error={error} /> : null}
        {!creator && !answer.error ? <LoadingBlock rows={3} columns={2} /> : null}
        {creator ? (
          <>
            <section className="profilehead">
              <div className="profilehead__cover" />
              <div className="profilehead__body">
                <NetAvatar name={creator.display_name} url={creator.avatar_urls[0]} large />
                <div className="profilehead__text">
                  <h2>{creator.display_name}</h2>
                  <span className="table__sub">
                    @{creator.handle} · {t('net.p.level', { n: creator.level })}
                    {verified ? ` · ${word('L1', locale)}` : ''}
                  </span>
                  <div className="netcard__meta">
                    {channel?.badges?.length ? <Badges codes={channel.badges} /> : null}
                    {creator.niches.map((niche) => (
                      <Chip key={niche} label={niche} />
                    ))}
                    {channel?.about?.districts.length ? (
                      <span>
                        {word('districts', locale)}: {channel.about.districts.join(', ')}
                      </span>
                    ) : null}
                    {channel?.about?.languages.length ? (
                      <span>
                        {word('languages', locale)}: {channel.about.languages.join(', ')}
                      </span>
                    ) : null}
                    {channel ? <strong>{availabilityLine(channel.availability, locale)}</strong> : null}
                  </div>
                </div>
              </div>
            </section>

            {channel?.stats.length ? (
              <div className="statstrip" data-testid="creator-stats">
                {channel.stats.map((stat) => (
                  <div key={`${stat.platform}:${stat.url}`} className="statbox">
                    <span className="statbox__label">{platformName(stat.platform)}</span>
                    <span className="statbox__value">
                      {stat.followers !== null ? `${count(stat.followers, locale)} ${word('followers', locale)}` : '—'}
                    </span>
                    {stat.median_views !== null ? (
                      <span>
                        {count(stat.median_views, locale)} {word('median', locale)}
                      </span>
                    ) : null}
                    {stat.engagement_bps !== null ? (
                      <span>
                        {percent(stat.engagement_bps, locale)} {word('engagement', locale)}
                      </span>
                    ) : null}
                    <span className="statbox__source">
                      {t('net.p.source')}: {word(stat.source, locale)}
                    </span>
                  </div>
                ))}
              </div>
            ) : null}

            <div className="tabbar" role="tablist">
              {TABS.map((key) => (
                <button
                  key={key}
                  type="button"
                  role="tab"
                  className="tabbar__tab"
                  aria-selected={tab === key}
                  onClick={() => setTab(key)}
                  data-testid={`profile-tab-${key}`}
                >
                  {t(`np.tab.${key}` as StringKey)}
                </button>
              ))}
            </div>

            <Card>
              {tab === 'overview' ? (
                <div className="stack">
                  {bio ? <p>{bio}</p> : null}
                  {channel?.about?.brands.length ? (
                    <p>
                      <strong>{word('brands', locale)}:</strong> {channel.about.brands.join(', ')}
                    </p>
                  ) : null}
                  {channel?.stats.length ? <PlatformChips stats={channel.stats} /> : null}
                  {channel?.rate_from_paisa != null ? (
                    <p>
                      <strong>{t('net.card.from', { price: money(channel.rate_from_paisa, locale) })}</strong>
                    </p>
                  ) : null}
                  <p className="card__hint">{t('net.p.masked')}</p>
                  <a className="btn btn--sm btn--ghost" href={`${SITE}/@${creator.handle}`} target="_blank" rel="noopener noreferrer">
                    {t('net.p.publicPage')}
                  </a>
                </div>
              ) : null}
              {tab === 'videos' ? (
                channel?.videos.length ? (
                  <ul className="linklist">
                    {channel.videos.map((video) => (
                      <li key={`${video.platform}:${video.content_id}`}>
                        <a href={video.url} target="_blank" rel="noopener noreferrer">
                          {video.title ?? video.url}
                        </a>{' '}
                        <span className="table__sub">
                          {platformName(video.platform)}
                          {video.views !== null ? ` · ${count(video.views, locale)} ${word('views', locale)}` : ''} ·{' '}
                          {word(video.source, locale)}
                        </span>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="card__hint">{t('net.p.noVideos')}</p>
                )
              ) : null}
              {tab === 'rates' ? (
                channel?.rate_card?.packages.length ? (
                  <ul className="linklist" data-testid="creator-rates">
                    {channel.rate_card.packages.map((pkg) => (
                      <li key={pkg.id} className="homestep homestep--row">
                        <span className="homestep__text">
                          <strong>{pkg.title ?? formatName(pkg.format, locale)}</strong>
                          <span className="table__sub">
                            {termsLine(pkg.terms, locale)} · {word('days', locale, { n: String(pkg.delivery_days) })} ·{' '}
                            {word('revisions', locale, { n: String(pkg.revisions) })}
                          </span>
                        </span>
                        <GatedAction
                          feature="direct_hire"
                          label={t('net.p.hire')}
                          href={`/creators/hire?handle=${encodeURIComponent(creator.handle)}&package=${encodeURIComponent(pkg.id)}`}
                        />
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="card__hint">{t('net.p.noRates')}</p>
                )
              ) : null}
              {tab === 'reviews' ? (
                channel?.hire_record?.reviews ? (
                  <div className="stack">
                    <p>{word('rating', locale, { rating: channel.hire_record.rating ?? '—', n: String(channel.hire_record.reviews) })}</p>
                    {(channel.hire_record.recent ?? []).map((review, index) => (
                      <p key={index} className="table__sub">
                        {'★'.repeat(review.stars)} · {review.month} {review.tags.length ? `· ${review.tags.join(', ')}` : ''}
                      </p>
                    ))}
                  </div>
                ) : (
                  <p className="card__hint">{t('net.p.noReviews')}</p>
                )
              ) : null}
              {tab === 'results' ? (
                channel?.hire_record?.finished_band || creator.delivered_band ? (
                  <div className="statstrip">
                    {channel?.hire_record?.finished_band ? (
                      <div className="statbox">
                        <span className="statbox__label">{t('net.p.finished')}</span>
                        <span className="statbox__value">{channel.hire_record.finished_band}</span>
                      </div>
                    ) : null}
                    {channel?.hire_record?.on_time_bps != null ? (
                      <div className="statbox">
                        <span className="statbox__label">{t('net.p.onTime')}</span>
                        <span className="statbox__value">{percent(channel.hire_record.on_time_bps, locale)}</span>
                      </div>
                    ) : null}
                    {creator.delivered_band ? (
                      <div className="statbox">
                        <span className="statbox__label">{t('net.p.delivered')}</span>
                        <span className="statbox__value">{creator.delivered_band}</span>
                      </div>
                    ) : null}
                  </div>
                ) : (
                  <p className="card__hint">{t('net.p.noResults')}</p>
                )
              ) : null}
            </Card>

            <div className="stickybar" data-testid="profile-actions">
              <button type="button" className="btn btn--sm" disabled={saved} onClick={() => void save()} data-testid="profile-save">
                {t(saved ? 'net.p.saved' : 'net.p.save')}
              </button>
              <GatedAction
                feature="deals"
                label={t('net.p.invite')}
                href={`/creators/applications?invite=${encodeURIComponent(creator.handle)}`}
                testId="profile-invite"
              />
              <GatedAction
                feature="direct_hire"
                label={t('net.p.hire')}
                href={`/creators/hire?handle=${encodeURIComponent(creator.handle)}`}
                primary
                testId="profile-hire"
              />
              <GatedAction feature="deals" label={t('net.p.message')} href="/creators/inbox" testId="profile-message" />
            </div>
          </>
        ) : null}
      </div>
    </>
  );
}
