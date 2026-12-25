'use client';

// Q-1 item 4: this screen's strings load with it.
import '@/lib/network-screen-register';
import Link from 'next/link';
import { useState } from 'react';

import { DealShare } from '@/components/market/DealShare';
import { ErrorState, LoadingBlock } from '@/components/ui';
import { api, type Page } from '@/lib/api';
import { count } from '@/lib/channel';
import { featureOpen } from '@/lib/features';
import type { StringKey } from '@/lib/i18n';
import { offAir, type ContractView, type EarningsSummary } from '@/lib/market-deals';
import type { CreatorTrust } from '@/lib/market-trust';
import { formatPaisa } from '@/lib/money';
import type { NetLocale } from '@/lib/network';
import { activityItems, hrefFor, type AppNotification } from '@/lib/notifications';
import { currentStep, pipeline, type PipelineKey } from '@/lib/studio-home';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import { useApi, type AsyncState } from '@/lib/useApi';

/** P5 Studio Home blocks (StudioHome.dc.html), real data only (D13). */

/**
 * "Money on its way to you": on the way → on hold → due → paid. Q-7: each step is a
 * button. The step holding the money nearest to the creator is open first; tapping
 * another says what it means, how many orders stand there and opens those orders.
 */
export function MoneyPipeline({ earnings }: { earnings: AsyncState<EarningsSummary> }) {
  const { t, locale } = useSession();
  const [chosen, setChosen] = useState<PipelineKey | null>(null);
  const loc = locale as NetLocale;
  const data = earnings.data;
  const steps = pipeline(data, new Date());
  const now = currentStep(steps);
  const open = steps.find((step) => step.key === (chosen ?? now ?? 'way'));
  const escrow = data?.settlement_mode === 'ESCROW';
  return (
    <section className="card card__body homeblock" data-testid="studio-pipeline">
      <h2 className="card__title">{t('st.pipelineTitle')}</h2>
      {earnings.error && !data ? <ErrorState error={earnings.error} onRetry={earnings.reload} /> : null}
      {!data && !earnings.error ? <LoadingBlock rows={2} columns={4} /> : null}
      {data && open ? (
        <>
          <ol className="pipeline">
            {steps.map((step, index) => (
              <li key={step.key}>
                <button
                  type="button"
                  className={`pipeline__step${step.count + step.hires ? ' pipeline__step--has' : ''}`}
                  aria-pressed={step.key === open.key}
                  aria-controls="pipeline-about"
                  onClick={() => setChosen(step.key)}
                >
                  <span className="pipeline__num" aria-hidden="true">
                    {count(index + 1, loc)}
                  </span>
                  <span className="tile__label">{t(`st.step.${step.key}`)}</span>
                  <strong className="stat__value">{formatPaisa(step.amount_paisa, { locale })}</strong>
                  <span className="delta">
                    {t('earn.count', { n: count(step.count, loc) })}
                    {step.hires ? ` · ${t('earn.hires', { n: count(step.hires, loc) })}` : ''}
                  </span>
                </button>
              </li>
            ))}
          </ol>
          <div className="pipeline__about" id="pipeline-about" aria-live="polite" data-testid="pipeline-about">
            <p>{t(open.key === 'due' && escrow ? 'st.about.dueEscrow' : `st.about.${open.key}`)}</p>
            {open.safeInDays !== null ? <p className="card__hint">{t('st.nextSafe', { n: count(open.safeInDays, loc) })}</p> : null}
            {now === null ? (
              <Link href="/studio/opportunities" className="btn btn--sm btn--primary">
                {t('st.findDeal')}
              </Link>
            ) : open.count ? (
              <Link href={`/studio/earnings?step=${open.key}`} className="btn btn--sm btn--primary">
                {t('st.seeOrders')}
              </Link>
            ) : open.hires ? null : (
              <p className="card__hint">{t('st.ordersNone')}</p>
            )}
            {open.hires ? (
              <Link href="/studio/hires" className="btn btn--sm">
                {t('st.seeHires')}
              </Link>
            ) : null}
          </div>
          <p className="card__hint">{t(escrow ? 'st.escrowLine' : 'st.directLine')}</p>
        </>
      ) : null}
    </section>
  );
}

/** "Reviews to write (n)", only while there is one. */
export function ReviewsToWrite() {
  const { t, locale } = useSession();
  const pending = useApi<{ pending: number }>('/market/reviews/count').data?.pending ?? 0;
  if (!pending) return null;
  return (
    <section className="card card__body homeblock" data-testid="studio-reviews">
      <div className="homeblock__head">
        <h2 className="card__title">{t('trust.toWrite', { n: count(pending, locale as NetLocale) })}</h2>
        <Link href="/studio/reviews" className="btn btn--sm btn--primary">
          {t('trust.toWriteCta')}
        </Link>
      </div>
    </section>
  );
}

