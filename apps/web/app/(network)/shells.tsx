'use client';

import Link from 'next/link';
import { useEffect, useState, type ReactNode } from 'react';

import { LogoLoader } from '@/components/Loader';
import { DealVideo } from '@/components/market/DealVideo';
import { channelTab, type ChannelVideo } from '@/lib/channel';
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
  simulate,
  takeHref,
  title,
  type Category,
  type DealDetail,
  type DealPage,
  type NetLocale,
  type SellerPage,
  type Storefront,
} from '@/lib/network';
import { isBuyerPreview } from '@/lib/order-form';

import { ChannelBody } from './channel-views';
import { Grid } from './deal-cards';
import { LandingForm } from './landing-form';
import { Meet } from './meet';
import styles from './network.module.css';

/**
 * WP "Static public site": the public market's pages on the static site. The
 * public market is off, so these are shells (noindex) that read the public API
 * in the browser; server-rendered, indexable versions come back with the
 * market's launch (a paid-plan trigger, `docs/build/PROGRESS_SITE.md`).
 * `/deals/{slug}`, `/@{handle}`, `/shop/{slug}` and `/o/{slug}` are one shell
 * each, which the site's `_redirects` serves for every slug or handle.
 */

const API = `${process.env.NEXT_PUBLIC_API_BASE_URL ?? ''}/public/market`;

type Load<T> = { state: 'loading' } | { state: 'ok'; data: T } | { state: 'failed'; status: number };

function useMarket<T>(path: string | null): Load<T> {
  const [result, setResult] = useState<Load<T>>({ state: 'loading' });
  useEffect(() => {
    if (path === null) return;
    let cancelled = false;
    fetch(`${API}${path}`, { credentials: 'omit', headers: { accept: 'application/json' } })
      .then(async (response) => {
        const next: Load<T> = response.ok
          ? { state: 'ok', data: (await response.json()) as T }
          : { state: 'failed', status: response.status };
        if (!cancelled) setResult(next);
      })
      .catch(() => {
        if (!cancelled) setResult({ state: 'failed', status: 503 });
      });
    return () => {
      cancelled = true;
    };
  }, [path]);
  return result;
}

/** The page's path in the address bar, read once it is in the browser. */
function usePath(): { segments: string[]; search: URLSearchParams } | null {
  const [path, setPath] = useState<{ segments: string[]; search: URLSearchParams } | null>(null);
  useEffect(() => {
    const segments = window.location.pathname.split('/').filter(Boolean);
    const english = segments[0] === 'bn' ? segments.slice(1) : segments;
    // The header's language switch points at this page in the other language.
    const tail = `/${english.join('/')}${window.location.search}`;
    for (const link of document.querySelectorAll<HTMLAnchorElement>('a[hreflang="bn"], a[hreflang="en"]')) {
      link.setAttribute('href', link.hreflang === 'bn' ? `/bn${tail}` : tail);
    }
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the address bar exists only in the browser
    setPath({ segments: english, search: new URLSearchParams(window.location.search) });
  }, []);
  return path;
}

/**
 * A shell's content arrives after load: it gets a full screen of room up front,
 * so the footer starts below the fold and nothing on screen moves (CLS 0).
 */
function Room({ children }: { children: ReactNode }) {
  return <div style={{ minHeight: '100vh' }}>{children}</div>;
}

/** `gone`: what a missing page says (a deal that is not live, not an empty list). */
function Status({ load, locale, gone }: { load: Load<unknown>; locale: NetLocale; gone?: string }) {
  const c = copy[locale];
  if (load.state === 'loading') return <LogoLoader label={locale === 'bn' ? 'লোড হচ্ছে…' : 'Loading…'} screen />;
  return <p className={styles.muted}>{load.state === 'failed' && load.status === 404 ? (gone ?? c.empty) : c.unavailable}</p>;
}

// ------------------------------------------------------------------ /deals ---

