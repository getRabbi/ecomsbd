import Link from 'next/link';

import { getCategories, getDirectory, getSiteConfig, perRequest } from '@/lib/site-api';
import {
  creatorSignupHref,
  DIRECTORY_PLATFORMS,
  DIRECTORY_SORTS,
  directoryQuery,
  type DirectoryQuery,
} from '@/lib/site-config';
import { PLATFORM_NAMES, siteCopy, sitePath, type SiteLocale } from '@/lib/site-copy';

import { creatorCta } from './Door';
import { Glyph } from './glyphs';
import { PageHead } from './parts';
import { sellerSignup } from './links';
import { SiteShell } from './SiteChrome';
import { CreatorCard } from './Specimens';
import s from './site.module.css';

/**
 * WP-S3: ecomsbd.com/explore — the public creator directory
 * (`GET /v1/public/market/creators`). A plain GET form filters it, so the page
 * works without script and every filtered view has its own URL. While the
 * public network is off the page says the directory is opening in stages.
 */

function moreHref(locale: SiteLocale, query: DirectoryQuery, offset: number): string {
  const params = new URLSearchParams({ sort: query.sort, offset: String(offset) });
  if (query.niche) params.set('niche', query.niche);
  if (query.platform) params.set('platform', query.platform);
  return `${sitePath('/explore', locale)}?${params.toString()}`;
}

export async function ExplorePage({
  locale,
  search,
}: {
  locale: SiteLocale;
  search: Record<string, string | string[] | undefined>;
}) {
  await perRequest();
  const config = await getSiteConfig();
  const t = siteCopy[locale].explorePage;
  const hero = siteCopy[locale].hero;
  const query = directoryQuery(search);
  const [page, categories] = config.market.public
    ? await Promise.all([getDirectory(query), getCategories()])
    : [null, []];
  const names = Object.fromEntries(categories.map((c) => [c.slug, locale === 'bn' ? c.name_bn : c.name_en]));
  return (
    <SiteShell locale={locale} config={config} path="/explore">
      <PageHead eyebrow={t.eyebrow} title={t.title} lead={t.lead} />
      <section className={`${s.section} ${s.sectionTight}`} aria-label={t.title} id="directory">
        <div className={s.wrap}>
          {page === null ? (
            <div className={s.closedPanel}>
              {/* No status badge: this panel is the closed state, and a badge that follows the
                  live config said "Live" above "opening in stages" (E4). */}
              <h2 className={s.h3}>{t.closedTitle}</h2>
              <p className={s.body}>{t.closedBody}</p>
              <div className={s.pageCtas}>
                <a className={s.btn} href={sellerSignup(locale)} data-cta="seller" data-cta-pos="final">
                  <Glyph name="store" size={20} />
                  {hero.seller.cta}
                </a>
                <a className={s.btnDark} href={creatorSignupHref(locale)} data-cta="creator" data-cta-pos="final">
                  <Glyph name="play" size={20} />
                  {creatorCta(locale, config)}
                </a>
              </div>
            </div>
          ) : (
            <>
              <form className={s.filters} method="get" action={sitePath('/explore', locale)} aria-label={t.filters}>
                <label>
                  <span>{t.sort}</span>
                  <select name="sort" defaultValue={query.sort}>
                    {DIRECTORY_SORTS.map((sort) => (
                      <option key={sort} value={sort}>
                        {t.sorts[sort]}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  <span>{t.niche}</span>
                  <select name="niche" defaultValue={query.niche ?? ''}>
                    <option value="">{t.anyNiche}</option>
                    {categories.map((c) => (
                      <option key={c.slug} value={c.slug}>
                        {names[c.slug]}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  <span>{t.platform}</span>
                  <select name="platform" defaultValue={query.platform ?? ''}>
                    <option value="">{t.anyPlatform}</option>
                    {DIRECTORY_PLATFORMS.map((p) => (
                      <option key={p} value={p}>
                        {PLATFORM_NAMES[p] ?? p}
                      </option>
                    ))}
                  </select>
                </label>
                <button className={s.btnGhost} type="submit">
                  {t.apply}
                </button>
              </form>
              {page.items.length ? (
                <div className={s.stripGrid}>
                  {page.items.map((creator) => (
                    <CreatorCard creator={creator} locale={locale} niches={names} key={creator.handle} />
                  ))}
                </div>
              ) : (
                <p className={s.body}>{t.empty}</p>
              )}
              {page.next_offset !== null ? (
                <div className={s.howMore}>
                  <Link prefetch={false} className={s.textLink} href={moreHref(locale, query, page.next_offset)}>
                    {t.more}
                    <Glyph name="arrow" size={18} className={s.arrow} />
                  </Link>
                </div>
              ) : null}
            </>
          )}
        </div>
      </section>
    </SiteShell>
  );
}
