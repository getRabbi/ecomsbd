'use client';

import '@/lib/market-v2-register';
import './market-v2.css';

import { toast } from '@/components/glass/toast';
import { availabilityLine, percent, word, type ChannelProfile, type ChannelWord } from '@/lib/channel';
import { inDigits } from '@/lib/digits';
import { ratingText } from '@/lib/market-trust';
import { cardWords, firstName, hasPublicPage, type CreatorPage, type TodayCard } from '@/lib/market-v2';
import { SITE, type NetLocale } from '@/lib/network';
import { useSession } from '@/lib/session';
import { categoryText } from '@/lib/words';

import type { CreatorActions, Subject } from './actions';
import { SaveButton } from './CreatorCardV2';
import { Face, Photo } from './Face';
import { Line, SHARE, TICK, VerifiedMark } from './icons';

const BADGES = ['VERIFIED_VIEWS', 'TOP_RATED', 'ON_TIME_PRO', 'RISING', 'LIVE_SELLER'];

/** The top of a creator's page: photo, name, availability, words, badges and four facts. */
export function ProfileHero({
  page,
  channel,
  subject,
  actions,
  today,
  onToday,
}: {
  page: CreatorPage;
  channel: ChannelProfile | null;
  subject: Subject;
  actions: CreatorActions;
  /** Their card of today, when they have one. */
  today: TodayCard | null;
  onToday: () => void;
}) {
  const { t, locale } = useSession();
  const loc = locale as NetLocale;
  const { creator } = subject;
  const bio = locale === 'bn' ? (page.bio_bn ?? page.bio_en) : (page.bio_en ?? page.bio_bn);
  const availability = availabilityLine(channel?.availability ?? null, loc);
  const open = availability === word('open', loc);
  const record = channel?.hire_record;
  const facts: [string, string][] = [];
  if (creator.rating && creator.reviews) facts.push([ratingText(creator.rating, locale), t('mv.p.fact.reviews', { n: creator.reviews })]);
  if (page.delivered_band) facts.push([inDigits(page.delivered_band, locale), t('mv.p.fact.orders')]);
  if (record?.on_time_bps != null) facts.push([percent(record.on_time_bps, loc), t('mv.p.fact.onTime')]);
  if (record?.finished_band) facts.push([inDigits(record.finished_band, locale), t('mv.p.fact.jobs')]);

  async function share() {
    const url = `${SITE}/@${page.handle}`;
    try {
      if (navigator.share) await navigator.share({ title: page.display_name, url });
      else {
        await navigator.clipboard.writeText(url);
        toast(t('mv.p.shared'));
      }
    } catch {
      // Closed without sharing.
    }
  }

  return (
    <section className="mv-hero" data-testid="creator-hero">
      <div className="mv-hero__photo">
        <Photo name={creator.name} url={creator.photo} niche={creator.niches[0]} eager />
        {today ? (
          <button type="button" className="mv-hero__today" onClick={onToday} data-testid="profile-today">
            <Face name={creator.name} url={today.image_url ?? creator.photo} niche={creator.niches[0]} size={40} />
            <span className="mv-grow">
              <b>{cardWords(today, t as never, locale).line}</b>
              <span>{t('mv.p.seeToday', { name: firstName(creator.name) })}</span>
            </span>
          </button>
        ) : null}
      </div>
      <div className="mv-hero__facts">
        <div className="mv-head">
          {availability ? (
            <span className="mv-open" data-on={open || undefined}>
              {availability}
            </span>
          ) : (
            <span />
          )}
          <span className="mv-row">
            {hasPublicPage(page) ? (
              <button type="button" className="mv-icon" onClick={() => void share()} aria-label={t('mv.p.share')}>
                <Line d={SHARE} />
              </button>
            ) : null}
            <SaveButton subject={subject} actions={actions} className="mv-icon" />
          </span>
        </div>
        <div>
          <h1>
            {creator.name}
            {creator.verified ? <VerifiedMark label={t('mv.verified')} size={28} /> : null}
          </h1>
          <p className="mv-soft">
            @{page.handle} · {t('mv.p.level', { n: page.level })}
            {creator.districts[0] ? ` · ${t('mv.audience', { place: creator.districts[0] })}` : ''}
          </p>
        </div>
        {hasPublicPage(page) ? null : (
          <p className="mv-note" role="note" data-testid="private-profile">
            {t('mv.p.private')}
          </p>
        )}
        {bio ? <p className="mv-hero__bio">{bio}</p> : null}
        <div className="mv-tags">
          {page.niches.map((niche) => (
            <span key={niche} className="mv-tag">
              {categoryText(niche, locale)}
            </span>
          ))}
          {(channel?.badges ?? [])
            .filter((code) => BADGES.includes(code))
            .map((code) => (
              <span key={code} className="mv-tag mv-tag--good">
                <Line d={TICK} size={15} width={3} />
                {word(code as ChannelWord, loc)}
              </span>
            ))}
        </div>
        {facts.length ? (
          <div className="mv-facts">
            {facts.map(([value, label]) => (
              <span key={label}>
                <b>{value}</b>
                <span>{label}</span>
              </span>
            ))}
          </div>
        ) : null}
      </div>
    </section>
  );
}
