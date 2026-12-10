import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound, permanentRedirect } from 'next/navigation';
import type { ReactNode } from 'react';

import { channelTab, dateLine, profileJsonLd, word, type ChannelProfile, type ChannelVideo } from '@/lib/channel';
import { studioHref } from '@/lib/market-growth';
import { publicGet } from '@/lib/network-api';
import {
  APP,
  copy,
  dealsQuery,
  fill,
  localPath,
  money,
  number,
  perDelivered,
  plainTerms,
  productJsonLd,
  simulate,
  SITE,
  takeHref,
  title,
  toBangla,
  type Category,
  type DealCard,
  type DealDetail,
  type DealPage,
  type NetLocale,
  type SellerPage,
  type Storefront,
} from '@/lib/network';

import {
  AboutBlock, BadgeStrip, HireBar, HireRecordLine, PackageList, ReviewsBlock, StatsStrip, TabBar, VideoGrid,
} from './channel-views';
import { LandingForm } from './landing-form';
import { PrintButton } from './print-button';
import styles from './network.module.css';

/**
 * The public ecomsbd Network pages (V5 WP-M1.4), server-rendered in English
 * and Bangla. Each route file under `(network)` passes its locale here.
 */

type Search = Record<string, string | string[] | undefined>;

function one(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

export function alternates(path: string, locale: NetLocale): Metadata['alternates'] {
  return {
    canonical: `${SITE}${localPath(path, locale)}`,
    languages: { en: `${SITE}${path}`, bn: `${SITE}/bn${path}` },
  };
}

export function Shell({
  locale,
  path,
  children,
}: {
  locale: NetLocale;
  path: string;
  children: ReactNode;
}) {
  const c = copy[locale];
  const other: NetLocale = locale === 'bn' ? 'en' : 'bn';
  return (
    <div className={styles.site} lang={locale}>
      <header className={styles.header}>
        <Link prefetch={false} href={localPath('/deals', locale)} className={styles.brand}>
          {c.network}
        </Link>
        <nav className={styles.nav} aria-label={c.network}>
          <Link prefetch={false} href={localPath('/deals', locale)}>{c.deals}</Link>
          <Link prefetch={false} href={localPath('/earn', locale)}>{c.earn}</Link>
          <a href={locale === 'bn' ? `${SITE}/bn` : SITE}>{c.forSellers}</a>
          <Link prefetch={false} href={localPath(path, other)} hrefLang={other}>
            {c.language}
          </Link>
        </nav>
      </header>
      <main className={styles.main}>{children}</main>
      <footer className={styles.footer}>© ecomsbd · {c.network}</footer>
    </div>
  );
}

function Card({ deal, locale, orderCode }: { deal: DealCard; locale: NetLocale; orderCode?: string | null }) {
  const c = copy[locale];
  // On a storefront the shopper orders through the creator's link (WP-M2.3).
  const href = orderCode ? `/go/${orderCode}` : localPath(`/deals/${deal.slug}`, locale);
  if (orderCode) {
    return (
      <article className={styles.card}>
        <a href={href} tabIndex={-1} aria-hidden="true">
          {deal.image_urls[0] ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img className={styles.thumb} src={deal.image_urls[0]} alt="" loading="lazy" />
          ) : (
            <div className={styles.thumb} />
          )}
        </a>
        <div className={styles.cardBody}>
          <a href={href} className={styles.cardTitle}>
            {title(deal, locale)}
          </a>
          <span className={styles.muted}>
            {c.price}: {money(deal.display_price_paisa, locale)} · {fill(c.by, { seller: deal.seller_name })}
          </span>
          <a className={styles.button} href={href} rel="nofollow">
            {c.order}
          </a>
        </div>
      </article>
    );
  }
  return (
    <article className={styles.card}>
      <Link prefetch={false} href={href} tabIndex={-1} aria-hidden="true">
        {deal.image_urls[0] ? (
          // Presigned storage links; no image optimiser on this plan.
          // eslint-disable-next-line @next/next/no-img-element
          <img className={styles.thumb} src={deal.image_urls[0]} alt="" loading="lazy" />
        ) : (
          <div className={styles.thumb} />
        )}
      </Link>
      <div className={styles.cardBody}>
        <Link prefetch={false} href={href} className={styles.cardTitle}>
          {title(deal, locale)}
        </Link>
        <span className={styles.muted}>
          {c.price}: {money(deal.display_price_paisa, locale)} · {fill(c.by, { seller: deal.seller_name })}
        </span>
        <span className={styles.earn}>{perDelivered(deal, locale)}</span>
        {deal.creators_earning_band ? (
          <span className={styles.muted}>
            {fill(c.creatorsEarning, { band: locale === 'bn' ? toBangla(deal.creators_earning_band) : deal.creators_earning_band })}
          </span>
        ) : null}
        <a className={styles.button} href={takeHref(deal.slug)}>
          {c.takeDeal}
        </a>
      </div>
    </article>
  );
}

