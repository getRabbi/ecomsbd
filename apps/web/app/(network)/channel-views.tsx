import Link from 'next/link';

import {
  availabilityLine, CHANNEL_TABS, count, dateLine, embedUrl, formatName, money, percent, platformName, profileJsonLd,
  termsLine, word, type ChannelProfile, type ChannelStat, type ChannelTab, type ChannelVideo, type ChannelWord,
  type HireRecord, type RatePackage,
} from '@/lib/channel';
import { hireReviewBn, hireReviewEn } from '@/lib/hire-review';
import { starLine, trustBn, trustEn } from '@/lib/market-trust';
import { APP, copy, localPath, SITE, type NetLocale, type Storefront } from '@/lib/network';

import { Grid } from './deal-cards';
import styles from './network.module.css';

/**
 * Pieces of the V6 channel profile (spec §3.1): plain markup, no hooks or
 * state, so the app's server render and the static site's storefront shell
 * (`shells.tsx`) show the same page.
 */

export function hireHref(handle: string, locale: NetLocale, packageId?: string): string {
  const query = new URLSearchParams({ handle, ...(packageId ? { package: packageId } : {}), lang: locale });
  return `${APP}/creators/hire?${query.toString()}`;
}

/** H4: the badges the creator earned (never bought or declared). */
export function BadgeStrip({ badges, locale }: { badges?: string[]; locale: NetLocale }) {
  const known = (badges ?? []).filter((b): b is ChannelWord => b in BADGE_WORDS);
  if (!known.length) return null;
  return (
    <p>
      {known.map((b) => (
        <span key={b} className={styles.badge}>{word(b, locale)}</span>
      ))}
    </p>
  );
}

const BADGE_WORDS = { VERIFIED_VIEWS: 1, TOP_RATED: 1, ON_TIME_PRO: 1, RISING: 1, LIVE_SELLER: 1 } as const;

export function StatsStrip({ stats, locale }: { stats: ChannelStat[]; locale: NetLocale }) {
  if (!stats.length) return null;
  return (
    <div className={styles.grid}>
      {stats.map((s) => (
        <div key={`${s.platform}|${s.url}`} className={styles.panel}>
          <strong>{platformName(s.platform)}</strong>
          <p>
            {s.followers !== null ? `${count(s.followers, locale)} ${word('followers', locale)}` : '—'}{' '}
            <span className={styles.badge}>{word(s.source, locale)}</span>
          </p>
          {s.median_views !== null ? (
            <p className={styles.muted}>{count(s.median_views, locale)} {word('median', locale)}</p>
          ) : null}
          {s.engagement_bps !== null ? (
            <p className={styles.muted}>{percent(s.engagement_bps, locale)} {word('engagement', locale)}</p>
          ) : null}
        </div>
      ))}
    </div>
  );
}

/** H6: what the creator's finished hires say (bands and shares from 5, never a count below). */
export function HireRecordLine({ record, locale }: { record?: HireRecord | null; locale: NetLocale }) {
  if (!record) return null;
  return (
    <p>
      {record.rating && record.reviews ? (
        <span className={styles.badge}>
          {word('rating', locale, { rating: record.rating_avg ?? record.rating, n: count(record.reviews, locale) })}
        </span>
      ) : null}
      {record.finished_band ? (
        <span className={styles.badge}>{word('hires', locale, { n: record.finished_band })}</span>
      ) : null}
      {record.on_time_bps !== undefined ? (
        <span className={styles.badge}>{word('onTime', locale, { n: percent(record.on_time_bps, locale) })}</span>
      ) : null}
    </p>
  );
}

function tagWord(tag: string, locale: NetLocale): string {
  const key = `trust.tag.${tag}`;
  const own = (locale === 'bn' ? hireReviewBn : hireReviewEn) as Record<string, string>;
  const shared = (locale === 'bn' ? trustBn : trustEn) as Record<string, string>;
  return own[key] ?? shared[key] ?? tag;
}

