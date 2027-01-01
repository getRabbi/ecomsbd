import { verifiedViews, type SiteConfig } from '@/lib/site-config';
import { PLATFORM_NAMES, siteCopy, type SiteLocale } from '@/lib/site-copy';
import { keepLastWords } from '@/lib/site-text';

import { creatorCta } from './Door';
import { Glyph, type GlyphName } from './glyphs';
import { creatorSignup, sellerSignup } from './links';
import { StatusBadge } from './StatusBadge';
import s from './site.module.css';

/**
 * WP-S2: Seller | Creator, three concrete outcomes each and the role's button.
 * The toggle is two radio buttons (no script): CSS `:has()` shows the checked
 * side, arrow keys move between them, and without `:has()` both sides simply
 * show. "Verified views" carries a badge per platform from the site config.
 */

const ICONS: Record<'seller' | 'creator', GlyphName[]> = {
  seller: ['search', 'truck', 'check'],
  creator: ['target', 'link', 'eye'],
};

export function SplitToggle({
  locale,
  config,
  initial = 'seller',
}: {
  locale: SiteLocale;
  config: SiteConfig;
  initial?: 'seller' | 'creator';
}) {
  const t = siteCopy[locale].split;
  const roles = ['seller', 'creator'] as const;
  return (
    <section className={`${s.section} ${s.toneBand} ${s.split}`} aria-labelledby="split-title" id="split">
      <div className={s.wrap}>
        <div className={s.splitHead}>
          <h2 className={s.h2} id="split-title">
            {keepLastWords(t.title)}
          </h2>
          <fieldset className={s.toggle}>
            <legend className={s.visuallyHidden}>{t.label}</legend>
            {roles.map((role) => (
              <label className={s.toggleOption} key={role}>
                <input
                  className={s.toggleInput}
                  type="radio"
                  name="split-role"
                  value={role}
                  defaultChecked={role === initial}
                />
                <span>{t[role].tab}</span>
              </label>
            ))}
          </fieldset>
        </div>
        {roles.map((role) => (
          <div className={s.splitPanel} data-panel={role} key={role}>
            <ul className={s.outcomes}>
              {t[role].items.map((item, index) => (
                <li className={s.outcome} key={item}>
                  <span className={s.outcomeIcon}>
                    <Glyph name={ICONS[role][index] ?? 'check'} size={22} />
                  </span>
                  <h3 className={s.h3}>{item}</h3>
                  {role === 'creator' && index === 2 ? (
                    <ul className={s.platformList}>
                      {verifiedViews(config).map(({ platform, state }) => (
                        <li key={platform}>
                          {PLATFORM_NAMES[platform] ?? platform}
                          <StatusBadge value={state} locale={locale} feature={`views_${platform}`} />
                        </li>
                      ))}
                    </ul>
                  ) : null}
                </li>
              ))}
            </ul>
            <a
              className={role === 'seller' ? s.btn : s.btnDark}
              href={role === 'seller' ? sellerSignup(locale) : creatorSignup(locale)}
              data-cta={role}
              data-cta-pos="split"
            >
              {role === 'seller' ? siteCopy[locale].hero.seller.cta : creatorCta(locale, config)}
              <Glyph name="arrow" size={18} className={s.arrow} />
            </a>
          </div>
        ))}
      </div>
    </section>
  );
}
