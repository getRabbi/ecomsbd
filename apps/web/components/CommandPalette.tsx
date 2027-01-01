'use client';

import { useRouter } from 'next/navigation';
import { useId, useMemo, useState, type KeyboardEvent } from 'react';

import { toast } from '@/components/glass/toast';
import { Icon, type IconName } from '@/components/icons';
import { api, type Page } from '@/lib/api';
import type { DiscoveryPage } from '@/lib/discovery';
import { featureOpen } from '@/lib/features';
import { exploreQuery, NO_FILTERS, type ExplorePage } from '@/lib/hire-explore';
import type { ListingView } from '@/lib/market';
import { formatPaisa } from '@/lib/money';
import { allowed, visibleNav, type AppName } from '@/lib/nav';
import { SITE } from '@/lib/network';
import { matchesTerm, paletteActions, palettePages, PALETTE_SEARCH, type PaletteAction } from '@/lib/palette';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import type { OrderSummary } from '@/lib/types';
import { useApi, useDebounced } from '@/lib/useApi';
import { categoryText } from '@/lib/words';

interface CustomerHit {
  id: string;
  name: string | null;
  phone_masked: string;
  order_count: number;
}

interface ProductHit {
  id: string;
  name: string;
  sku: string | null;
  stock_on_hand: number;
}

interface BrandHit {
  id: string;
  name: string;
  category: string | null;
}

interface Entry {
  key: string;
  href: string;
  icon: IconName;
  title: string;
  sub?: string;
  run?: PaletteAction['run'];
}

interface Section {
  key: string;
  label: string;
  entries: Entry[];
  status?: string;
}

const PER_SECTION = 5;

/**
 * Search and quick actions, opened with `/` or Ctrl/⌘ K, for the app you are in
 * (R2 F3, R4): the Network searches creators, your deals and creator orders and
 * offers one "Open Workstation" line; the Studio searches deals and brands; the
 * Workstation searches orders, customers and products as before.
 *
 * Every search is one bounded list call (limit five, debounced, a superseded
 * request discarded by `useApi`). A source the member may not read, or a network
 * feature that is not open (D7), is not asked at all.
 */
