'use client';

// Q-1 item 4: this screen's strings load with it.
import '@/lib/network-screen-register';
import Link from 'next/link';
import { useState } from 'react';

import { PageHeader } from '@/components/shell';
import { ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import { inDigits } from '@/lib/digits';
import { EARLY_ACCESS_KEY, featureState, type FeatureState, type NetworkFeature } from '@/lib/features';
import type { StringKey } from '@/lib/i18n';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

/**
 * D7 early-access pattern (SellerCampaigns.dc.html): a built feature that is not open
 * for this workspace yet says so plainly, with what it will do, where the workspace
 * stands, "Tell me when it opens" (`POST /early-access`) and what to do meanwhile.
 * Shown instead of the screen whenever its feature is EARLY_ACCESS or COMING_SOON;
 * the screen's own API is never called.
 */
const STATE_KEY: Record<FeatureState, StringKey> = {
  OPEN: 'ea.state.open',
  EARLY_ACCESS: 'ea.state.early',
  NEEDS_APPROVAL: 'ea.state.needsApproval',
  PENDING: 'ea.state.pending',
  DECLINED: 'ea.state.declined',
  COMING_SOON: 'ea.state.soon',
};

export function EarlyAccess({
  feature,
  title,
  creator = false,
  inline = false,
}: {
  feature: NetworkFeature;
  title: StringKey;
  creator?: boolean;
  /** U4: inside a page that already has its header (Creators › For you). */
  inline?: boolean;
}) {
  const { t, locale } = useSession();
  const { me } = useShop();
  const key = EARLY_ACCESS_KEY[feature] ?? feature;
  const asked = useApi<{ items: { feature: string }[] }>(creator ? null : '/early-access');
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const onList = sent || (asked.data?.items ?? []).some((item) => item.feature === key);

  async function ask() {
    setBusy(true);
    setError(null);
    try {
      await api.post('/early-access', { feature: key });
      setSent(true);
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  const status = me?.network_status === 'APPROVED' ? 'ea.chip.approved' : me?.network_status === 'REQUESTED' ? 'ea.chip.requested' : 'ea.chip.notApproved';
  const chip = (label: StringKey, f: NetworkFeature) => {
    const state = featureState(me, f);
    return state ? (
      <span className={`statuschip statuschip--${state === 'OPEN' ? 'live' : 'soon'}`}>
        {t(label)}: {t(STATE_KEY[state])}
      </span>
    ) : null;
  };
  // U4: commission deals have their own explainer (not the paid-briefs one).
  const deals = feature === 'deals';
  const steps = deals
    ? (['ea.d.step1', 'ea.d.step2', 'ea.d.step3'] as const)
    : creator
      ? (['ea.c.step1', 'ea.c.step2', 'ea.c.step3'] as const)
      : (['ea.step1', 'ea.step2', 'ea.step3'] as const);
  const promise = deals ? 'ea.d.promise' : creator ? 'ea.c.promise' : 'ea.promise';
  const meanwhile = deals
    ? { href: creator ? '/studio/profile' : '/creators/shop-profile', label: 'ea.d.meanwhile' as const }
    : { href: creator ? '/studio' : '/creators/work?tab=products', label: creator ? ('ea.c.meanwhile' as const) : ('ea.meanwhile' as const) };

  return (
    <>
      {inline ? null : <PageHeader title={t(title)} subtitle={t(promise)} />}
      <div className={inline ? 'earlyaccess' : 'content earlyaccess'} data-testid={`early-access-${feature}`}>
        <section className="card card__body earlyaccess__status">
          <div className="earlyaccess__head">
            <h2 className="card__title">{t(deals ? 'ea.d.title' : 'ea.title')}</h2>
            <span className="statuschip statuschip--soon">{t('ea.state.early')}</span>
          </div>
          <p className="card__hint">{t(inline ? promise : 'ea.body')}</p>
          <div className="chiprow">
            {creator ? null : <span className="statuschip">{t(status)}</span>}
            {deals ? chip('nav.creatorDeals', 'deals') : chip('nav.creatorCampaigns', 'campaigns')}
            {deals ? null : chip('ea.paidHires', 'direct_hire')}
          </div>
          {error ? <ErrorState error={error} /> : null}
          <div className="earlyaccess__actions">
            {creator ? null : onList ? (
              <p className="notice notice--good" role="status" data-testid="early-access-listed">
                {t('ea.listed')}
              </p>
            ) : (
              <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void ask()} data-testid="early-access-ask">
                {t('ea.ask')}
              </button>
            )}
            <Link href={meanwhile.href} className="btn">
              {t(meanwhile.label)}
            </Link>
          </div>
        </section>

        <h2 className="earlyaccess__h2">{t(deals ? 'ea.d.howTitle' : creator ? 'ea.c.howTitle' : 'ea.howTitle')}</h2>
        <ol className="earlyaccess__steps">
          {steps.map((step, index) => (
            <li key={step} className="card card__body">
              <span className="earlyaccess__num" aria-hidden="true">
                {inDigits(index + 1, locale)}
              </span>
              <b>{t(`${step}.title` as StringKey)}</b>
              <span className="card__hint">{t(`${step}.body` as StringKey)}</span>
            </li>
          ))}
        </ol>

        {deals ? null : (
        <section className="card card__body">
          <h2 className="card__title">{t('ea.workTitle')}</h2>
          <div className="chiprow">
            {(['ea.work1', 'ea.work2', 'ea.work3', 'ea.work4', 'ea.work5'] as const).map((work) => (
              <span key={work} className="statuschip">
                {t(work)}
              </span>
            ))}
          </div>
          <p className="card__hint">{t('ea.direct')}</p>
        </section>
        )}
      </div>
    </>
  );
}