/** The Reviews tab: stars, tags and the month. No text, shop or job (those stay in the workspace). */
export function ReviewsBlock({ record, locale }: { record?: HireRecord | null; locale: NetLocale }) {
  if (!record?.recent?.length) return <p className={styles.muted}>{word('noReviews', locale)}</p>;
  return (
    <section className={styles.panel}>
      {record.tags?.length ? (
        <p>
          <strong>{word('mostSaid', locale)}:</strong>{' '}
          {record.tags.map((tag) => <span key={tag} className={styles.badge}>{tagWord(tag, locale)}</span>)}
        </p>
      ) : null}
      {record.recent.map((review, index) => (
        <p key={`${review.month}-${index}`}>
          <span aria-label={`${review.stars}/5`}>{starLine(review.stars)}</span>{' '}
          <span className={styles.muted}>{review.month}</span>{' '}
          {review.tags.map((tag) => <span key={tag} className={styles.badge}>{tagWord(tag, locale)}</span>)}
        </p>
      ))}
    </section>
  );
}

export function TabBar({ handle, active, locale }: { handle: string; active: ChannelTab; locale: NetLocale }) {
  const base = localPath(`/@${handle}`, locale);
  return (
    <nav className={styles.filters}>
      {CHANNEL_TABS.map((tab) => (
        <Link
          prefetch={false}
          key={tab}
          className={tab === active ? `${styles.chip} ${styles.chipActive}` : styles.chip}
          href={tab === 'home' ? base : `${base}?tab=${tab}`}
        >
          {word(tab, locale)}
        </Link>
      ))}
    </nav>
  );
}

export function VideoGrid({ videos, locale }: { videos: ChannelVideo[]; locale: NetLocale }) {
  if (!videos.length) return <p className={styles.muted}>{word('noVideos', locale)}</p>;
  return (
    <div className={styles.grid}>
      {videos.map((v) => {
        const src = embedUrl(v);
        return (
          <article key={`${v.platform}|${v.content_id}`} className={styles.card}>
            {src ? (
              <iframe
                src={src} title={v.title ?? platformName(v.platform)} loading="lazy" allowFullScreen
                sandbox="allow-scripts allow-same-origin allow-popups allow-presentation"
                style={{ width: '100%', aspectRatio: '16 / 9', border: 0 }}
              />
            ) : null}
            <div className={styles.cardBody}>
              <a className={styles.cardTitle} href={v.url} rel="nofollow noopener" target="_blank">
                {v.title ?? platformName(v.platform)}
              </a>
              <p className={styles.muted}>
                {platformName(v.platform)}
                {v.views !== null ? ` · ${count(v.views, locale)} ${word('views', locale)}` : ''}
                {v.published_at ? ` · ${dateLine(v.published_at, locale)}` : ''}
              </p>
              {v.views !== null ? <span className={styles.badge}>{word(v.source, locale)}</span> : null}
              {v.sponsored ? <span className={styles.badge}>{word('sponsored', locale)}</span> : null}
            </div>
          </article>
        );
      })}
    </div>
  );
}

export function PackageList({
  handle, packages, locale, hire = true,
}: { handle: string; packages: RatePackage[]; locale: NetLocale; hire?: boolean }) {
  return (
    <div className={styles.grid}>
      {packages.map((p) => (
        <article key={p.id} className={styles.panel}>
          <h3>{p.title ?? formatName(p.format, locale)}</h3>
          <p className={styles.muted}>{[formatName(p.format, locale), platformName(p.platform)].filter(Boolean).join(' · ')}</p>
          <p className={styles.earn}>{termsLine(p.terms, locale)}</p>
          <p className={styles.muted}>
            {word('days', locale, { n: count(p.delivery_days, locale) })} · {word('revisions', locale, { n: count(p.revisions, locale) })}
          </p>
          {p.extras.rush_days && p.extras.rush_paisa ? (
            <p className={styles.muted}>
              {word('rush', locale, { n: count(p.extras.rush_days, locale), price: money(p.extras.rush_paisa, locale) })}
            </p>
          ) : null}
          {hire ? <a className={styles.button} href={hireHref(handle, locale, p.id)}>{word('hirePackage', locale)}</a> : null}
        </article>
      ))}
    </div>
  );
}