export function CommandPalette({ app, onClose }: { app: AppName; onClose: () => void }) {
  const router = useRouter();
  const { t, locale } = useSession();
  const { me, permissions, can } = useShop();
  const listId = useId();

  const [query, setQuery] = useState('');
  const [active, setActive] = useState(0);
  const term = useDebounced(query.trim(), 250);
  const searching = term.length >= 2;
  const sources = new Set(PALETTE_SEARCH[app]);
  const asks = (source: (typeof PALETTE_SEARCH)[AppName][number], ok = true) => searching && sources.has(source) && ok;
  const dealsOpen = featureOpen(me, 'deals');

  const orders = useApi<Page<OrderSummary>>(asks('orders', can('order.view')) ? '/orders' : null, {
    search: term,
    limit: PER_SECTION,
  });
  const customers = useApi<Page<CustomerHit>>(asks('customers', can('customer.view')) ? '/customers' : null, {
    search: term,
    limit: PER_SECTION,
  });
  const products = useApi<Page<ProductHit>>(asks('products', can('product.view')) ? '/products' : null, {
    search: term,
    limit: PER_SECTION,
  });
  const creators = useApi<ExplorePage>(
    asks('creators', featureOpen(me, 'explore')) ? `/creators/explore?${exploreQuery({ ...NO_FILTERS, q: term })}` : null,
  );
  const deals = useApi<{ items: ListingView[] }>(asks('deals', dealsOpen) ? '/market/listings' : null);
  const creatorOrders = useApi<Page<OrderSummary>>(asks('creatorOrders', can('order.view')) ? '/orders' : null, {
    search: term,
    via_creator: true,
    limit: PER_SECTION,
  });
  const studioDeals = useApi<DiscoveryPage>(asks('studioDeals', dealsOpen) ? '/discovery/search' : null, { q: term });
  const brands = useApi<{ items: BrandHit[] }>(asks('brands') ? '/network/brands' : null);

  const sections = useMemo<Section[]>(() => {
    const needle = query.trim().toLowerCase();
    const matches = (label: string) => !needle || label.toLowerCase().includes(needle);
    const out: Section[] = [];
    const status = (state: { loading: boolean; error: unknown }, empty: boolean) =>
      state.loading ? t('pal.searching') : state.error ? t('pal.sectionFailed') : empty ? t('pal.noResults') : undefined;
    const section = (
      key: string,
      label: string,
      state: { loading: boolean; error: unknown },
      entries: Entry[],
    ) => {
      out.push({ key, label, status: status(state, entries.length === 0), entries: entries.slice(0, PER_SECTION) });
    };
    const orderEntry = (order: OrderSummary, href: string): Entry => ({
      key: `order-${order.id}`,
      href,
      icon: 'orders',
      title: order.order_number,
      sub: [order.customer_name, order.customer_phone_masked, formatPaisa(order.cod_amount_paisa, { locale })]
        .filter(Boolean)
        .join(' · '),
    });

    if (searching) {
      if (sources.has('creators') && featureOpen(me, 'explore')) {
        section('creators', t('pal.creators'), creators, (creators.data?.items ?? []).map((card) => ({
          key: `creator-${card.handle}`,
          href: `/creators/profile?handle=${encodeURIComponent(card.handle)}`,
          icon: 'user',
          title: card.display_name,
          sub: [`@${card.handle}`, ...card.niches.slice(0, 2).map((niche) => categoryText(niche, locale))].join(' · '),
        })));
      }
      if (sources.has('deals') && dealsOpen) {
        const mine = (deals.data?.items ?? []).filter((item) => matchesTerm(term, item.title_en, item.title_bn));
        section('deals', t('pal.deals'), deals, mine.map((item) => ({
          key: `deal-${item.id}`,
          href: item.status === 'DRAFT' || item.status === 'REJECTED' ? `/creators/deals/new?id=${item.id}` : `/creators/deals/${item.id}`,
          icon: 'document',
          title: (locale === 'bn' && item.title_bn) || item.title_en,
          sub: t(`mkt.status.${item.status}` as never),
        })));
      }
      if (sources.has('creatorOrders') && can('order.view')) {
        section('creatorOrders', t('pal.creatorOrders'), creatorOrders, (creatorOrders.data?.items ?? []).map((order) =>
          orderEntry(order, `/creators/orders?order=${order.id}`),
        ));
      }
      if (sources.has('studioDeals') && dealsOpen) {
        section('studioDeals', t('pal.studioDeals'), studioDeals, (studioDeals.data?.items ?? []).map((item) => ({
          key: `sdeal-${item.id}`,
          href: `/studio/deals/${encodeURIComponent(item.slug)}`,
          icon: 'campaigns',
          title: (locale === 'bn' && item.title_bn) || item.title_en,
          sub: item.seller_name,
        })));
      }
      if (sources.has('brands')) {
        const found = (brands.data?.items ?? []).filter((brand) => matchesTerm(term, brand.name, brand.category));
        section('brands', t('pal.brands'), brands, found.map((brand) => ({
          key: `brand-${brand.id}`,
          href: `/studio/brands?shop=${encodeURIComponent(brand.id)}`,
          icon: 'store',
          title: brand.name,
          sub: brand.category ?? undefined,
        })));
      }
      if (sources.has('orders') && can('order.view')) {
        section('orders', t('nav.orders'), orders, (orders.data?.items ?? []).map((order) =>
          orderEntry(order, `/orders?order=${encodeURIComponent(order.id)}`),
        ));
      }
      if (sources.has('customers') && can('customer.view')) {
        section('customers', t('nav.customers'), customers, (customers.data?.items ?? []).map((customer) => ({
          key: `customer-${customer.id}`,
          href: `/customers/${encodeURIComponent(customer.id)}`,
          icon: 'customers',
          title: customer.name || customer.phone_masked,
          sub: `${customer.phone_masked} · ${customer.order_count} ${t('nav.orders').toLowerCase()}`,
        })));
      }
      if (sources.has('products') && can('product.view')) {
        section('products', t('nav.products'), products, (products.data?.items ?? []).map((product) => ({
          key: `product-${product.id}`,
          href: `/products?product=${encodeURIComponent(product.id)}`,
          icon: 'products',
          title: product.name,
          sub: [product.sku, `${t('prod.stock')}: ${product.stock_on_hand}`].filter(Boolean).join(' · '),
        })));
      }
    }

    const actions = allowed(paletteActions(app), permissions)
      .map((action): Entry => ({
        key: `action-${action.id}`,
        href: action.href,
        icon: action.icon,
        title: t(action.labelKey),
        run: 'run' in action ? action.run : undefined,
      }))
      .filter((entry) => matches(entry.title));
    if (actions.length > 0) {
      out.push({ key: 'actions', label: t('pal.actions'), entries: actions });
    }

    const pages = visibleNav(palettePages(app), permissions)
      .flatMap((group) => group.items)
      .filter((item, index, all) => all.findIndex((other) => other.href === item.href) === index)
      .map((item) => ({ key: `page-${item.href}`, href: item.href, icon: item.icon, title: t(item.labelKey) }))
      .filter((entry) => matches(entry.title));
    if (pages.length > 0) {
      out.push({ key: 'pages', label: t('pal.pages'), entries: pages });
    }
    return out;
    // `sources` is derived from `app`.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query, term, searching, app, me, dealsOpen, permissions, can, orders, customers, products, creators, deals, creatorOrders, studioDeals, brands, t, locale]);

  const flat: Entry[] = [];
  const positions = new Map<string, number>();
  for (const section of sections) {
    for (const entry of section.entries) {
      positions.set(entry.key, flat.length);
      flat.push(entry);
    }
  }
  const current = flat.length === 0 ? -1 : Math.min(active, flat.length - 1);

  async function copyMyLink(fallback: string) {
    try {
      const profile = await api.get<{ handle: string | null; public_page?: boolean }>('/market/creator/profile');
      if (!profile.handle) throw new Error('no handle');
      if (profile.public_page === false) {
        toast(t('pal.st.private'));
        return;
      }
      await navigator.clipboard.writeText(`${SITE}/@${profile.handle}`);
      toast(t('pal.st.copied'));
    } catch {
      toast(t('pal.st.copyFailed'));
      router.push(fallback);
    }
  }

  function open(entry: Entry | undefined) {
    if (!entry) {
      return;
    }
    onClose();
    if (entry.run === 'copy-link') {
      void copyMyLink(entry.href);
      return;
    }
    router.push(entry.href);
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      setActive(flat.length === 0 ? 0 : (current + 1) % flat.length);
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      setActive(flat.length === 0 ? 0 : (current - 1 + flat.length) % flat.length);
    } else if (event.key === 'Enter') {
      event.preventDefault();
      open(flat[current]);
    } else if (event.key === 'Escape') {
      event.preventDefault();
      onClose();
    }
  }

  const optionId = (position: number) => `${listId}-option-${position}`;

  return (
    <div
      className="palette__scrim"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <div className="palette" role="dialog" aria-modal="true" aria-label={t('pal.label')}>
        <div className="palette__inputrow">
          <Icon name="search" />
          <input
            className="palette__input"
            autoFocus
            value={query}
            placeholder={t(app === 'network' ? 'pal.placeholder.network' : app === 'studio' ? 'pal.placeholder.studio' : 'pal.placeholder')}
            role="combobox"
            aria-expanded="true"
            aria-controls={listId}
            aria-autocomplete="list"
            aria-activedescendant={current >= 0 ? optionId(current) : undefined}
            onChange={(event) => {
              setQuery(event.target.value);
              setActive(0);
            }}
            onKeyDown={onKeyDown}
          />
          <kbd>Esc</kbd>
        </div>

        <div className="palette__list" id={listId} role="listbox" aria-label={t('pal.label')}>
          {query.trim().length > 0 && query.trim().length < 2 ? (
            <p className="palette__note">{t('pal.minChars')}</p>
          ) : null}
          {sections.map((section) => (
            <div key={section.key} role="group" aria-label={section.label}>
              <div className="palette__section">{section.label}</div>
              {section.status ? <p className="palette__note">{section.status}</p> : null}
              {section.entries.map((entry) => {
                const position = positions.get(entry.key) ?? -1;
                return (
                  <div
                    key={entry.key}
                    id={optionId(position)}
                    role="option"
                    aria-selected={position === current}
                    className="palette__option"
                    onMouseMove={() => {
                      if (position !== current) {
                        setActive(position);
                      }
                    }}
                    onClick={() => open(entry)}
                  >
                    <span className="palette__icon">
                      <Icon name={entry.icon} size={16} />
                    </span>
                    <span className="palette__main">
                      <span className="palette__title">{entry.title}</span>
                      {entry.sub ? <span className="palette__sub">{entry.sub}</span> : null}
                    </span>
                    <Icon name="arrowRight" size={14} />
                  </div>
                );
              })}
            </div>
          ))}
          {searching && can('customer.view') ? (
            <p className="palette__note palette__note--quiet">{t('pal.customerHint')}</p>
          ) : null}
        </div>

        <div className="palette__footer">{t('pal.hint')}</div>
      </div>
    </div>
  );
}
