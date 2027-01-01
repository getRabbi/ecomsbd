'use client';

import Link from 'next/link';
import type { ReactNode } from 'react';

import { ErrorState } from '@/components/ui';
import { PageHeader } from '@/components/shell';
import { Photo } from '@/components/market-v2/Face';
import { creatorHref } from '@/components/market-v2/CreatorCardV2';
import { Done, Holding, Panel, useSums } from '@/components/studio/parts';
import { useTick } from '@/components/seller/useTick';
import { pct, type DealQuote } from '@/lib/fees';
import { featureOpen } from '@/lib/features';
import { fromExplore, platformLabel, shortCount } from '@/lib/market-v2';
import { PLANS_HREF } from '@/lib/plans';
import { EXAMPLE, EXAMPLE_EARNS, mainStep, pageOf, SELLING_GO, sellingNow, type FirstStep, type SellerHomeAnswer } from '@/lib/seller-home';
import { SHOP_PAGE } from '@/lib/shop-setup';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

import { soldWhat } from './soldWhat';

/** Home until the first four steps are done (D4): one strong button at a time. */
export function NewShop({ home, onChanged }: { home: SellerHomeAnswer; onChanged: () => void }) {
  const { t, locale, num, money } = useSums();
  const { me } = useShop();
  const tick = useTick(onChanged);
  const main = mainStep(home);
  const page = pageOf(home);
  const done = home.start.steps.filter((step) => (step.key === 'shop_page' ? page === 'done' : step.done)).length;
  const all = home.start.steps.length;
  const percent = Math.round((done / all) * 100);
  const posted = home.start.steps.find((step) => step.key === 'product')?.done ?? false;
  const selling = sellingNow(home);
  const sell = selling === 'live' ? null : SELLING_GO[selling];
  const phone = home.setup.steps.find((step) => step.key === 'phone')?.done;
  const what = soldWhat(home, locale);

  const button = (key: FirstStep, href: string, label: string) => (
    <Link className={`sf-btn${key === main ? ' sf-btn--main' : ' sf-wide'}`} href={href} data-testid={`first-${key}`}>
      {label}
    </Link>
  );
  // `again`: the step was done before, and its button is needed once more.
  const rows: Record<FirstStep, { hint: string; done: boolean; again?: boolean; action: ReactNode }> = {
    account: { hint: t(phone ? 's.new.accountHint' : 's.new.accountName'), done: true, action: null },
    shop_page: {
      done: page === 'done',
      hint:
        page === 'done'
          ? t('s.new.shop_pageDone')
          : page === 'waiting'
            ? t('s.new.waiting')
            : page === 'ask'
              ? t('s.new.ask')
              : home.setup.reason || `${t('s.set.done', { n: home.setup.score })} ${t('s.new.shop_pageHint')}`,
      action:
        page === 'ask' && tick.may ? (
          <button type="button" className="sf-btn sf-btn--main" disabled={tick.busy} onClick={() => void tick.ask()} data-testid="first-ask">
            {t('s.set.go.blue_tick')}
          </button>
        ) : page === 'todo' || page === 'change' ? (
          button('shop_page', SHOP_PAGE, t('s.new.shop_pageGo'))
        ) : null,
    },
    product: {
      hint: posted && sell ? `${t('s.ready.none')}${locale === 'bn' ? '।' : '.'} ${t(`s.ready.${selling}`)}` : home.selling?.live ? t('s.ready.live', { n: home.selling.live }) : t('s.new.productHint'),
      done: false,
      again: posted && sell !== null,
      action: button('product', sell?.href ?? '/creators/deals/new', t((sell?.label ?? 's.home.post') as 's.home.post')),
    },
    invites: {
      hint: sell
        ? t('s.ready.first')
        : home.start.invited
          ? t('s.new.invitesN', { n: home.start.invited, total: home.start.invites_wanted })
          : t('s.new.invitesHint'),
      done: false,
      action: button('invites', '/creators/explore', t('s.new.invitesGo')),
    },
  };
  // D9: no price of a paid video while the shop cannot order one.
  const hiring = featureOpen(me, 'direct_hire');

  return (
    <>
      <PageHeader title={t('s.new.welcome', { shop: home.shop_name })} short={t('nav.home')} />
      <div className="content sf-page sl-new" data-testid="new-shop">
        {/* A phone's bar says where you are; the page's own title is for readers there. */}
        <p className="sl-h2 sf-narrow" aria-hidden="true">
          {t('s.new.welcome', { shop: home.shop_name })}
        </p>
        <div className="sl-two">
          <section className="sf-card sl-start">
            <div className="sl-start__head">
              <span className="sf-ring sl-ring" style={{ '--score': percent } as React.CSSProperties} role="img" aria-label={t('s.new.sub', { n: done })}>
                {/* Steps, not a percentage: the shop page has the only one. */}
                <span className="sf-wide">
                  {num(done)}/{num(all)}
                </span>
              </span>
              <div>
                <h2>
                  <span className="sf-wide">{t('s.new.title')}</span>
                  <span className="sf-narrow">{t('s.new.short')}</span>
                </h2>
                <p className="sl-soft sf-wide">{t('s.new.sub', { n: done })}</p>
              </div>
            </div>
            {tick.error ? <ErrorState error={tick.error} /> : null}
            <ol>
              {home.start.steps.map(({ key, done: finished }, i) => {
                const row = rows[key];
                const over = key === 'shop_page' ? row.done : finished;
                return (
                  <li key={key} className="sl-step" data-testid={`step-${key}`} data-done={over} data-again={row.again || undefined}>
                    {over ? (
                      <Done done />
                    ) : (
                      <span className="sl-step__n" data-now={key === main || undefined}>
                        {num(i + 1)}
                      </span>
                    )}
                    <span className="sl-step__words">
                      <b>{t(`s.new.${key}`)}</b>
                      <span className="sl-soft">{row.hint}</span>
                    </span>
                    {over && !row.again ? null : row.action}
                  </li>
                );
              })}
            </ol>
          </section>
          <Costs />
        </div>
        <Example />
        <p className="sl-note sf-narrow">{t('s.new.note')}</p>
        {home.creators.length ? (
          <section className="sf-block sf-wide" data-testid="new-creators">
            <div className="sf-head">
              <h2 className="sl-h2">{what ? t('s.home.sell', { what }) : t('s.home.creators')}</h2>
              <Link href="/creators/explore">{t('s.home.all')}</Link>
            </div>
            <div className="sl-cards">
              {home.creators.map((card) => {
                const creator = fromExplore(card);
                const reel = hiring ? creator.prices.SHORT_VIDEO : undefined;
                const facts = [
                  creator.views ? t('s.home.typical', { views: shortCount(creator.views, locale) }) : '',
                  reel ? t('s.home.reelFrom', { sum: money(reel) }) : '',
                ].filter(Boolean);
                return (
                  <article key={creator.handle} className="sl-creator sl-mini" data-testid="creator-card">
                    <Photo name={creator.name} url={creator.photo} niche={creator.niches[0]} />
                    <div>
                      <h3>
                        <Link href={creatorHref(creator.handle)}>{creator.name}</Link>
                      </h3>
                      <p className="sl-creator__on">
                        {[platformLabel(creator.platform), creator.followers ? shortCount(creator.followers, locale) : ''].filter(Boolean).join(', ')}
                      </p>
                      {facts.length ? <p>{facts.join(', ')}</p> : null}
                    </div>
                  </article>
                );
              })}
            </div>
          </section>
        ) : null}
      </div>
    </>
  );
}

