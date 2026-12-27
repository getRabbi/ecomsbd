'use client';

// This screen's strings load with it.
import '@/lib/network-screen-register';
import '@/lib/market-v2-register';
import './market-v2.css';
import Link from 'next/link';
import { useState } from 'react';

import { toast } from '@/components/glass/toast';
import { Icon, type IconName } from '@/components/icons';
import { DealShare } from '@/components/market/DealShare';
import { ErrorState, LoadingBlock } from '@/components/ui';
import { api, upload } from '@/lib/api';
import { dateLine } from '@/lib/channel';
import { inDigits } from '@/lib/digits';
import type { StringKey } from '@/lib/i18n';
import { offAir, shareCaption, type ContractView, type EarningsSummary } from '@/lib/market-deals';
import type { CreatorTrust } from '@/lib/market-trust';
import { formatPaisa } from '@/lib/money';
import type { NetLocale } from '@/lib/network';
import { shrinkPhoto } from '@/lib/photo';
import { useSession } from '@/lib/session';
import { currentStep, draftDue, openJobs, pipeline, type CreatorCounts, type JobKey, type PipelineStep } from '@/lib/studio-home';
import { useApi, type AsyncState } from '@/lib/useApi';

import { shopHref, useShopKind } from './DealCards';
import { Photo } from './Face';

/** Creator Home of Marketplace V2: each block from real data only (D1, D13). */

/** An approved creator without a photo: one card that asks for it and takes it here (D11). */
export function PhotoCard({ onSaved }: { onSaved: () => void }) {
  const { t } = useSession();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function send(file: File | undefined) {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const form = new FormData();
      // A file that is not an image goes as it is: the API says which kinds it takes.
      form.append('image', (await shrinkPhoto(file)) ?? file);
      await upload('/market/creator/profile/photo', form);
      toast(t('mv.st.photoSaved'));
      onSaved();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="mv-band" data-testid="studio-photo">
      <div className="mv-grow">
        <h2>{t('mv.st.photo')}</h2>
        <p className="mv-soft">{t('mv.st.photoBody')}</p>
        {error ? <ErrorState error={error} /> : null}
      </div>
      <label className="mv-btn mv-btn--main mv-file" aria-disabled={busy || undefined}>
        {t(busy ? 'mv.c.posting' : 'mv.c.photo')}
        <input type="file" accept="image/jpeg,image/png,image/webp" disabled={busy} onChange={(event) => void send(event.target.files?.[0])} />
      </label>
    </section>
  );
}

const has = (step: PipelineStep) => step.count + step.hires > 0;

/**
 * The money: the sum nearest to the creator, then each step it stands at. A step without
 * money is left out. What the steps mean, and their orders, are one press away.
 */
