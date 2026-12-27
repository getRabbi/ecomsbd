'use client';

import '@/lib/market-v2-register';
import './market-v2.css';
import Link from 'next/link';

import { inDigits } from '@/lib/digits';
import { platformLabel, type SoldVideo } from '@/lib/market-v2';
import { useSession } from '@/lib/session';

import { creatorHref } from './CreatorCardV2';
import { Photo } from './Face';
import { Play } from './icons';

const SHOWN = 6;

/** Posts whose orders were delivered, as a band; never the shop, never the count (D2). */
export function SoldVideos({ items }: { items: SoldVideo[] }) {
  const { t, locale } = useSession();
  if (!items.length) return null;
  return (
    <section className="mv-block" data-testid="sold-videos">
      <div className="mv-head mv-head--near">
        <h2>{t('mv.s.title')}</h2>
        <span className="mv-soft">{t('mv.s.sub')}</span>
      </div>
      <div className="mv-rail">
        {items.slice(0, SHOWN).map((item) => (
          <Link key={item.creator.id} href={creatorHref(item.creator.handle ?? '')} className="mv-tile mv-tile--sold">
            <Photo name={item.creator.name} url={item.creator.image_url} niche={item.creator.category} />
            <span className="mv-shade" />
            <span className="mv-tile__play" aria-hidden="true">
              <Play size={17} />
            </span>
            <span className="mv-tile__words">
              <b className="mv-tile__band">{inDigits(item.band, locale)}</b>
              <span>{t('mv.s.unit', { n: item.days })}</span>
              <span className="mv-tile__by">{[item.creator.name, platformLabel(item.platform)].filter(Boolean).join(' · ')}</span>
            </span>
          </Link>
        ))}
      </div>
    </section>
  );
}
