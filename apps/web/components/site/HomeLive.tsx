'use client';

import { useEffect, useState, useSyncExternalStore, type ReactNode } from 'react';

import { sitePath } from '@/lib/site-copy';
import { calcMonth } from '@/lib/site-home';

import { useLiveConfig } from './live';
import s from './site.module.css';

/**
 * Site polish S4: the homepage's live parts. The prerendered HTML carries the
 * seller view and the founding cards; these follow the visitor's role and the
 * live config. Every variant has its place laid out, so an update moves
 * nothing. Kept free of the app's copy tables (small bundle).
 */

export type HomeRole = 'seller' | 'creator';
export const ROLE_KEY = 'ecomsbd.siteRole';

/** Runs before first paint: `?role=` wins, then the remembered choice; seller by default. */
export const ROLE_BOOT = `try{var e=document.currentScript.parentElement,r=new URLSearchParams(location.search).get('role')||localStorage.getItem('${ROLE_KEY}');if(r==='creator'||r==='seller')e.setAttribute('data-site-role',r)}catch(_){}`;

function rootOf(): HTMLElement | null {
  return typeof document === 'undefined' ? null : document.querySelector<HTMLElement>('[data-site-role]');
}

function subscribeRole(listener: () => void) {
  const root = rootOf();
  if (!root) return () => undefined;
  const observer = new MutationObserver(listener);
  observer.observe(root, { attributes: true, attributeFilter: ['data-site-role'] });
  return () => observer.disconnect();
}

function readRole(): HomeRole {
  return rootOf()?.getAttribute('data-site-role') === 'creator' ? 'creator' : 'seller';
}

export function useHomeRole(): HomeRole {
  return useSyncExternalStore(subscribeRole, readRole, () => 'seller');
}

export function pickRole(role: HomeRole) {
  rootOf()?.setAttribute('data-site-role', role);
  try {
    localStorage.setItem(ROLE_KEY, role);
  } catch {
    /* private mode: the choice lasts for this page */
  }
  const url = new URL(window.location.href);
  url.searchParams.set('role', role);
  window.history.replaceState(window.history.state, '', url);
}

export function RoleSwitch({ label, seller, creator }: { label: string; seller: string; creator: string }) {
  const role = useHomeRole();
  return (
    <div className={s.roleSwitch} role="group" aria-label={label} data-testid="role-switch">
      {(
        [
          ['seller', seller],
          ['creator', creator],
        ] as const
      ).map(([value, text]) => (
        <button key={value} type="button" aria-pressed={role === value} onClick={() => pickRole(value)} data-role={value}>
          {text}
        </button>
      ))}
    </div>
  );
}

// ------------------------------------------------------------- numbers ---

function digits(value: number, locale: 'en' | 'bn'): string {
  return new Intl.NumberFormat(locale === 'bn' ? 'bn-BD' : 'en-IN', { maximumFractionDigits: 0 }).format(Math.round(value));
}

export function taka(value: number, locale: 'en' | 'bn'): string {
  return `৳${digits(value, locale)}`;
}

function fill(template: string, n: string): string {
  return template.replace('{n}', n);
}