export function MoneyPanel() {
  const { t, locale } = useSession();
  const earnings = useApi<EarningsSummary>('/market/earnings/summary');
  const data = earnings.data;
  const steps = pipeline(data, new Date());
  const now = currentStep(steps);
  const main = steps.find((step) => step.key === now);
  const boxes = steps.filter(has);
  const about = (step: PipelineStep) =>
    [
      step.key === 'hold' && step.safeInDays !== null ? t('mv.st.safeIn', { n: step.safeInDays }) : null,
      step.key !== 'hold' && step.count ? (step.key === 'way' ? t('mv.st.parcels', { n: step.count }) : t('earn.count', { n: inDigits(step.count, locale) })) : null,
      step.hires ? t('earn.hires', { n: inDigits(step.hires, locale) }) : null,
    ]
      .filter(Boolean)
      .join(' · ');
  return (
    <section className="mv-panel mv-money" data-testid="studio-pipeline">
      {earnings.error && !data ? <ErrorState error={earnings.error} onRetry={earnings.reload} /> : null}
      {!data && !earnings.error ? <LoadingBlock rows={3} columns={2} /> : null}
      {data && main ? (
        <>
          <div className="mv-head mv-money__top">
            <div>
              <h2>{t(`mv.st.${main.key}`)}</h2>
              <b className="mv-money__sum">{formatPaisa(main.amount_paisa, { locale })}</b>
            </div>
            <Link href="/studio/earnings" className="mv-btn">
              {t('mv.st.allOrders')}
            </Link>
          </div>
          {boxes.length > 1 ? (
            <div className="mv-money__boxes">
              {boxes.map((step) => (
                <Link
                  key={step.key}
                  href={step.count || !step.hires ? `/studio/earnings?step=${step.key}` : '/studio/hires'}
                  title={t(step.key === 'due' && data.settlement_mode === 'ESCROW' ? 'st.about.dueEscrow' : `st.about.${step.key}`)}
                  data-on={step.key === main.key || undefined}
                >
                  <span>{t(`mv.st.${step.key}`)}</span>
                  <b>{formatPaisa(step.amount_paisa, { locale })}</b>
                  <span>{about(step)}</span>
                </Link>
              ))}
            </div>
          ) : (
            <p className="mv-money__note">{t(main.key === 'due' && data.settlement_mode === 'ESCROW' ? 'st.about.dueEscrow' : `st.about.${main.key}`)}</p>
          )}
        </>
      ) : null}
      {data && !main ? (
        <>
          <h2 className="mv-money__none">{t('mv.st.noMoney')}</h2>
          <p>{t('mv.st.noMoneyBody')}</p>
          <Link href="/studio/opportunities" className="mv-btn mv-btn--main">
            {t('st.findDeal')}
          </Link>
        </>
      ) : null}
      {data ? <p className="mv-money__note mv-money__how">{t(data.settlement_mode === 'ESCROW' ? 'st.escrowLine' : 'st.directLine')}</p> : null}
    </section>
  );
}

const JOB_ICON: Record<JobKey, IconName> = {
  draft: 'document',
  offer: 'campaigns',
  message: 'messaging',
  statement: 'money',
  milestone: 'money',
  invite: 'store',
  review: 'star',
};

/** One row per thing somebody waits for; the first is the one to do first. */
export function WaitingForYou({ counts, toReview }: { counts: AsyncState<CreatorCounts>; toReview: number | undefined }) {
  const { t, locale } = useSession();
  const n = counts.data;
  const jobs = openJobs(n, toReview);

  function words(key: JobKey, count: number): [title: string, sub: string] {
    if (key === 'message') return [t('mv.w.message', { shop: n?.unread_from ?? t('mv.shop') }), t('mv.w.message.sub', { n: count })];
    if (key !== 'draft') return [t(`mv.w.${key}`, { n: count }), t(`mv.w.${key}.sub`)];
    const due = draftDue(n?.draft_due_at ?? null, new Date());
    const date = n?.draft_due_at ? dateLine(n.draft_due_at, locale as NetLocale) : '';
    return [t(`mv.w.draft.${due}`, { title: n?.draft_title ?? '', date }), count > 1 ? t('mv.w.draft.more', { n: count - 1 }) : t('mv.w.draft.sub')];
  }

  return (
    <section className="mv-panel" data-testid="studio-waiting">
      <div className="mv-head">
        <h2>{t('mv.w.title')}</h2>
        {jobs.length ? <span className="mv-soft">{t('mv.w.things', { n: jobs.length })}</span> : null}
      </div>
      {counts.error && !n ? <ErrorState error={counts.error} onRetry={counts.reload} /> : null}
      {!n && !counts.error ? <LoadingBlock rows={3} columns={2} /> : null}
      {n && !jobs.length ? <p className="mv-soft">{t('mv.w.none')}</p> : null}
      <div className="mv-rows">
        {jobs.map(({ key, count, href }, i) => {
          const [title, sub] = words(key, count);
          return (
            <div key={key} className="mv-listing" data-testid={`waiting-${key}`}>
              <span className="mv-need mv-need--brand" aria-hidden="true">
                <Icon name={JOB_ICON[key]} size={20} />
              </span>
              <span className="mv-grow">
                <b>{title}</b>
                <span>{sub}</span>
              </span>
              <Link href={href} className={i ? 'mv-btn' : 'mv-btn mv-btn--main'}>
                {t(`mv.w.${key}.cta`)}
              </Link>
            </div>
          );
        })}
      </div>
    </section>
  );
}

