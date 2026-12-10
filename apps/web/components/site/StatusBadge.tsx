import type { Availability } from '@/lib/site-config';
import { siteCopy, type SiteLocale } from '@/lib/site-copy';
import { STATIC_SITE } from '@/lib/site-static';

import { LiveBadge } from './live';
import s from './site.module.css';

/**
 * WP-S2: the one status mark on the site — LIVE, EARLY_ACCESS or COMING_SOON,
 * always from the site config. `feature` names what it describes (a
 * `FeatureKey`, or `paid_work` for "any hire mode"), so the quality gate can
 * check every badge on a page against the config it was rendered from.
 */
export function StatusBadge({
  value,
  locale,
  feature,
}: {
  value: Availability;
  locale: SiteLocale;
  feature: string;
}) {
  const t = siteCopy[locale].common;
  if (STATIC_SITE) {
    // The static site: the build's (conservative) status until the live config answers.
    return (
      <LiveBadge
        feature={feature}
        initial={value}
        labels={{ LIVE: t.live, EARLY_ACCESS: t.early, COMING_SOON: t.soon }}
        classes={{ LIVE: s.badgeLive, EARLY_ACCESS: s.badgeEarly, COMING_SOON: s.badgeSoon }}
        base={`${s.badge} ${s.badgeStatic}`}
      />
    );
  }
  const [cls, text] =
    value === 'LIVE' ? [s.badgeLive, t.live] : value === 'EARLY_ACCESS' ? [s.badgeEarly, t.early] : [s.badgeSoon, t.soon];
  return (
    <span className={`${s.badge} ${cls}`} data-status={value} data-feature={feature}>
      {text}
    </span>
  );
}
