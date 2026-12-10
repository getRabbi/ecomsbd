import { siteCopy, type SiteLocale } from '@/lib/site-copy';

import { SectionHead } from './parts';
import { DashboardPreview, PreviewChip } from './Specimens';
import s from './site.module.css';

/**
 * WP-S2: the business dashboard, in a laptop. The lid leans back 12° and
 * straightens as it comes into view (scroll-driven, CSS only); without that
 * support, or with reduced motion, it simply stands straight.
 */
export function LaptopFrame({ locale }: { locale: SiteLocale }) {
  const t = siteCopy[locale].business;
  return (
    <section className={s.section} aria-labelledby="business-title" id="business">
      <div className={s.wrap}>
        <SectionHead eyebrow={t.eyebrow} title={t.title} lead={t.body} id="business-title" center />
        <div className={s.laptop}>
          <div className={s.laptopLid}>
            <div className={s.laptopScreen}>
              <span className={s.laptopLabel}>
                <PreviewChip locale={locale} shop />
              </span>
              <DashboardPreview locale={locale} />
            </div>
          </div>
          <div className={s.laptopBase} aria-hidden="true" />
        </div>
      </div>
    </section>
  );
}