/** A tab per running deal: its link and code, what they brought, and one press to copy both. */
export function ShareAndEarn() {
  const { t, locale } = useSession();
  const contracts = useApi<{ items: ContractView[] }>('/market/contracts');
  const [picked, setPicked] = useState<string | null>(null);
  const [copied, setCopied] = useState<string | null>(null);
  const [more, setMore] = useState(false);
  const active = (contracts.data?.items ?? []).filter((item) => item.status === 'ACTIVE' && !offAir(item));
  const contract = active.find((item) => item.id === picked) ?? active[0];
  const link = contract?.links.find((item) => item.active) ?? contract?.links[0];
  if (!contract || !link) return null;
  const titleOf = (item: ContractView) => (locale === 'bn' ? item.listing.title_bn : null) ?? item.listing.title_en ?? item.counterpart.name ?? '';
  const promo = contract.promo_code?.active ? contract.promo_code.code : null;
  const discount = Number(contract.terms.customer_discount_bps ?? 0) / 100;
  const numbers: [value: number | undefined, label: string][] = [
    [contract.clicks.human, t('mv.e.clicks', { n: contract.clicks.human })],
    [contract.orders, t('mv.h.orders', { n: contract.orders ?? 0 })],
    [contract.delivered, t('mv.delivered')],
  ];
  // Three zeros say nothing about a deal taken today.
  const known = numbers.filter(([value]) => value !== undefined);

  async function copy() {
    if (!contract || !link) return;
    try {
      await navigator.clipboard.writeText(shareCaption(titleOf(contract), link.code, promo, locale === 'bn' ? 'bn' : 'en'));
      setCopied(contract.id);
      toast(t('mv.e.copied'));
    } catch {
      // The browser refused: the fields below can be copied by hand.
      setMore(true);
    }
  }

  return (
    <section className="mv-panel" id="share-kit" data-testid="studio-sharekit">
      <h2>{t('mv.e.title')}</h2>
      {active.length > 1 ? (
        <div className="mv-chips" role="group" aria-label={t('mv.e.title')}>
          {active.slice(0, 6).map((item) => (
            <button key={item.id} type="button" className="mv-chip" aria-pressed={item.id === contract.id} onClick={() => setPicked(item.id)}>
              {titleOf(item)}
            </button>
          ))}
        </div>
      ) : (
        <b>{titleOf(contract)}</b>
      )}
      <div className="mv-share">
        <b>{`ecomsbd.com/go/${link.code}`}</b>
        {promo ? <span>{discount > 0 ? t('mv.e.code', { code: promo, pct: discount }) : t('mv.e.codeOnly', { code: promo })}</span> : null}
      </div>
      {known.some(([value]) => value) ? (
        <div>
          <div className="mv-three">
            {known.map(([value, label]) => (
              <span key={label}>
                <b>{inDigits(value ?? 0, locale)}</b>
                {label}
              </span>
            ))}
          </div>
          <p className="mv-soft mv-small">{t('mv.e.sofar')}</p>
        </div>
      ) : null}
      <button type="button" className="mv-btn mv-btn--main mv-btn--big" onClick={() => void copy()} data-testid="share-copy">
        {t(copied === contract.id ? 'mv.e.copied' : 'mv.e.copy')}
      </button>
      <button type="button" className="mv-link mv-soft" aria-expanded={more} onClick={() => setMore(!more)}>
        {t('mv.e.more')}
      </button>
      {more ? <DealShare key={contract.id} contract={contract} /> : null}
    </section>
  );
}