/** "Live now · 128 deals open · 420 verified creators · Couriers: …". Null counts stay hidden. */
export function LiveStrip({
  locale,
  label,
  deals,
  creators,
  couriersLabel,
  couriers,
}: {
  locale: 'en' | 'bn';
  label: string;
  deals: string;
  creators: string;
  couriersLabel: string;
  couriers: string;
}) {
  const counts = useLiveConfig()?.counts;
  const items = [
    counts?.live_deals != null ? fill(deals, digits(counts.live_deals, locale)) : null,
    counts?.creators != null ? fill(creators, digits(counts.creators, locale)) : null,
  ];
  return (
    <div className={s.liveStrip} data-testid="live-strip">
      <div className={s.wrap}>
        <p className={s.liveStripRow}>
          <span className={s.liveDot} hidden={!items.some(Boolean)}>
            {label}
          </span>
          {items.map((text, i) => (
            <strong key={i} hidden={!text} data-count={i === 0 ? 'deals' : 'creators'}>
              {text}
            </strong>
          ))}
          <span className={s.liveCouriers}>
            {couriersLabel} {couriers}
          </span>
        </p>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- rail ---

type RailDeal = { slug: string; title_en: string; title_bn: string | null; per_delivered_paisa: number; image_urls: string[]; seller_name: string };
type RailCreator = { handle: string; display_name: string; avatar_urls: string[]; level: number };

const API = process.env.NEXT_PUBLIC_API_BASE_URL ?? '';

function getItems<T>(path: string): Promise<T[]> {
  return fetch(`${API}${path}`, { credentials: 'omit', headers: { accept: 'application/json' } })
    .then((response) => (response.ok ? response.json() : null))
    .then((body: { items?: T[] } | null) => (body?.items ?? []).slice(0, 4))
    .catch(() => []);
}

/** Real deals (creator view) or creators (seller view), once the public network is on and has 4. */
export function HomeRail({
  locale,
  sellerHead,
  creatorHead,
  sellerFounding,
  creatorFounding,
  perDelivered,
  level,
  dealsHref,
  creatorsHref,
}: {
  locale: 'en' | 'bn';
  sellerHead: ReactNode;
  creatorHead: ReactNode;
  sellerFounding: ReactNode;
  creatorFounding: ReactNode;
  perDelivered: string;
  level: string;
  dealsHref: string;
  creatorsHref: string;
}) {
  const open = useLiveConfig()?.market.public === true;
  const [deals, setDeals] = useState<RailDeal[]>([]);
  const [creators, setCreators] = useState<RailCreator[]>([]);
  useEffect(() => {
    if (!open) return;
    void getItems<RailDeal>('/public/market/deals?sort=commission&limit=4').then(setDeals);
    void getItems<RailCreator>('/public/market/creators?sort=rising&limit=4').then(setCreators);
  }, [open]);
  return (
    <>
      <div className={s.forSeller}>
        {sellerHead}
        {creators.length >= 4 ? (
          <div className={s.railGrid} data-testid="rail-creators">
            {creators.map((creator) => (
              <a key={creator.handle} className={s.railCard} href={`/@${encodeURIComponent(creator.handle)}`}>
                {creator.avatar_urls[0] ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img className={s.railAvatar} src={creator.avatar_urls[0]} alt="" loading="lazy" width={56} height={56} />
                ) : (
                  <span className={s.railAvatar} aria-hidden="true">
                    {creator.display_name.slice(0, 1).toUpperCase()}
                  </span>
                )}
                <strong>{creator.display_name}</strong>
                <span className={s.miniMuted}>
                  @{creator.handle} · {fill(level, digits(creator.level, locale))}
                </span>
              </a>
            ))}
            <a className={s.railAll} href={creatorsHref}>
              →
            </a>
          </div>
        ) : (
          sellerFounding
        )}
      </div>
      <div className={s.forCreator}>
        {creatorHead}
        {deals.length >= 4 ? (
          <div className={s.railGrid} data-testid="rail-deals">
            {deals.map((deal) => (
              <a key={deal.slug} className={s.railCard} href={sitePath(`/deals/${encodeURIComponent(deal.slug)}`, locale)}>
                {deal.image_urls[0] ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img className={s.railImage} src={deal.image_urls[0]} alt="" loading="lazy" width={320} height={240} />
                ) : (
                  <span className={s.railImage} aria-hidden="true" />
                )}
                <strong>{locale === 'bn' && deal.title_bn ? deal.title_bn : deal.title_en}</strong>
                <span className={s.miniMuted}>{deal.seller_name}</span>
                <span className={s.dealEarn}>
                  {taka(deal.per_delivered_paisa / 100, locale)} {perDelivered}
                </span>
              </a>
            ))}
            <a className={s.railAll} href={dealsHref}>
              →
            </a>
          </div>
        ) : (
          creatorFounding
        )}
      </div>
    </>
  );
}

// ---------------------------------------------------------- calculator ---

type CalcCopy = {
  price: string;
  rate: string;
  perWeek: string;
  less: string;
  more: string;
  sellerResult: string;
  sellerNote: string;
  creatorResult: string;
  creatorNote: string;
  discount: string;
};


function Stepper({ label, value, less, more, onLess, onMore }: { label: string; value: string; less: string; more: string; onLess: () => void; onMore: () => void }) {
  return (
    <div className={s.calcRow}>
      <span>{label}</span>
      <span className={s.calcStep}>
        <button type="button" onClick={onLess} aria-label={`${less}: ${label}`}>
          −
        </button>
        <output className={s.num}>{value}</output>
        <button type="button" onClick={onMore} aria-label={`${more}: ${label}`}>
          +
        </button>
      </span>
    </div>
  );
}

export function TakaCalc({ locale, t }: { locale: 'en' | 'bn'; t: CalcCopy }) {
  const [price, setPrice] = useState(1850);
  const [rate, setRate] = useState(10);
  const [perWeek, setPerWeek] = useState(8);
  const month = calcMonth(price, rate, perWeek);
  const clamp = (n: number, min: number, max: number) => Math.min(max, Math.max(min, n));
  return (
    <div className={s.calc} data-testid="taka-calc">
      <div className={s.calcInputs}>
        <Stepper label={t.price} value={taka(price, locale)} less={t.less} more={t.more} onLess={() => setPrice((v) => clamp(v - 50, 300, 20000))} onMore={() => setPrice((v) => clamp(v + 50, 300, 20000))} />
        <Stepper label={t.rate} value={`${digits(rate, locale)}%`} less={t.less} more={t.more} onLess={() => setRate((v) => clamp(v - 1, 1, 30))} onMore={() => setRate((v) => clamp(v + 1, 1, 30))} />
        <Stepper label={t.perWeek} value={digits(perWeek, locale)} less={t.less} more={t.more} onLess={() => setPerWeek((v) => clamp(v - 1, 1, 100))} onMore={() => setPerWeek((v) => clamp(v + 1, 1, 100))} />
        <p className={s.miniMuted}>{t.discount}</p>
      </div>
      <div className={s.calcResult} aria-live="polite">
        <div className={s.forSeller}>
          <span>{t.sellerResult}</span>
          <strong className={s.num} data-testid="calc-sales">
            {taka(month.sales, locale)}
          </strong>
          <p>{t.sellerNote.replace('{amount}', taka(month.commission, locale))}</p>
        </div>
        <div className={s.forCreator}>
          <span>{t.creatorResult}</span>
          <strong className={s.num} data-testid="calc-earn">
            {taka(month.commission, locale)}
          </strong>
          <p>{t.creatorNote}</p>
        </div>
      </div>
    </div>
  );
}
