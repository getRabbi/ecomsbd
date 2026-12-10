import type { SiteConfig } from '@/lib/site-config';
import { siteCopy, type SiteLocale } from '@/lib/site-copy';

import { Door, type Role } from './Door';
import { SectionHead } from './parts';
import s from './site.module.css';

/**
 * WP-S2: the page's last word — the doors again, compact and without the
 * hero object. A role page ends on its own door only.
 */
export function FinalDoors({
  locale,
  config,
  roles = ['seller', 'creator'],
  creatorHref,
}: {
  locale: SiteLocale;
  config: SiteConfig;
  roles?: Role[];
  creatorHref?: string;
}) {
  const t = siteCopy[locale];
  return (
    <section className={`${s.section} ${s.toneBand} ${s.final}`} aria-labelledby="final-title" id="start">
      <div className={s.wrap}>
        <SectionHead eyebrow={t.nav.getStarted} title={t.hero.title} id="final-title" center />
        <div className={`${s.finalGrid} ${roles.length === 1 ? s.finalOne : ''}`}>
          {roles.map((role) => (
            <Door
              key={role}
              role={role}
              locale={locale}
              config={config}
              position="final"
              variant="compact"
              heading="h3"
              href={role === 'creator' ? creatorHref : undefined}
            />
          ))}
        </div>
      </div>
    </section>
  );
}
