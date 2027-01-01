'use client';

import '@/lib/market-v2-register';
import '@/lib/seller-register';
import '@/components/market-v2/market-v2.css';
import '@/components/studio/studio.css';
import '../seller.css';
import Link from 'next/link';
import { useEffect, useState } from 'react';

import { toast } from '@/components/glass/toast';
import { ShopProfile } from '@/components/market-v2/ShopProfile';
import { useTick } from '@/components/seller/useTick';
import { PageHeader } from '@/components/shell';
import { Done, Holding, useAddress, useSums } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import { WhenNear } from '@/components/WhenNear';
import { featureOpen } from '@/lib/features';
import type { MarketSettings } from '@/lib/market';
import type { ShopPage as PublicShop } from '@/lib/market-v2';
import { PLANS_HREF } from '@/lib/plans';
import { SHOP_PAGE, shopRows, type ShopPart, type ShopRow, type ShopSetup } from '@/lib/shop-setup';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';
import { categoryText } from '@/lib/words';

import { EditPart } from './EditPart';
import { Reviews } from './Reviews';

const PARTS = new Set<string>(['cover', 'about', 'who', 'phone', 'page', 'city']);

/**
 * The shop page (seller final, S3): what is left to do beside the real public card, then the
 * reviews. `?edit=<part>` opens one line, `?show=reviews` scrolls to them.
 */
export function ShopPage() {
  const { t } = useSums();
  const { params, open, close } = useAddress();
  const { me, can } = useShop();
  const settings = useApi<MarketSettings>('/market/settings');
  const shop = useApi<PublicShop>('/network/my-shop');
  // The answer of the last save is shown as it is; the pictures' links come only with a read.
  const [latest, setLatest] = useState<MarketSettings | null>(null);
  const shown = latest ?? settings.data;
  const setup = shown?.setup;
  const tick = useTick(settings.reload);
  const edit = params.get('edit');
  const toReviews = params.get('show') === 'reviews' && Boolean(shown);
  useEffect(() => {
    if (toReviews) document.getElementById('reviews')?.scrollIntoView();
  }, [toReviews]);

  function saved(next: MarketSettings) {
    setLatest({ ...next, logo_url: next.logo_url ?? shown?.logo_url ?? null, cover_url: next.cover_url ?? shown?.cover_url ?? null });
    shop.reload();
  }
  const verified = setup?.status === 'APPROVED';
  const id = shop.data?.id;

  return (
    <>
      <PageHeader
        title={t('s.shop.title')}
        subtitle={t('s.shop.sub')}
        actions={
          <>
            {/* Creators only ever see verified shops, so before that a link would show them nothing. */}
            {verified && id ? (
              <button
                type="button"
                className="btn"
                onClick={() => void navigator.clipboard.writeText(`${window.location.origin}/studio/brands?shop=${id}`).then(() => toast(t('s.shop.copied')))}
                data-testid="shop-copy"
              >
                {t('s.shop.copy')}
              </button>
            ) : null}
            <Link className="btn" href={`${SHOP_PAGE}?preview=1`} data-testid="shop-profile-preview">
              {t('s.shop.open')}
            </Link>
          </>
        }
      />
      <div className="content sf-page sl-shop">
        {settings.error && !shown ? <ErrorState error={settings.error} onRetry={settings.reload} /> : null}
        <div className="sl-shop__two">
          <section className="sf-card sl-parts" data-testid="shop-parts">
            {setup && shown ? (
              <Parts
                setup={setup}
                shown={shown}
                may={tick.may}
                onEdit={(part) => open('edit', part)}
                asking={tick.busy}
                onAsk={() => void tick.ask()}
              />
            ) : settings.error ? null : (
              <Holding height={420} />
            )}
            {tick.error ? <ErrorState error={tick.error} /> : null}
          </section>
          <div className="sl-shop__card">
            {shop.data ? <ShopProfile shop={shop.data} preview card /> : shop.error ? <ErrorState error={shop.error} onRetry={shop.reload} /> : <Holding height={420} />}
            {shop.data && !shop.data.cover_url && tick.may ? (
              <button type="button" className="sf-btn sl-shop__cover" onClick={() => open('edit', 'cover')}>
                {t('s.shop.coverAdd')}
              </button>
            ) : null}
          </div>
        </div>
        <Doors />
        {/* Nobody can review a shop before it works with creators. */}
        {can('market.view') && featureOpen(me, 'deals') ? (
          <WhenNear fallback={<div id="reviews" style={{ minHeight: 160 }} />}>
            <Reviews />
          </WhenNear>
        ) : null}
      </div>
      {edit && PARTS.has(edit) && shown && tick.may ? (
        <EditPart key={edit} part={edit as Exclude<ShopPart, 'tick'>} shown={shown} onSaved={saved} onClose={() => close('edit')} />
      ) : null}
    </>
  );
}