export function AboutBlock({ about, locale }: { about: ChannelProfile['about']; locale: NetLocale }) {
  if (!about) return null;
  const headline = locale === 'bn' ? about.headline_bn ?? about.headline_en : about.headline_en ?? about.headline_bn;
  const rows: [Parameters<typeof word>[0], string[]][] = [
    ['styles', about.style_tags], ['brands', about.brands], ['districts', about.districts], ['languages', about.languages],
  ];
  return (
    <section className={styles.panel}>
      {headline ? <p>{headline}</p> : null}
      {rows.filter(([, items]) => items.length).map(([key, items]) => (
        <p key={key}><strong>{word(key, locale)}:</strong> {items.join(', ')}</p>
      ))}
    </section>
  );
}

export function HireBar({ handle, channel, locale }: { handle: string; channel: ChannelProfile; locale: NetLocale }) {
  const line = availabilityLine(channel.availability, locale);
  return (
    <p className={styles.filters}>
      {line ? <span className={styles.badge}>{line}</span> : null}
      {channel.rate_from_paisa !== null ? (
        <span className={styles.badge}>{word('from', locale, { price: money(channel.rate_from_paisa, locale) })}</span>
      ) : null}
      {channel.availability?.status !== 'CLOSED' ? (
        <a className={styles.button} href={hireHref(handle, locale)}>{word('hire', locale)}</a>
      ) : null}
      {channel.media_kit ? (
        <Link prefetch={false} className={styles.ghost} href={localPath(`/@${handle}/media-kit`, locale)}>{word('mediaKit', locale)}</Link>
      ) : null}
    </p>
  );
}

/**
 * The storefront's channel page below the header, for the active `?tab=`.
 * `videos` is the Videos tab's full list once it is loaded (else the profile's
 * latest few).
 */
export function ChannelBody({
  store,
  channel,
  locale,
  tab,
  videos,
}: {
  store: Storefront;
  channel: ChannelProfile;
  locale: NetLocale;
  tab: ChannelTab;
  videos: ChannelVideo[];
}) {
  const c = copy[locale];
  const packages = channel.rate_card?.packages ?? [];
  const note = locale === 'bn'
    ? channel.rate_card?.note_bn ?? channel.rate_card?.note_en
    : channel.rate_card?.note_en ?? channel.rate_card?.note_bn;
  const jsonLd = JSON.stringify(profileJsonLd(store, channel, SITE)).replace(/</g, '\\u003c');
  return (
    <>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: jsonLd }} />
      <HireBar handle={store.handle} channel={channel} locale={locale} />
      <BadgeStrip badges={channel.badges} locale={locale} />
      <HireRecordLine record={channel.hire_record} locale={locale} />
      <StatsStrip stats={channel.stats} locale={locale} />
      <TabBar handle={store.handle} active={tab} locale={locale} />
      {tab === 'home' ? (
        <>
          {videos.length ? <VideoGrid videos={videos} locale={locale} /> : null}
          {packages.length ? <PackageList handle={store.handle} packages={packages.slice(0, 3)} locale={locale} /> : null}
          {store.items.length ? <Grid deals={store.items} locale={locale} /> : null}
        </>
      ) : null}
      {tab === 'videos' ? <VideoGrid videos={videos} locale={locale} /> : null}
      {tab === 'rates' ? (
        <>
          {note ? <p>{note}</p> : null}
          {packages.length ? (
            <PackageList handle={store.handle} packages={packages} locale={locale} />
          ) : (
            <p className={styles.muted}>{word(channel.signed_in_only?.includes('rate_card') ? 'signInRates' : 'noRates', locale)}</p>
          )}
        </>
      ) : null}
      {tab === 'reviews' ? <ReviewsBlock record={channel.hire_record} locale={locale} /> : null}
      {tab === 'shop' ? (
        store.items.length ? <Grid deals={store.items} locale={locale} /> : <p className={styles.muted}>{c.storefrontEmpty}</p>
      ) : null}
      {tab === 'about' ? <AboutBlock about={channel.about} locale={locale} /> : null}
    </>
  );
}