/** "Level N": progress to the next level and what is left. */
export function LevelCard() {
  const { t, locale } = useSession();
  const trust = useApi<CreatorTrust>('/market/trust');
  const data = trust.data;
  if (!data || data.kind !== 'CREATOR') return null;
  const next = data.progress.next;
  const named = (code: string) => t(`trust.level.${code}` as StringKey);
  const title = t('st.level', { n: count(data.level, locale as NetLocale), name: named(data.level_name) });
  const done = next ? Math.min(100, Math.round((data.progress.delivered / Math.max(next.min_delivered, 1)) * 100)) : 100;
  return (
    <section className="card card__body homeblock" data-testid="studio-level">
      <div className="homeblock__head">
        <h2 className="card__title">{title}</h2>
        <Link href="/studio/level" className="btn btn--sm btn--ghost">
          {t('acct.open')}
        </Link>
      </div>
      <div className="meter" role="progressbar" aria-label={title} aria-valuenow={done} aria-valuemin={0} aria-valuemax={100}>
        <span className="meter__fill" style={{ width: `${done}%` }} />
      </div>
      <p className="card__hint">
        {next ? t('st.toNext', { n: count(next.delivered_to_go, locale as NetLocale), name: named(next.name) }) : t('st.topLevel')}
      </p>
    </section>
  );
}

/** "Share kit": a tab per active deal; link, code, caption, share buttons, clicks. */
export function ShareKit() {
  const { t, locale } = useSession();
  const contracts = useApi<{ items: ContractView[] }>('/market/contracts');
  const active = (contracts.data?.items ?? []).filter((item) => item.status === 'ACTIVE' && !offAir(item));
  const [tab, setTab] = useState(0);
  if (!active.length) return null;
  const at = Math.min(tab, active.length - 1);
  const contract = active[at];
  if (!contract) return null;
  return (
    <section className="homeblock" id="share-kit" data-testid="studio-sharekit">
      <h2 className="card__title">{t('st.shareTitle')}</h2>
      {active.length > 1 ? (
        <div className="tabbar" role="tablist">
          {active.slice(0, 6).map((item, index) => (
            <button key={item.id} type="button" role="tab" className="tabbar__tab" aria-selected={index === at} onClick={() => setTab(index)}>
              {(locale === 'bn' ? item.listing.title_bn : null) ?? item.listing.title_en ?? item.counterpart.name}
            </button>
          ))}
        </div>
      ) : null}
      <DealShare contract={contract} />
      <p className="card__hint">{t('st.clicks', { n: count(contract.clicks.human, locale as NetLocale) })}</p>
    </section>
  );
}

interface BrandRow {
  id: string;
  name: string;
  initial: string;
  pays_on_time: boolean;
  following: boolean;
  logo_url?: string | null;
}

/** "Shops looking for creators like you": 3 brands with Follow. */
export function BrandsRail() {
  const { t } = useSession();
  const brands = useApi<{ items: BrandRow[] }>('/network/brands');
  const [followed, setFollowed] = useState<Record<string, true>>({});
  const items = (brands.data?.items ?? []).slice(0, 3);
  if (!items.length) return null;
  async function follow(id: string) {
    try {
      await api.post(`/network/brands/${id}/follow`, {});
      setFollowed((value) => ({ ...value, [id]: true }));
    } catch {
      /* Brands shows the real state */
    }
  }
  return (
    <section className="card card__body homeblock" data-testid="studio-brands">
      <div className="homeblock__head">
        <h2 className="card__title">{t('st.brandsTitle')}</h2>
        <Link href="/studio/brands" className="btn btn--sm btn--ghost">
          {t('acct.open')}
        </Link>
      </div>
      <ul className="linklist">
        {items.map((brand) => {
          const on = brand.following || followed[brand.id];
          return (
            <li key={brand.id} className="homestep homestep--row">
              <span className="homestep__text">
                <Link href={`/studio/brands?shop=${brand.id}`}>
                  <strong>{brand.name}</strong>
                </Link>
                {brand.pays_on_time ? <span className="table__sub">{t('net.brands.paysOnTime')}</span> : null}
              </span>
              <button type="button" className="btn btn--sm" disabled={on} onClick={() => void follow(brand.id)}>
                {on ? t('st.following') : t('net.brands.follow')}
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** "On your deals right now" from the creator's market notifications. */
export function StudioActivity() {
  const { t, locale } = useSession();
  const list = useApi<Page<AppNotification>>('/notifications', { limit: 8, category: 'MARKET', lang: locale });
  const items = activityItems(list.data?.items);
  return (
    <section className="card card__body homeblock" data-testid="studio-activity">
      <h2 className="card__title">{t('sh.activityTitle')}</h2>
      {list.data && !items.length ? <p className="card__hint">{t('st.activityEmpty')}</p> : null}
      <ul className="linklist">
        {items.map((item) => {
          const href = hrefFor(item, 'studio');
          return (
            <li key={item.id} className="homestep homestep--row">
              <span className="homestep__text">
                <strong>{item.title}</strong>
                <span className="table__sub">{item.body}</span>
              </span>
              {href ? (
                <Link href={href} className="btn btn--sm btn--ghost">
                  {t('acct.open')}
                </Link>
              ) : null}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** Paid briefs while campaigns are early access: "Make my rate card" meanwhile. */
export function PaidBriefsCard() {
  const { t } = useSession();
  const { me } = useShop();
  if (featureOpen(me, 'campaigns')) return null;
  return (
    <section className="card card__body homeblock" data-testid="studio-briefs-early">
      <div className="homeblock__head">
        <h2 className="card__title">{t('st.briefsTitle')}</h2>
        <span className="statuschip statuschip--soon">{t('ea.state.early')}</span>
      </div>
      <p className="card__hint">{t('ea.c.promise')}</p>
      <div>
        <Link href="/studio/rate-card" className="btn btn--sm btn--primary">
          {t('st.rateCard')}
        </Link>
      </div>
    </section>
  );
}