export function DealsShell({ locale }: { locale: NetLocale }) {
  const c = copy[locale];
  const where = usePath();
  const one = (key: string) => where?.search.get(key) ?? undefined;
  const category = one('category');
  const q = one('q');
  const sort = one('sort');
  const cursor = one('cursor');
  const page = useMarket<DealPage>(where ? `/deals${dealsQuery({ category, q, sort, cursor })}` : null);
  const categories = useMarket<{ items: Category[] }>(where ? '/categories' : null);
  const base = localPath('/deals', locale);
  return (
    <Room>
      <section className={styles.hero}>
        <h1>{c.dealsTitle}</h1>
        <p className={styles.sub}>{c.dealsSub}</p>
      </section>
      <form className={styles.search} action={base} method="get" role="search">
        <input type="search" name="q" defaultValue={q ?? ''} key={q ?? ''} placeholder={c.searchPlaceholder} aria-label={c.search} />
        {category ? <input type="hidden" name="category" value={category} /> : null}
        <select name="sort" defaultValue={sort ?? 'recommended'} key={sort ?? ''} aria-label={c.sortRecommended}>
          <option value="recommended">{c.sortRecommended}</option>
          <option value="new">{c.sortNew}</option>
          <option value="commission">{c.sortCommission}</option>
        </select>
        <button className={styles.button} type="submit">
          {c.search}
        </button>
      </form>
      {categories.state === 'ok' ? (
        <nav className={styles.filters} aria-label={c.deals}>
          <Link prefetch={false} className={category ? styles.chip : styles.chipActive} href={`${base}${dealsQuery({ q, sort })}`}>
            {c.all}
          </Link>
          {categories.data.items.map((item) => (
            <Link
              prefetch={false}
              key={item.slug}
              className={category === item.slug ? styles.chipActive : styles.chip}
              href={`${base}${dealsQuery({ category: item.slug, q, sort })}`}
            >
              {locale === 'bn' ? item.name_bn : item.name_en}
            </Link>
          ))}
        </nav>
      ) : null}
      {page.state !== 'ok' ? (
        <Status load={page} locale={locale} />
      ) : page.data.items.length === 0 ? (
        <p className={styles.muted}>{c.empty}</p>
      ) : (
        <>
          <Grid deals={page.data.items} locale={locale} />
          {page.data.next_cursor ? (
            <p style={{ textAlign: 'center', marginTop: 24 }}>
              <Link
                prefetch={false}
                className={styles.ghost}
                href={`${base}${dealsQuery({ category, q, sort, cursor: page.data.next_cursor })}`}
              >
                {c.loadMore}
              </Link>
            </p>
          ) : null}
        </>
      )}
    </Room>
  );
}

// ----------------------------------------------------------- /deals/[slug] ---

/** The API path of the deal in the address bar; a test shop's link brings `preview` along. */
function dealPath(where: ReturnType<typeof usePath>): string | null {
  const slug = where?.segments[1];
  if (!slug) return null;
  const preview = where.search.get('preview');
  return `/deals/${encodeURIComponent(slug)}${preview ? `?preview=${encodeURIComponent(preview)}` : ''}`;
}

function TestShopBar({ deal, locale }: { deal: DealDetail; locale: NetLocale }) {
  if (!deal.test_shop) return null;
  return (
    <p className={styles.testBar} role="note" data-testid="test-shop">
      {copy[locale].testShop}
    </p>
  );
}

export function DealShell({ locale }: { locale: NetLocale }) {
  const c = copy[locale];
  const where = usePath();
  const load = useMarket<DealDetail>(dealPath(where));
  if (load.state !== 'ok') return <Room><Status load={load} locale={locale} gone={c.gone} /></Room>;
  const deal = load.data;
  const description = locale === 'bn' ? deal.description_bn ?? deal.description_en : deal.description_en;
  return (
    <Room>
      <TestShopBar deal={deal} locale={locale} />
      <div className={styles.detail}>
        <div className={styles.gallery}>
          {deal.video_url ? (
            <DealVideo src={deal.video_url} poster={deal.image_urls[0]} className={styles.video} label={title(deal, locale)} />
          ) : null}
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
          <a className={styles.button} href={takeHref(deal.slug, locale)}>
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
              <a href={localPath(`/shop/${deal.seller_slug}`, locale)}>{deal.seller_name}</a>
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
    </Room>
  );
}

// -------------------------------------------------------------- /@[handle] ---