/** What is left first. On a phone everything that is done is one line until it is asked for. */
function Parts({
  setup,
  shown,
  may,
  onEdit,
  onAsk,
  asking,
}: {
  setup: ShopSetup;
  shown: MarketSettings;
  may: boolean;
  onEdit: (part: ShopPart) => void;
  onAsk: () => void;
  asking: boolean;
}) {
  const { t, locale, num, dayMonth } = useSums();
  const [all, setAll] = useState(false);
  const rows = shopRows(setup);
  const left = rows.filter((row) => !row.done);
  const finished = rows.filter((row) => row.done);

  function hint(row: ShopRow): string {
    if (row.part === 'tick') {
      if (row.done) return setup.decided_at ? t('s.shop.tickDone', { day: dayMonth(setup.decided_at) }) : t('s.shop.tickHave');
      return t(row.waiting ? 's.shop.tickWaiting' : row.locked ? 's.shop.tickLocked' : 's.shop.tickAsk');
    }
    if (row.part === 'who') {
      if (!row.done && row.missing.length < 3) return t('s.shop.missing', { what: row.missing.map((key) => t(`s.set.short.${key}`)).join(', ') });
      return shown.shop_category ? categoryText(shown.shop_category, locale) : '';
    }
    if (row.part === 'phone') return t(row.done ? 's.shop.phoneSet' : 's.shop.phoneHint');
    if (row.part === 'page') return (shown.facebook_page || shown.website || t('s.shop.oneOf')).replace(/^https?:\/\/(www\.)?/, '');
    if (row.part === 'city') return shown.city ?? '';
    if (row.part === 'cover') return t('s.shop.coverHint');
    return row.done ? ((locale === 'bn' ? shown.about_bn : shown.about_en) ?? shown.about_bn ?? shown.about_en ?? '') : t('s.shop.aboutHint');
  }

  const line = (row: ShopRow) => (
    <li key={row.part} className="sl-part" data-testid={`shop-part-${row.part}`} data-done={row.done}>
      <Done done={row.done} />
      <span className="sl-part__words">
        <b>{t(`s.shop.${row.part}`)}</b>
        <span className="sl-soft">{hint(row)}</span>
      </span>
      {!may ? null : row.part === 'tick' ? (
        row.done || row.locked ? null : (
          <button type="button" className="sf-btn sf-btn--main" disabled={asking} onClick={onAsk} data-testid="shop-ask-tick">
            {t('s.shop.ask')}
          </button>
        )
      ) : (
        <button type="button" className={row.done ? 'sf-btn' : 'sf-btn sf-btn--soft'} onClick={() => onEdit(row.part)} aria-label={`${t(row.done ? 's.shop.edit' : row.part === 'about' ? 's.shop.write' : 's.shop.add')}: ${t(`s.shop.${row.part}`)}`}>
          {t(row.done ? 's.shop.edit' : row.part === 'about' ? 's.shop.write' : 's.shop.add')}
        </button>
      )}
    </li>
  );

  return (
    <>
      <div className="sl-start__head">
        <span className="sf-ring sl-ring" style={{ '--score': setup.score } as React.CSSProperties} role="img" aria-label={`${num(setup.score)}%`}>
          <span className="sf-wide">{num(setup.score)}%</span>
        </span>
        <div>
          <h2>{left.length ? t('s.shop.left', { n: left.length }) : t('s.shop.ready')}</h2>
          <p className="sl-soft sf-wide">{t(left.length ? 's.shop.leftHint' : 's.shop.readyHint')}</p>
        </div>
      </div>
      {setup.reason ? (
        <p className="notice notice--warn" data-testid="shop-change">
          <b>{t('s.set.change')}</b> {setup.reason}
        </p>
      ) : null}
      {may ? null : <p className="sl-soft">{t('s.shop.noChange')}</p>}
      <ul>
        {left.map(line)}
        {finished.length ? (
          <li className="sl-part sf-narrow sl-part--sum">
            <button type="button" onClick={() => setAll(!all)} aria-expanded={all}>
              <Done done />
              <span className="sl-part__words">
                <b>{finished.map((row) => t(`s.shop.${row.part}`)).join(', ')}</b>
                <span className="sl-soft">{t('s.shop.fine')}</span>
              </span>
            </button>
          </li>
        ) : null}
      </ul>
      <ul className={all ? 'sl-finished sl-finished--open' : 'sl-finished'}>{finished.map(line)}</ul>
    </>
  );
}

/** On a phone the bar has five places: the rest of the shop is behind this page. */
function Doors() {
  const { t } = useSums();
  const doors: [href: string, title: string, hint: string][] = [
    [PLANS_HREF, t('s.shop.plan'), t('s.shop.planHint')],
    ['/creators/account', t('s.shop.settings'), t('s.shop.settingsHint')],
    ['/dashboard', t('s.shop.workstation'), t('s.shop.workstationHint')],
  ];
  return (
    <nav className="sf-card sl-doors sf-narrow" aria-label={t('s.shop.settings')}>
      {doors.map(([href, title, hint]) => (
        <Link key={href} href={href}>
          <span>
            <b>{title}</b>
            <span className="sl-soft">{hint}</span>
          </span>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="m9 6 6 6-6 6" />
          </svg>
        </Link>
      ))}
    </nav>
  );
}
