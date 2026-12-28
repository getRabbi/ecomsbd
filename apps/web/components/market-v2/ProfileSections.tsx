'use client';

import '@/lib/market-v2-register';
import './market-v2.css';
import Link from 'next/link';

import { percent, platformName, type ChannelProfile, type ChannelStat, type ChannelVideo } from '@/lib/channel';
import { inDigits } from '@/lib/digits';
import type { ExploreCard } from '@/lib/hire-explore';
import { fromExplore, platformLabel, shortCount, shownPrice, sourceKey, type CreatorPage } from '@/lib/market-v2';
import { formatPaisa } from '@/lib/money';
import { SITE, type NetLocale } from '@/lib/network';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

import { creatorHref, useFormatLabel, useWhere } from './CreatorCardV2';
import { Photo } from './Face';
import { Line, OPEN, PlatformMark, Play } from './icons';

const day = (iso: string, locale: string) =>
  new Intl.DateTimeFormat(locale === 'bn' ? 'bn-BD' : 'en-GB', { day: 'numeric', month: 'short', timeZone: 'Asia/Dhaka' }).format(new Date(iso));

/** One card per channel, each saying who checked its numbers (D2). */
export function Channels({ stats }: { stats: ChannelStat[] }) {
  const { t, locale } = useSession();
  const loc = locale as NetLocale;
  const followers = stats.reduce((sum, stat) => sum + (stat.followers ?? 0), 0);
  return (
    <section id="channels" className="mv-block">
      <div className="mv-head">
        <h2>{t('mv.p.channels')}</h2>
        {followers && stats.length > 1 ? <span className="mv-soft">{t('mv.p.across', { n: shortCount(followers, locale), c: stats.length })}</span> : null}
      </div>
      <div className="mv-channels" data-testid="creator-stats">
        {stats.map((stat) => {
          const name = platformLabel(stat.platform) || platformName(stat.platform);
          const source = sourceKey(stat);
          return (
            <div key={`${stat.platform}:${stat.url}`} className="mv-panel">
              <div className="mv-row">
                <PlatformMark code={stat.platform} size={36} />
                <b className="mv-grow">{name}</b>
                <a className="mv-icon" href={stat.url} target="_blank" rel="noopener noreferrer" aria-label={t('mv.p.openChannel', { platform: name })}>
                  <Line d={OPEN} size={19} />
                </a>
              </div>
              {stat.followers !== null ? (
                <div>
                  <b className="mv-big">{shortCount(stat.followers, locale)}</b> <span className="mv-soft">{t('mv.followersWord')}</span>
                </div>
              ) : null}
              {stat.median_views !== null || stat.engagement_bps !== null ? (
                <div className="mv-channels__two">
                  {stat.median_views !== null ? (
                    <span>
                      <b>{shortCount(stat.median_views, locale)}</b>
                      {t('mv.viewsWord')}
                    </span>
                  ) : null}
                  {stat.engagement_bps !== null ? (
                    <span>
                      <b>{percent(stat.engagement_bps, loc)}</b>
                      {t('mv.engWord')}
                    </span>
                  ) : null}
                </div>
              ) : null}
              <span className={source === 'mv.p.src.told' ? 'mv-source' : 'mv-source mv-source--good'}>
                {t(source, { date: stat.read_at ? day(stat.read_at, locale) : '' })}
              </span>
            </div>
          );
        })}
      </div>
    </section>
  );
}

/** `open`: the creator has a public page, where all the videos are. */
export function Videos({ videos, total, handle, open }: { videos: ChannelVideo[]; total: number; handle: string; open: boolean }) {
  const { t, locale } = useSession();
  return (
    <section id="videos" className="mv-block">
      <div className="mv-head">
        <h2>{t('mv.p.videos')}</h2>
        {open && total > videos.length ? (
          <a className="mv-more" href={`${SITE}/@${handle}?tab=videos`} target="_blank" rel="noopener noreferrer">
            {t('mv.p.allVideos', { n: total })}
          </a>
        ) : null}
      </div>
      <div className="mv-videos">
        {videos.map((video) => (
          <a key={`${video.platform}:${video.content_id}`} className="mv-video" href={video.url} target="_blank" rel="noopener noreferrer">
            <span className="mv-video__top">
              <span className="mv-row">
                <PlatformMark code={video.platform} size={26} />
                {video.views === null ? null : <b>{shortCount(video.views, locale)}</b>}
              </span>
              {video.sponsored ? <span className="mv-pill">{t('mv.p.paidWork')}</span> : null}
            </span>
            <span className="mv-video__play" aria-hidden="true">
              <Play size={20} />
            </span>
            <b className="mv-video__title">{video.title ?? platformLabel(video.platform)}</b>
          </a>
        ))}
      </div>
    </section>
  );
}