/** What is left to the next level and, for who joined the list, this month's place. */
export function LevelPanel() {
  const { t, locale } = useSession();
  const data = useApi<CreatorTrust>('/market/trust').data;
  if (!data || data.kind !== 'CREATOR') return null;
  const { next, delivered } = data.progress;
  const named = (code: string) => t(`trust.level.${code}` as StringKey);
  const left = next?.delivered_to_go ?? 0;
  const title = next && left > 0 ? t('mv.l.next', { n: left, level: next.level, name: named(next.name) }) : t('mv.l.now', { level: data.level, name: named(data.level_name) });
  const done = next ? Math.min(100, Math.round((delivered / Math.max(next.min_delivered, 1)) * 100)) : 100;
  const month = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Dhaka', year: 'numeric', month: '2-digit' }).format(new Date());
  // Last month's place is not this month's.
  const rank = data.leaderboard_opt_in && data.leaderboard?.month === month ? data.leaderboard : null;
  return (
    <section className="mv-panel" data-testid="studio-level">
      <h2>{title}</h2>
      <div className="mv-meter" role="progressbar" aria-label={title} aria-valuenow={done} aria-valuemin={0} aria-valuemax={100}>
        <span style={{ width: `${done}%` }} />
      </div>
      <p className="mv-soft">{next ? t(`trust.level.unlocks.${next.level}` as StringKey) : t('st.topLevel')}</p>
      {rank ? (
        <div className="mv-best-row">
          <b className="mv-need mv-need--brand mv-rank" aria-hidden="true">
            {inDigits(rank.rank, locale)}
          </b>
          <span className="mv-grow">
            <b>{t('mv.l.rank', { n: rank.rank })}</b>
            <span>{t('mv.l.rankOf', { n: rank.of })}</span>
          </span>
        </div>
      ) : null}
      <Link href="/studio/level" className="mv-more">
        {t('mv.l.see')}
      </Link>
    </section>
  );
}

interface ViewsAnswer {
  days: number;
  /** `null`: fewer than five shops, so only the suggestions are sent. */
  shops: number | null;
  suggested: { seller_tenant_id: string; name: string; category: string | null; logo_url: string | null; live_deals: number }[];
}

/** How many shops looked, never which ones (D7); under five of them, shops to follow. */
export function ProfileViews() {
  const { t } = useSession();
  const kindOf = useShopKind();
  const views = useApi<ViewsAnswer>('/network/profile-views');
  const [followed, setFollowed] = useState<string[]>([]);
  const data = views.data;
  if (!data) return null;
  if (data.shops !== null) {
    return (
      <section className="mv-band mv-band--plain" data-testid="studio-views">
        <div className="mv-grow">
          <h2>{t('mv.v.title', { n: data.shops })}</h2>
          <p className="mv-soft">
            {t('mv.v.days', { n: data.days })}. {t('mv.v.body')}
          </p>
        </div>
        <Link href="/studio/profile" className="mv-btn">
          {t('mv.v.edit')}
        </Link>
      </section>
    );
  }
  if (!data.suggested.length) return null;

  async function follow(id: string) {
    try {
      await api.post(`/network/brands/${id}/follow`, {});
      setFollowed((ids) => [...ids, id]);
    } catch {
      // The shop's page shows the real state.
    }
  }

  return (
    <section className="mv-panel" data-testid="studio-shops">
      <div className="mv-head">
        <h2>{t('mv.v.like')}</h2>
        <Link href="/studio/brands" className="mv-more">
          {t('mv.v.all')}
        </Link>
      </div>
      <div className="mv-shops">
        {data.suggested.map((shop) => {
          const on = followed.includes(shop.seller_tenant_id);
          return (
            <div key={shop.seller_tenant_id} className="mv-listing">
              <span className="mv-thumb">
                <Photo name={shop.name} url={shop.logo_url} niche={shop.category} />
              </span>
              <span className="mv-grow">
                <Link href={shopHref(shop.seller_tenant_id)}>
                  <b>{shop.name}</b>
                </Link>
                <span>{[kindOf(shop.category), shop.live_deals ? t('mv.v.deals', { n: shop.live_deals }) : null].filter(Boolean).join(' · ')}</span>
              </span>
              <button type="button" className="mv-btn" disabled={on} onClick={() => void follow(shop.seller_tenant_id)}>
                {t(on ? 'mv.following' : 'mv.follow')}
              </button>
            </div>
          );
        })}
      </div>
    </section>
  );
}