export function StorefrontShell({ locale }: { locale: NetLocale }) {
  const c = copy[locale];
  const where = usePath();
  // `/@handle` or `/u/handle`; anything after the handle is not a storefront.
  const first = where?.segments[0] ?? '';
  const handle = first.startsWith('@') ? first.slice(1) : first === 'u' ? (where?.segments[1] ?? '') : '';
  const rest = where?.segments.slice(first === 'u' ? 2 : 1).join('/') ?? '';
  // The media kit stays server-rendered on the app (Cloudflare's `_redirects` cannot
  // match `/@{handle}/media-kit`: a placeholder must start a path segment).
  const mediaKit = Boolean(handle) && rest === 'media-kit';
  const load = useMarket<Storefront | { redirect_to: string }>(
    where && handle && !rest ? `/creators/${encodeURIComponent(decodeURIComponent(handle))}` : null,
  );
  const moved = load.state === 'ok' && 'redirect_to' in load.data ? load.data.redirect_to : null;
  // V6 channel page: the same tabs as the app's server render (`ChannelBody`).
  const tab = channelTab(where?.search.get('tab') ?? undefined);
  const found = load.state === 'ok' && !('redirect_to' in load.data) ? load.data : null;
  const allVideos = useMarket<{ items: ChannelVideo[] }>(
    found?.channel && tab === 'videos' ? `/creators/${encodeURIComponent(found.handle)}/videos` : null,
  );
  useEffect(() => {
    if (mediaKit) window.location.replace(`${APP}${localPath(`/u/${handle}/media-kit`, locale)}${window.location.search}`);
    else if (moved) window.location.replace(localPath(`/@${moved}`, locale));
  }, [mediaKit, handle, moved, locale]);
  if (mediaKit) return <Room><Status load={{ state: 'loading' }} locale={locale} /></Room>;
  if (where && (!handle || rest)) return <Room><Status load={{ state: 'failed', status: 404 }} locale={locale} gone={c.creatorGone} /></Room>;
  if (load.state !== 'ok' || 'redirect_to' in load.data) return <Room><Status load={load.state === 'ok' ? { state: 'loading' } : load} locale={locale} gone={c.creatorGone} /></Room>;
  const store = load.data;
  const code = where?.search.get('code') ?? null;
  const bio = locale === 'bn' ? store.bio_bn ?? store.bio_en : store.bio_en ?? store.bio_bn;
  return (
    <Room>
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
      <Meet store={store} locale={locale} />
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
        <ChannelBody
          store={store}
          channel={store.channel}
          locale={locale}
          tab={tab}
          videos={allVideos.state === 'ok' ? allVideos.data.items : store.channel.videos}
        />
      ) : store.items.length ? (
        <Grid deals={store.items} locale={locale} />
      ) : (
        <p className={styles.muted}>{c.storefrontEmpty}</p>
      )}
    </Room>
  );
}

// ------------------------------------------------------------ /shop/[slug] ---

/** A shop's public page (opt-in): its name, badges and live deals. */
export function ShopShell({ locale }: { locale: NetLocale }) {
  const c = copy[locale];
  const where = usePath();
  const slug = where?.segments[1] ?? null;
  const load = useMarket<SellerPage>(slug ? `/sellers/${encodeURIComponent(decodeURIComponent(slug))}` : null);
  if (where && !slug) return <Room><Status load={{ state: 'failed', status: 404 }} locale={locale} gone={c.shopGone} /></Room>;
  if (load.state !== 'ok') return <Room><Status load={load} locale={locale} gone={c.shopGone} /></Room>;
  const seller = load.data;
  return (
    <Room>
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
    </Room>
  );
}

// --------------------------------------------------------------- /o/[slug] ---

/** The shopper's order form for one live deal (WP-M3.1); the link code `r` travels with the order. */
export function OrderShell({ locale }: { locale: NetLocale }) {
  const c = copy[locale];
  const where = usePath();
  const load = useMarket<DealDetail>(dealPath(where));
  if (load.state !== 'ok') return <Room><Status load={load} locale={locale} gone={c.gone} /></Room>;
  const deal = load.data;
  const preview = isBuyerPreview(where?.search);
  return (
    <Room>
      <TestShopBar deal={deal} locale={locale} />
      {preview ? (
        <p className={styles.testBar} role="note" data-testid="buyer-preview">
          {c.orderPreview}
        </p>
      ) : null}
      <section className={styles.hero}>
        <h1>{title(deal, locale)}</h1>
        <p className={styles.muted}>
          {c.price}: {money(deal.display_price_paisa, locale)} · {fill(c.by, { seller: deal.seller_name })}
        </p>
        {deal.video_url ? (
          <DealVideo src={deal.video_url} poster={deal.image_urls[0]} className={styles.orderVideo} label={title(deal, locale)} />
        ) : deal.image_urls[0] ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img className={styles.thumb} src={deal.image_urls[0]} alt="" style={{ maxWidth: 320 }} />
        ) : null}
      </section>
      <h2>{c.orderTitle}</h2>
      <LandingForm slug={deal.slug} code={where?.search.get('r') ?? null} locale={locale} pricePaisa={deal.display_price_paisa} preview={preview} />
    </Room>
  );
}