/** What their work brought, from finished work only and in bands (D2). */
export function resultFacts(page: CreatorPage, channel: ChannelProfile | null, locale: string): [value: string, label: 'mv.p.fact.orders' | 'mv.p.fact.jobs' | 'mv.p.fact.onTime'][] {
  const record = channel?.hire_record;
  const facts: [string, 'mv.p.fact.orders' | 'mv.p.fact.jobs' | 'mv.p.fact.onTime'][] = [];
  if (page.delivered_band) facts.push([inDigits(page.delivered_band, locale), 'mv.p.fact.orders']);
  if (record?.finished_band) facts.push([inDigits(record.finished_band, locale), 'mv.p.fact.jobs']);
  if (record?.on_time_bps != null) facts.push([percent(record.on_time_bps, locale as NetLocale), 'mv.p.fact.onTime']);
  return facts;
}

export function Results({ facts }: { facts: ReturnType<typeof resultFacts> }) {
  const { t } = useSession();
  return (
    <section id="results" className="mv-panel mv-block">
      <h2>{t('mv.p.resultsTitle')}</h2>
      <div className="mv-boxes">
        {facts.map(([value, label]) => (
          <span key={label}>
            <b>{value}</b>
            <span>{t(label)}</span>
          </span>
        ))}
      </div>
    </section>
  );
}

export function About({ about, handle, open }: { about: ChannelProfile['about']; handle: string; open: boolean }) {
  const { t } = useSession();
  const rows = (
    [
      ['mv.p.languages', about?.languages],
      ['mv.p.style', about?.style_tags],
      ['mv.p.audience', about?.districts],
      ['mv.p.brands', about?.brands],
    ] as const
  ).filter(([, values]) => values?.length);
  return (
    <section id="about" className="mv-panel mv-block">
      <h2>{t('mv.p.about')}</h2>
      {rows.length ? (
        <dl className="mv-about">
          {rows.map(([label, values]) => (
            <div key={label}>
              <dt>{t(label)}</dt>
              <dd>{values?.join(', ')}</dd>
            </div>
          ))}
        </dl>
      ) : null}
      <p className="mv-note">{t('mv.p.contact')}</p>
      {open ? (
        <a className="mv-more" href={`${SITE}/@${handle}`} target="_blank" rel="noopener noreferrer">
          {t('mv.p.public')}
        </a>
      ) : null}
    </section>
  );
}

/** "People also look at": creators close in niche, size and price. */
export function AlsoLookAt({ handle }: { handle: string }) {
  const { t, locale } = useSession();
  const formatLabel = useFormatLabel();
  const where = useWhere();
  const answer = useApi<{ items: ExploreCard[] }>(`/creators/${encodeURIComponent(handle)}/similar`);
  const items = (answer.data?.items ?? []).slice(0, 6).map(fromExplore);
  if (!items.length) return null;
  return (
    <section className="mv-block" data-testid="also-look-at">
      <h2>{t('mv.p.also')}</h2>
      <div className="mv-also">
        {items.map((creator) => {
          const price = shownPrice(creator);
          return (
            <Link key={creator.handle} href={creatorHref(creator.handle)} className="mv-panel">
              <span className="mv-thumb">
                <Photo name={creator.name} url={creator.photo} niche={creator.niches[0]} />
              </span>
              <span className="mv-grow">
                <b>{creator.name}</b>
                <span className="mv-soft">{where(creator)}</span>
                {price?.paisa ? (
                  <b>
                    {price.format ? formatLabel(price.format) : t('mv.from')} {formatPaisa(price.paisa, { locale })}
                  </b>
                ) : null}
              </span>
            </Link>
          );
        })}
      </div>
    </section>
  );
}