function Grid({ deals, locale }: { deals: (DealCard & { order_code?: string | null })[]; locale: NetLocale }) {
  return (
    <div className={styles.grid}>
      {deals.map((deal) => (
        <Card key={deal.slug} deal={deal} locale={locale} orderCode={deal.order_code} />
      ))}
    </div>
  );
}

// ------------------------------------------------------------------ /deals ---

export function dealsMetadata(locale: NetLocale): Metadata {
  const c = copy[locale];
  return {
    title: `${c.dealsTitle} | ${c.network}`,
    description: c.dealsSub,
    alternates: alternates('/deals', locale),
    robots: { index: true, follow: true },
  };
}

export async function DealsView({ locale, searchParams }: { locale: NetLocale; searchParams: Search }) {
  const c = copy[locale];
  const category = one(searchParams.category);
  const q = one(searchParams.q);
  const sort = one(searchParams.sort);
  const cursor = one(searchParams.cursor);
  const [page, categories] = await Promise.all([
    publicGet<DealPage>('/deals', dealsQuery({ category, q, sort, cursor })),
    publicGet<{ items: Category[] }>('/categories'),
  ]);
  if (!page.ok && page.status === 404) {
    notFound();
  }
  const path = '/deals';
  const base = localPath(path, locale);
  return (
    <Shell locale={locale} path={path}>
      <section className={styles.hero}>
        <h1>{c.dealsTitle}</h1>
        <p className={styles.sub}>{c.dealsSub}</p>
      </section>
      <form className={styles.search} action={base} method="get" role="search">
        <input type="search" name="q" defaultValue={q ?? ''} placeholder={c.searchPlaceholder} aria-label={c.search} />
        {category ? <input type="hidden" name="category" value={category} /> : null}
        <select name="sort" defaultValue={sort ?? 'recommended'} aria-label={c.sortRecommended}>
          <option value="recommended">{c.sortRecommended}</option>
          <option value="new">{c.sortNew}</option>
          <option value="commission">{c.sortCommission}</option>
        </select>
        <button className={styles.button} type="submit">
          {c.search}
        </button>
      </form>
      {categories.ok ? (
        <nav className={styles.filters} aria-label={c.deals}>
          <Link prefetch={false} className={category ? styles.chip : styles.chipActive} href={`${base}${dealsQuery({ q, sort })}`}>
            {c.all}
          </Link>
          {categories.data.items.map((item) => (
            <Link prefetch={false}
              key={item.slug}
              className={category === item.slug ? styles.chipActive : styles.chip}
              href={`${base}${dealsQuery({ category: item.slug, q, sort })}`}
            >
              {locale === 'bn' ? item.name_bn : item.name_en}
            </Link>
          ))}
        </nav>
      ) : null}
      {!page.ok ? (
        <p className={styles.muted}>{c.unavailable}</p>
      ) : page.data.items.length === 0 ? (
        <p className={styles.muted}>{c.empty}</p>
      ) : (
        <>
          <Grid deals={page.data.items} locale={locale} />
          {page.data.next_cursor ? (
            <p style={{ textAlign: 'center', marginTop: 24 }}>
              <Link prefetch={false} className={styles.ghost} href={`${base}${dealsQuery({ category, q, sort, cursor: page.data.next_cursor })}`}>
                {c.loadMore}
              </Link>
            </p>
          ) : null}
        </>
      )}
    </Shell>
  );
}

// ----------------------------------------------------------- /deals/[slug] ---

async function loadDeal(slug: string) {
  return publicGet<DealDetail>(`/deals/${encodeURIComponent(slug)}`);
}

export async function dealMetadata(slug: string, locale: NetLocale): Promise<Metadata> {
  const result = await loadDeal(slug);
  if (!result.ok) {
    return { title: copy[locale].network, robots: { index: false, follow: false } };
  }
  const deal = result.data;
  const description = (locale === 'bn' ? deal.description_bn : deal.description_en) ?? copy[locale].dealsSub;
  return {
    title: `${title(deal, locale)} | ${copy[locale].network}`,
    description: description.slice(0, 160),
    alternates: alternates(`/deals/${deal.slug}`, locale),
    openGraph: { images: deal.image_urls.slice(0, 1) },
    robots: { index: true, follow: true },
  };
}

