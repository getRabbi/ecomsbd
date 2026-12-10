import type { ReactNode } from 'react';

import { paidWorkLive, type CtaPosition, type SiteConfig } from '@/lib/site-config';
import { siteCopy, type SiteLocale } from '@/lib/site-copy';
import { STATIC_SITE } from '@/lib/site-static';
import { keepLastWords } from '@/lib/site-text';

import { Glyph } from './glyphs';
import { CREATOR_SIGNUP, SELLER_SIGNUP } from './links';
import { LiveCreatorCta } from './live';
import { StatusBadge } from './StatusBadge';
import s from './site.module.css';

/**
 * WP-S2: a door — one audience's card with its promise and its one action.
 * The home shows two side by side ("Two doors"); `/sell` and `/earn` open with
 * one enlarged; the page ends with both again, compact.
 */

export type Role = 'seller' | 'creator';

/**
 * The creator button says "Join" only while sign-up is open to everyone. On the
 * static site both are laid out and the live config picks one.
 */
export function creatorCta(locale: SiteLocale, config: SiteConfig): ReactNode {
  const t = siteCopy[locale].hero.creator;
  if (STATIC_SITE) return <LiveCreatorCta open={t.cta} closed={t.ctaEarly} />;
  return config.market.creator_signup === 'OPEN' ? t.cta : t.ctaEarly;
}

export function Door({
  role,
  locale,
  config,
  position,
  variant = 'hero',
  heading = 'h2',
  href,
  title,
  extra,
}: {
  role: Role;
  locale: SiteLocale;
  config: SiteConfig;
  position: CtaPosition;
  variant?: 'hero' | 'compact' | 'large';
  heading?: 'h1' | 'h2' | 'h3';
  /** The sign-up link; a creator's invite (`?ref=`) passes its own. */
  href?: string;
  /** The enlarged door's headline; its role name then becomes the eyebrow. */
  title?: string;
  extra?: ReactNode;
}) {
  const t = siteCopy[locale].hero[role];
  const id = `door-${role}${variant === 'compact' ? '-final' : ''}`;
  const Heading = heading;
  const early = role === 'creator' && !paidWorkLive(config);
  const cta = role === 'seller' ? t.cta : creatorCta(locale, config);
  const variantClass = variant === 'large' ? s.doorLarge : variant === 'compact' ? s.doorCompact : s.doorHero;
  return (
    <article
      className={`${s.door} ${variantClass}`}
      data-role={role}
      id={id}
      aria-labelledby={`${id}-title`}
    >
      <div className={s.doorTop}>
        <span className={s.doorIcon}>
          <Glyph name={role === 'seller' ? 'store' : 'play'} size={variant === 'large' ? 26 : 22} />
        </span>
        {title ? (
          <p className={s.doorEyebrow}>{t.title}</p>
        ) : (
          <Heading className={s.doorTitle} id={`${id}-title`}>
            {t.title}
          </Heading>
        )}
      </div>
      {title ? (
        <Heading className={s.doorHeadline} id={`${id}-title`}>
          {keepLastWords(title)}
        </Heading>
      ) : null}
      <div className={s.doorCopy}>
        <p className={s.doorLine}>{keepLastWords(t.line1)}</p>
        <p className={s.doorLine}>
          {keepLastWords(t.line2)}
          {early ? (
            <>
              {' '}
              <StatusBadge value="EARLY_ACCESS" locale={locale} feature="paid_work" />
            </>
          ) : null}
        </p>
      </div>
      <div className={s.doorActions}>
        <a
          className={role === 'seller' ? s.btn : s.btnDark}
          href={href ?? (role === 'seller' ? SELLER_SIGNUP : CREATOR_SIGNUP)}
          data-cta={role}
          data-cta-pos={position}
          {...(position === 'hero' ? { 'data-hero-cta': role } : {})}
        >
          {cta}
          <Glyph name="arrow" size={18} className={s.arrow} />
        </a>
        {extra}
      </div>
    </article>
  );
}
