import { requestAccessHref, type SiteConfig } from '@/lib/site-config';
import type { SiteLocale } from '@/lib/site-copy';
import { siteWords } from '@/lib/site-words';

import { Glyph } from './glyphs';
import { StatusBadge } from './StatusBadge';
import s from './site.module.css';

/** What opens in stages, on `/sell` (D12), each with its live state. */
const STAGES = ['campaign', 'direct', 'swarm', 'cpm'] as const;

export function Stages({ locale, config }: { locale: SiteLocale; config: SiteConfig }) {
  const t = siteWords[locale].stages;
  return (
    <section className={s.section} aria-labelledby="stages-title" id="stages">
      <div className={s.wrap}>
        <div className={s.head}>
          <h2 className={s.h2} id="stages-title">
            {t.title}
          </h2>
          <p className={s.lead}>{t.line}</p>
        </div>
        <ul className={s.lines}>
          {STAGES.map((key) => (
            <li key={key}>
              <span>{t[key]}</span>
              <StatusBadge value={config.status[key]} locale={locale} feature={key} />
            </li>
          ))}
        </ul>
        <a className={s.requestLink} href={requestAccessHref('campaign', locale)}>
          {t.ask}
          <Glyph name="arrow" size={16} className={s.arrow} />
        </a>
      </div>
    </section>
  );
}

/** What support looks at before a creator's first deal, on `/earn`. */
export function Verified({ locale }: { locale: SiteLocale }) {
  const t = siteWords[locale].verified;
  return (
    <section className={s.section} aria-labelledby="verified-title" id="verified">
      <div className={s.wrap}>
        <div className={s.head}>
          <h2 className={s.h2} id="verified-title">
            {t.title}
          </h2>
          <p className={s.lead}>{t.line}</p>
        </div>
        <ul className={s.lines}>
          {t.items.map((item) => (
            <li key={item}>
              <Glyph name="check" size={20} />
              <span>{item}</span>
            </li>
          ))}
        </ul>
        <p className={s.small}>{t.note}</p>
      </div>
    </section>
  );
}