export async function DealView({ slug, locale }: { slug: string; locale: NetLocale }) {
  const c = copy[locale];
  const result = await loadDeal(slug);
  if (!result.ok) {
    notFound();
  }
  const deal = result.data;
  const description = locale === 'bn' ? deal.description_bn ?? deal.description_en : deal.description_en;
  return (
    <Shell locale={locale} path={`/deals/${deal.slug}`}>
      <script
        type="application/ld+json"
        // Built from the public projection only; JSON-encoded.
        dangerouslySetInnerHTML={{ __html: JSON.stringify(productJsonLd(deal, locale)).replace(/</g, '\\u003c') }}
      />
      <div className={styles.detail}>
        <div className={styles.gallery}>
          {deal.image_urls.length ? (
            deal.image_urls.map((url) => (
              // eslint-disable-next-line @next/next/no-img-element
              <img key={url} className={styles.thumb} src={url} alt="" />
            ))
          ) : (
            <div className={styles.thumb} />
          )}
        </div>
        <div>
          <h1>{title(deal, locale)}</h1>
          <p className={styles.muted}>
            {c.price}: {money(deal.display_price_paisa, locale)} · {fill(c.by, { seller: deal.seller_name })}
          </p>
          <p className={styles.earn} style={{ fontSize: 22 }}>
            {perDelivered(deal, locale)}
          </p>
          <a className={styles.button} href={takeHref(deal.slug)}>
            {c.takeDeal}
          </a>
          {description ? <p style={{ whiteSpace: 'pre-line' }}>{description}</p> : null}
          <section className={styles.panel}>
            <h2>{c.simulator}</h2>
            <ul className={styles.list}>
              {simulate(deal.per_delivered_paisa).map((row) => (
                <li key={row.delivered}>
                  {fill(c.simulatorRow, { delivered: number(row.delivered, locale), earn: money(row.earn, locale) })}
                </li>
              ))}
            </ul>
          </section>
          <section className={styles.panel}>
            <h2>{c.terms}</h2>
            <ul className={styles.list}>
              {plainTerms(deal.commission, locale).map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          </section>
          <section className={styles.panel}>
            <p className={styles.muted} style={{ margin: 0 }}>
              🔒 {c.kitLocked}
            </p>
          </section>
          {deal.seller_slug ? (
            <p>
              <Link prefetch={false} href={localPath(`/shop/${deal.seller_slug}`, locale)}>{deal.seller_name}</Link>
            </p>
          ) : null}
        </div>
      </div>
      {deal.similar.length ? (
        <section style={{ marginTop: 32 }}>
          <h2>{c.similar}</h2>
          <Grid deals={deal.similar} locale={locale} />
        </section>
      ) : null}
    </Shell>
  );
}

// ----------------------------------------------------------- /u/[handle] ---

async function loadStorefront(handle: string) {
  return publicGet<Storefront | { redirect_to: string }>(`/creators/${encodeURIComponent(handle)}`);
}

export async function storefrontMetadata(handle: string, locale: NetLocale): Promise<Metadata> {
  const result = await loadStorefront(handle);
  if (!result.ok || 'redirect_to' in result.data) {
    return { title: copy[locale].network, robots: { index: false, follow: false } };
  }
  const store = result.data;
  return {
    title: `${store.display_name} (@${store.handle}) | ${copy[locale].network}`,
    description: ((locale === 'bn' ? store.bio_bn : store.bio_en) ?? copy[locale].dealsSub).slice(0, 160),
    alternates: alternates(`/@${store.handle}`, locale),
    robots: { index: true, follow: true },
  };
}

export async function StorefrontView({
  handle,
  locale,
  code,
  tab: rawTab,
}: {
  handle: string;
  locale: NetLocale;
  /** V6 channel profile tab (`?tab=`). */
  tab?: string;
  /** A promo code from a `/go` link that had nowhere else to send the shopper. */
  code?: string | null;
}) {
  const c = copy[locale];
  const result = await loadStorefront(handle);
  if (!result.ok) {
    notFound();
  }
  if ('redirect_to' in result.data) {
    permanentRedirect(localPath(`/@${result.data.redirect_to}`, locale));
  }
  const store = result.data;
  const bio = locale === 'bn' ? store.bio_bn ?? store.bio_en : store.bio_en ?? store.bio_bn;
  return (
    <Shell locale={locale} path={`/@${store.handle}`}>
      <section className={styles.hero} style={{ display: 'flex', gap: 16, alignItems: 'center' }}>
        {store.avatar_urls[0] ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img className={styles.avatar} src={store.avatar_urls[0]} alt="" />
        ) : (
          <div className={styles.avatar} />
        )}
        <div>
          <h1>{store.display_name}</h1>
          <p className={styles.muted}>
            @{store.handle} · <span className={styles.badge}>{fill(c.level, { level: number(store.level, locale) })}</span>
            {store.delivered_band ? <span className={styles.badge}>{store.delivered_band}</span> : null}
          </p>
        </div>
      </section>
      {bio ? <p className={styles.sub}>{bio}</p> : null}
      {code && /^[A-Z0-9]{4,12}$/.test(code) ? <p className={styles.earn}>{fill(c.useCode, { code })}</p> : null}
      {store.links.length ? (
        <p className={styles.filters}>
          {store.links.map((link) => (
            <a key={link.url} className={styles.chip} href={link.url} rel="nofollow noopener" target="_blank">
              {link.platform.replace('_', ' ').toLowerCase()}
            </a>
          ))}
        </p>
      ) : null}
      {store.channel ? (
        <ChannelTabs store={store} channel={store.channel} locale={locale} tab={channelTab(rawTab)} />
      ) : store.items.length ? (
        <Grid deals={store.items} locale={locale} />
      ) : (
        <p className={styles.muted}>{c.storefrontEmpty}</p>
      )}
    </Shell>
  );
}

