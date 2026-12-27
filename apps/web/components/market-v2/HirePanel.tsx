'use client';

import '@/lib/market-v2-register';
import './market-v2.css';
import Link from 'next/link';
import { useEffect, useState } from 'react';

import { ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import type { RatePackage } from '@/lib/channel';
import { featureOpen } from '@/lib/features';
import { offerName, pct, viewOfQuote, type DealQuote, type FeeLocale, type FeeView } from '@/lib/fees';
import type { QuoteView } from '@/lib/hire-work';
import type { StringKey } from '@/lib/i18n';
import { fairMark, firstName, packagePrice, PAYMENT_STEPS_OPEN, type PriceRange } from '@/lib/market-v2';
import { formatPaisa } from '@/lib/money';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

import { InviteButton, type CreatorActions, type Subject } from './actions';
import { useFormatLabel } from './CreatorCardV2';
import { Line, SHIELD } from './icons';

interface Priced {
  view: FeeView | null;
  protection: QuoteView['protection'];
  problem: string | null;
  error: unknown;
}

const NOTHING: Priced = { view: null, protection: null, problem: null, error: null };

/**
 * What the picked package costs this shop, always from the API (D5). Where hiring is open:
 * the hire's own quote, with how the money is protected. Else the fee of that price.
 */
function useQuote(handle: string, pack: RatePackage, rush: boolean, hiring: boolean): Priced {
  const amount = packagePrice(pack.terms).fundingPaisa + (rush ? (pack.extras.rush_paisa ?? 0) : 0);
  const plain = useApi<DealQuote>(!hiring && amount > 0 ? '/promotions/quote' : null, { type: 'HIRE', amount });
  const key = `${handle}|${pack.id}|${rush}`;
  const [hire, setHire] = useState<{ key: string; quote: QuoteView | null; error: unknown } | null>(null);
  useEffect(() => {
    if (!hiring) return undefined;
    let live = true;
    api
      .post<QuoteView>('/hires/quote', { creator_handle: handle, package_id: pack.id, rush })
      .then((quote) => live && setHire({ key, quote, error: null }))
      .catch((error: unknown) => live && setHire({ key, quote: null, error }));
    return () => {
      live = false;
    };
  }, [hiring, handle, pack.id, rush, key]);

  if (!hiring) {
    // The answer of the package before this one is not this one's price.
    const view = plain.data?.creator_paisa === amount ? viewOfQuote(plain.data) : null;
    return { ...NOTHING, view, error: view ? null : plain.error };
  }
  if (hire?.key !== key) return NOTHING;
  const q = hire.quote;
  if (!q) return { ...NOTHING, error: hire.error };
  return {
    view: {
      creatorPaisa: q.funding_paisa,
      grossPaisa: q.fee_gross_paisa,
      discountPaisa: q.discount_paisa,
      feePaisa: q.fee_paisa,
      totalPaisa: q.total_paisa,
      feeBps: q.fee_bps,
      offer: q.promotion,
    },
    protection: q.protection,
    problem: q.problem,
    error: null,
  };
}

/**
 * The price of the picked package and what to do next. "Hire" only where both sides may
 * (D4); everywhere else the same panel, with the fee in the price, invites.
 */
export function HirePanel({
  subject,
  pack,
  actions,
  bar = false,
}: {
  subject: Subject;
  pack: RatePackage;
  actions: CreatorActions;
  /** With the phone's fixed price bar. */
  bar?: boolean;
}) {
  const { t, locale } = useSession();
  const formatLabel = useFormatLabel();
  const { me, can } = useShop();
  const { creator } = subject;
  const hiring = creator.hireOpen && featureOpen(me, 'direct_hire') && can('hire.manage');
  // "Ready sooner" belongs to the package it was asked for.
  const [rushFor, setRushFor] = useState<string | null>(null);
  const rush = rushFor === pack.id;
  const price = packagePrice(pack.terms);
  const priced = useQuote(creator.handle, pack, rush, hiring);
  const view = priced.view;
  const name = firstName(creator.name);
  const money = (paisa: number) => formatPaisa(paisa, { locale });
  const total = price.basis === 'TOTAL';
  const range = useApi<PriceRange>(total ? '/creators/price-range' : null, {
    format: pack.format,
    handle: pack.platform ? creator.handle : undefined,
    platform: pack.platform ?? undefined,
    niche: pack.platform ? undefined : creator.niches[0],
  });
  const fair = total && price.paisa ? fairMark(price.paisa, range.data) : null;
  const rushDays = total ? pack.extras.rush_days : undefined;
  const nothingNow = price.basis === 'DELIVERY';
  const problem = actions.problem(creator.handle);

  const hireHref = `/creators/hire?handle=${encodeURIComponent(creator.handle)}&package=${encodeURIComponent(pack.id)}${rush ? '&rush=1' : ''}`;
  const main = hiring ? (
    <Link className="mv-btn mv-btn--main mv-btn--big" href={hireHref} data-testid="profile-hire">
      {nothingNow ? t('mv.p.start', { name }) : total && view ? t('mv.p.hire', { name, price: money(view.totalPaisa) }) : t('mv.p.hireMost', { name })}
    </Link>
  ) : (
    <InviteButton subject={subject} actions={actions} className="mv-btn--big" testId="profile-invite" />
  );

  return (
    <div className="mv-panel mv-hire" data-testid="hire-panel" data-hiring={hiring || undefined}>
      <div className="mv-head">
        <h2>{pack.title ?? formatLabel(pack.format)}</h2>
        <span className="mv-soft">{t('mv.days', { n: rush && rushDays ? rushDays : pack.delivery_days })}</span>
      </div>
      {nothingNow ? (
        <div>
          <b>{t('mv.p.freeStart')}</b>
          <p className="mv-soft">{t('mv.p.freeStartBody')}</p>
        </div>
      ) : (
        <>
          <dl className="mv-sum">
            <div>
              <dt>{t(total ? 'mv.p.gets' : 'mv.p.getsMost', { name })}</dt>
              <dd>{money(price.fundingPaisa)}</dd>
            </div>
            {rushDays ? (
              <div>
                <dt>
                  <label className="mv-switch">
                    <input type="checkbox" role="switch" checked={rush} onChange={(event) => setRushFor(event.target.checked ? pack.id : null)} />
                    <span aria-hidden="true" />
                    {t('mv.p.rush', { n: rushDays })}
                  </label>
                </dt>
                <dd>+{money(pack.extras.rush_paisa ?? 0)}</dd>
              </div>
            ) : null}
            {view ? (
              <>
                <div>
                  <dt>{t('mv.p.fee', { pct: pct(view.feeBps ?? 0, locale as FeeLocale) })}</dt>
                  <dd>{money(view.grossPaisa)}</dd>
                </div>
                {view.discountPaisa ? (
                  <div className="mv-sum__off">
                    <dt>{view.offer ? offerName(view.offer, locale as FeeLocale) : t('mv.p.offer')}</dt>
                    <dd>−{money(view.discountPaisa)}</dd>
                  </div>
                ) : null}
                <div className="mv-sum__total">
                  <dt>{t(total ? 'mv.p.total' : 'mv.p.totalMost')}</dt>
                  <dd data-testid="hire-total">{money(view.totalPaisa)}</dd>
                </div>
              </>
            ) : priced.error ? null : (
              <div className="mv-sum__total" aria-hidden="true">
                <dt className="skeleton skeleton--text" />
              </div>
            )}
          </dl>
          {fair && range.data ? (
            <div className="mv-fair" data-testid="fair-price">
              <b>{t(fair.word)}</b>
              <span className="mv-fair__bar">
                <span style={{ left: `${fair.at}%` }} />
              </span>
              <span className="mv-fair__ends">
                <span>{money(range.data.low_paisa ?? 0)}</span>
                <span>{t('mv.p.usual')}</span>
                <span>{money(range.data.high_paisa ?? 0)}</span>
              </span>
            </div>
          ) : null}
        </>
      )}
      {priced.error ? <ErrorState error={priced.error} /> : null}
      {priced.problem ? <p className="notice notice--bad">{t(`hire.w.problem.${priced.problem}` as StringKey)}</p> : null}
      {problem ? <ErrorState error={problem} /> : null}
      {main}
      {hiring || actions.gate === 'open' ? (
        <div className="mv-hire__two">
          {hiring ? <InviteButton subject={subject} actions={actions} className="mv-btn--quiet" testId="profile-invite" /> : null}
          {actions.gate === 'open' ? <MessageLink handle={creator.handle} /> : null}
        </div>
      ) : null}
      {hiring && priced.protection ? (
        <p className={priced.protection === 'DIRECT_UNPROTECTED' ? 'notice notice--warn' : 'mv-soft'}>{t(`hire.w.protection.${priced.protection}` as StringKey)}</p>
      ) : null}
      {hiring && PAYMENT_STEPS_OPEN ? <Steps name={name} /> : null}
      {bar ? (
        <div className="mv-bar" data-testid="price-bar">
          <span className="mv-grow">
            {nothingNow || view ? <b>{view ? money(view.totalPaisa) : t('mv.p.commission')}</b> : null}
            <span>{pack.title ?? formatLabel(pack.format)}</span>
          </span>
          {hiring ? (
            <Link className="mv-btn mv-btn--main" href={hireHref}>
              {nothingNow ? t('mv.p.start', { name }) : t('mv.p.hireMost', { name })}
            </Link>
          ) : (
            <InviteButton subject={subject} actions={actions} />
          )}
        </div>
      ) : null}
    </div>
  );
}

/** A creator without a rate card yet: nothing to price, still somebody to invite or write to. */
export function AskPanel({ subject, actions }: { subject: Subject; actions: CreatorActions }) {
  const { t } = useSession();
  const problem = actions.problem(subject.creator.handle);
  return (
    <div className="mv-panel mv-hire" data-testid="hire-panel">
      <p className="mv-soft">{t('mv.p.noRates')}</p>
      {problem ? <ErrorState error={problem} /> : null}
      <InviteButton subject={subject} actions={actions} className="mv-btn--big" testId="profile-invite" />
      {actions.gate === 'open' ? <MessageLink handle={subject.creator.handle} /> : null}
    </div>
  );
}

function MessageLink({ handle }: { handle: string }) {
  const { t } = useSession();
  return (
    <Link className="mv-btn" href={`/creators/inbox?creator=${encodeURIComponent(handle)}`} data-testid="profile-message">
      {t('mv.message')}
    </Link>
  );
}

function Steps({ name }: { name: string }) {
  const { t } = useSession();
  return (
    <div className="mv-steps">
      <b className="mv-row">
        <Line d={SHIELD} size={19} />
        {t('mv.p.steps')}
      </b>
      <ol>
        <li>{t('mv.p.step1', { name })}</li>
        <li>{t('mv.p.step2')}</li>
        <li>{t('mv.p.step3', { name })}</li>
      </ol>
    </div>
  );
}