/** Our fee as the price book has it today; without an answer there is no number at all. */
function useExample() {
  return useApi<DealQuote>(`/fees/quote?amount=${EXAMPLE_EARNS}&type=COMMISSION`);
}

const TICKED = (
  <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="#0a6b4b" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M5 12.5l4.5 4.5L19 7.5" />
  </svg>
);

function Costs() {
  const { t, locale } = useSums();
  const quote = useExample();
  const lines = (['s.new.cost1', 's.new.cost2', 's.new.cost3', 's.new.cost4'] as const).filter((key) => key !== 's.new.cost3' || quote.data);
  return (
    <Panel title={t('s.new.costs')} className="sl-costs sf-wide" testId="new-costs">
      <ul>
        {lines.map((key) => (
          <li key={key}>
            {TICKED}
            <span>{t(key, { pct: pct(quote.data?.seller_fee_bps ?? 0, locale) })}</span>
          </li>
        ))}
      </ul>
      <Link href={PLANS_HREF}>{t('s.new.plans')}</Link>
    </Panel>
  );
}

function Example() {
  const { t, money, locale } = useSums();
  const quote = useExample();
  if (quote.error) return null;
  if (!quote.data) return <Holding height={88} />;
  const share = pct(EXAMPLE.rate_bps, locale);
  const price = money(EXAMPLE.price_paisa);
  const rows: [wide: string, narrow: string, sum: number][] = [
    [t('s.new.creator'), t('s.new.creatorPct', { pct: share }), quote.data.creator_paisa],
    [t('s.new.fee'), t('s.new.fee'), quote.data.fee_gross_paisa],
    [t('s.new.keep'), t('s.new.keep'), EXAMPLE.price_paisa - quote.data.creator_paisa - quote.data.fee_gross_paisa],
  ];
  return (
    <section className="sl-example" data-testid="new-example">
      <div>
        <h2>
          <span className="sf-wide">{t('s.new.example')}</span>
          <span className="sf-narrow">{t('s.new.exampleShort', { price })}</span>
        </h2>
        <p className="sf-wide">{t('s.new.exampleBag', { price, pct: share })}</p>
      </div>
      <dl>
        <div className="sf-wide">
          <dt>{t('s.new.buyer')}</dt>
          <dd>{price}</dd>
        </div>
        {rows.map(([wide, narrow, sum]) => (
          <div key={wide}>
            <dt>
              <span className="sf-wide">{wide}</span>
              <span className="sf-narrow">{narrow}</span>
            </dt>
            <dd>{money(sum)}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
