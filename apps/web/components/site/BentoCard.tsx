import type { ReactNode } from 'react';

import { workModes, type FeatureKey, type SiteConfig } from '@/lib/site-config';
import { siteCopy, type SiteLocale } from '@/lib/site-copy';

import { RequestAccess, SectionHead } from './parts';
import { BidTable, DealSpecimen, HireTimeline, SwarmSlots } from './Specimens';
import { StatusBadge } from './StatusBadge';
import s from './site.module.css';

/**
 * WP-S2: "Four ways to work together" as a 2×2 bento. Each card is the mode,
 * its status from the site config, and a small piece of the real screen with
 * one "Sample" label. `detail` (/sell, /how-it-works) adds how it is paid and
 * "Request access" while the mode is in early access.
 */

export function BentoCard({
  title,
  body,
  pay,
  status,
  feature,
  preview,
  locale,
  detail,
}: {
  title: string;
  body: string;
  pay?: string;
  status: ReturnType<typeof workModes>['commission'];
  feature: FeatureKey;
  preview: ReactNode;
  locale: SiteLocale;
  detail: boolean;
}) {
  const t = siteCopy[locale];
  return (
    <article className={s.bento} aria-labelledby={`mode-${feature}`}>
      <div className={s.bentoTop}>
        <h3 className={s.h3} id={`mode-${feature}`}>
          {title}
        </h3>
        <StatusBadge value={status} locale={locale} feature={feature} />
      </div>
      <p className={s.bentoBody}>{body}</p>
      {detail && pay ? (
        <dl className={s.modePay}>
          <dt>{t.modes.payLabel}</dt>
          <dd>{pay}</dd>
        </dl>
      ) : null}
      {detail ? <RequestAccess value={status} feature={feature} locale={locale} /> : null}
      <div className={s.well}>
        <span className={s.sample}>{t.common.sample}</span>
        {preview}
      </div>
    </article>
  );
}

export function Bento({
  locale,
  config,
  detail = false,
}: {
  locale: SiteLocale;
  config: SiteConfig;
  detail?: boolean;
}) {
  const t = siteCopy[locale].modes;
  const status = workModes(config);
  const previews = {
    commission: <DealSpecimen locale={locale} />,
    campaign: <BidTable locale={locale} verified={config.verified_platforms} />,
    direct: <HireTimeline locale={locale} />,
    swarm: <SwarmSlots locale={locale} />,
  };
  const keys = ['commission', 'campaign', 'direct', 'swarm'] as const;
  return (
    <section className={s.section} aria-labelledby="modes-title" id="ways">
      <div className={s.wrap}>
        <SectionHead eyebrow={t.eyebrow} title={t.title} lead={t.lead} id="modes-title" center />
        <div className={s.bentoGrid}>
          {keys.map((key) => (
            <BentoCard
              key={key}
              title={t.items[key].name}
              body={t.items[key].body}
              pay={t.items[key].pay}
              status={status[key]}
              feature={key}
              preview={previews[key]}
              locale={locale}
              detail={detail}
            />
          ))}
        </div>
      </div>
    </section>
  );
}
