'use client';

import '@/lib/market-v2-register';
import './market-v2.css';
import Link from 'next/link';

import type { ChannelProfile, ChannelVideo } from '@/lib/channel';
import type { ExploreCard } from '@/lib/hire-explore';
import { fromExplore, platformLabel, shortCount } from '@/lib/market-v2';
import { formatPaisa } from '@/lib/money';
import { SITE } from '@/lib/network';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

import { creatorHref, useFormatLabel, useWhere } from './CreatorCardV2';
import { Photo } from './Face';
import { PlatformMark, Play } from './icons';
import { useWholePrice } from './useWholePrice';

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
export function AlsoLookAt({ handle, priced }: { handle: string; /** `false`: no price of a paid video (D9). */ priced: boolean }) {
  const { t, locale } = useSession();
  const formatLabel = useFormatLabel();
  const where = useWhere();
  const answer = useApi<{ items: ExploreCard[] }>(`/creators/${encodeURIComponent(handle)}/similar`);
  const items = (answer.data?.items ?? []).slice(0, 6).map(fromExplore);
  const priceOf = useWholePrice(items, priced);
  if (!items.length) return null;
  return (
    <section className="mv-block" data-testid="also-look-at">
      <h2>{t('mv.p.also')}</h2>
      <div className="mv-also">
        {items.map((creator) => {
          const price = priceOf(creator);
          return (
            <Link key={creator.handle} href={creatorHref(creator.handle)} className="mv-panel">
              <span className="mv-thumb">
                <Photo name={creator.name} url={creator.photo} niche={creator.niches[0]} />
              </span>
              <span className="mv-grow">
                <b>{creator.name}</b>
                <span className="mv-soft">{where(creator)}</span>
                {price ? (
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