/** V6 (§3.1): the storefront as a channel page. Without `channel` the V5 page is unchanged. */
async function ChannelTabs({
  store,
  channel,
  locale,
  tab,
}: {
  store: Storefront;
  channel: ChannelProfile;
  locale: NetLocale;
  tab: ReturnType<typeof channelTab>;
}) {
  const c = copy[locale];
  let videos: ChannelVideo[] = channel.videos;
  if (tab === 'videos') {
    const all = await publicGet<{ items: ChannelVideo[] }>(`/creators/${encodeURIComponent(store.handle)}/videos`);
    videos = all.ok ? all.data.items : channel.videos;
  }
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
            <p className={styles.muted}>{word('noRates', locale)}</p>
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

// ------------------------------------------------------ /@handle/media-kit ---

type MediaKit = Omit<Storefront, 'items' | 'links' | 'avatar_urls' | 'channel'> & ChannelProfile;

export async function mediaKitMetadata(handle: string, locale: NetLocale): Promise<Metadata> {
  return {
    title: `@${handle} | ${word('mediaKit', locale)} | ${copy[locale].network}`,
    alternates: alternates(`/@${handle}/media-kit`, locale),
    robots: { index: false, follow: true },
  };
}

/** The shareable media kit; "PDF" is the browser's own print-to-PDF. */
export async function MediaKitView({ handle, locale }: { handle: string; locale: NetLocale }) {
  const result = await publicGet<MediaKit>(`/creators/${encodeURIComponent(handle)}/media-kit`);
  if (!result.ok) {
    notFound();
  }
  const kit = result.data;
  const bio = locale === 'bn' ? kit.bio_bn ?? kit.bio_en : kit.bio_en ?? kit.bio_bn;
  const read = kit.stats.map((s) => s.read_at).filter((d): d is string => Boolean(d)).sort().at(-1);
  return (
    <Shell locale={locale} path={`/@${kit.handle}/media-kit`}>
      <section className={styles.hero}>
        <h1>{kit.display_name}</h1>
        <p className={styles.muted}>@{kit.handle} · {kit.niches.join(', ')}</p>
        {bio ? <p className={styles.sub}>{bio}</p> : null}
        <PrintButton label={word('print', locale)} />
      </section>
      <StatsStrip stats={kit.stats} locale={locale} />
      <AboutBlock about={kit.about} locale={locale} />
      {kit.rate_card ? <PackageList handle={kit.handle} packages={kit.rate_card.packages} locale={locale} hire={false} /> : null}
      <ul className={styles.list}>
        {kit.videos.map((v) => (
          <li key={v.url}>
            <a href={v.url} rel="nofollow noopener" target="_blank">{v.title ?? v.url}</a>
            {v.views !== null ? ` · ${number(v.views, locale)} ${word('views', locale)}` : ''}
          </li>
        ))}
      </ul>
      {read ? <p className={styles.muted}>{word('generated', locale, { date: dateLine(read, locale) })}</p> : null}
    </Shell>
  );
}

// ----------------------------------------------------------- /shop/[slug] ---

async function loadSeller(slug: string) {
  return publicGet<SellerPage>(`/sellers/${encodeURIComponent(slug)}`);
}

export async function sellerMetadata(slug: string, locale: NetLocale): Promise<Metadata> {
  const result = await loadSeller(slug);
  if (!result.ok) {
    return { title: copy[locale].network, robots: { index: false, follow: false } };
  }
  return {
    title: `${result.data.name} | ${copy[locale].network}`,
    alternates: alternates(`/shop/${result.data.slug}`, locale),
    robots: { index: true, follow: true },
  };
}

export async function SellerView({ slug, locale }: { slug: string; locale: NetLocale }) {
  const c = copy[locale];
  const result = await loadSeller(slug);
  if (!result.ok) {
    notFound();
  }
  const seller = result.data;
  return (
    <Shell locale={locale} path={`/shop/${seller.slug}`}>
      <section className={styles.hero}>
        <h1>{seller.name}</h1>
        <p>
          {seller.badges.map((badge) => (
            <span key={badge} className={styles.badge}>
              {badge}
            </span>
          ))}
        </p>
      </section>
      <h2>{c.sellerDeals}</h2>
      {seller.deals.length ? <Grid deals={seller.deals} locale={locale} /> : <p className={styles.muted}>{c.empty}</p>}
    </Shell>
  );
}

// ------------------------------------------------------------------ /earn ---

export function earnMetadata(locale: NetLocale): Metadata {
  const c = copy[locale];
  return {
    title: `${c.earnTitle} | ${c.network}`,
    description: c.earnSub,
    alternates: alternates('/earn', locale),
    robots: { index: true, follow: true },
  };
}

export function EarnView({ locale, refCode }: { locale: NetLocale; refCode?: string | null }) {
  const c = copy[locale];
  return (
    <Shell locale={locale} path="/earn">
      <section className={styles.hero}>
        <h1>{c.earnTitle}</h1>
        <p className={styles.sub}>{c.earnSub}</p>
        {/* WP-M6.3: a creator's invite link (`?ref=<handle>`) travels to the Studio. */}
        <a className={styles.button} href={studioHref(APP, refCode)}>
          {c.earnCta}
        </a>{' '}
        <Link prefetch={false} className={styles.ghost} href={localPath('/deals', locale)}>
          {c.deals}
        </Link>
      </section>
      <section className={styles.grid} style={{ marginTop: 32 }}>
        {c.earnBenefits.map((benefit) => (
          <div key={benefit.title} className={styles.panel}>
            <h2>{benefit.title}</h2>
            <p style={{ margin: 0 }}>{benefit.body}</p>
          </div>
        ))}
      </section>
      <section className={styles.panel}>
        <h2>{c.earnHowTitle}</h2>
        <ol className={styles.list}>
          {c.earnHow.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ol>
      </section>
      <section className={styles.panel}>
        <h2>{c.earnFaqTitle}</h2>
        {c.earnFaq.map((item) => (
          <details key={item.q}>
            <summary>{item.q}</summary>
            <p>{item.a}</p>
          </details>
        ))}
      </section>
    </Shell>
  );
}

// --------------------------------------------------------------- /o/[slug] ---

/** The shopper's order form for one live deal (WP-M3.1): the product, its price,
 * and the form. The link code ``r`` travels with the order. */
export async function LandingView({ slug, code, locale }: { slug: string; code: string | null; locale: NetLocale }) {
  const c = copy[locale];
  const result = await loadDeal(slug);
  if (!result.ok) {
    notFound();
  }
  const deal = result.data;
  return (
    <Shell locale={locale} path={`/o/${deal.slug}`}>
      <section className={styles.hero}>
        <h1>{title(deal, locale)}</h1>
        <p className={styles.muted}>
          {c.price}: {money(deal.display_price_paisa, locale)} · {fill(c.by, { seller: deal.seller_name })}
        </p>
        {deal.image_urls[0] ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img className={styles.thumb} src={deal.image_urls[0]} alt="" style={{ maxWidth: 320 }} />
        ) : null}
      </section>
      <h2>{c.orderTitle}</h2>
      <LandingForm slug={deal.slug} code={code} locale={locale} />
    </Shell>
  );
}
