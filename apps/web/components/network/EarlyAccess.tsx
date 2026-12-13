'use client';

import Link from 'next/link';
import { useState } from 'react';

import { PageHeader } from '@/components/shell';
import { ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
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

export function EarlyAccess({ feature, title, creator = false }: { feature: NetworkFeature; title: StringKey; creator?: boolean }) {
  const { t } = useSession();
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
  const steps = creator
    ? (['ea.c.step1', 'ea.c.step2', 'ea.c.step3'] as const)
    : (['ea.step1', 'ea.step2', 'ea.step3'] as const);

  return (
    <>
      <PageHeader title={t(title)} subtitle={t(creator ? 'ea.c.promise' : 'ea.promise')} />
      <div className="content earlyaccess" data-testid={`early-access-${feature}`}>
        <section className="card card__body earlyaccess__status">
          <div className="earlyaccess__head">
            <h2 className="card__title">{t('ea.title')}</h2>
            <span className="statuschip statuschip--soon">{t('ea.state.early')}</span>
          </div>
          <p className="card__hint">{t('ea.body')}</p>
          <div className="chiprow">
            {creator ? null : <span className="statuschip">{t(status)}</span>}
            {chip('nav.creatorCampaigns', 'campaigns')}
            {chip('ea.paidHires', 'direct_hire')}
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
            <Link href={creator ? '/studio' : '/creators/deals'} className="btn">
              {t(creator ? 'ea.c.meanwhile' : 'ea.meanwhile')}
            </Link>
          </div>
        </section>

        <h2 className="earlyaccess__h2">{t(creator ? 'ea.c.howTitle' : 'ea.howTitle')}</h2>
        <ol className="earlyaccess__steps">
          {steps.map((step, index) => (
            <li key={step} className="card card__body">
              <span className="earlyaccess__num" aria-hidden="true">
                {index + 1}
              </span>
              <b>{t(`${step}.title` as StringKey)}</b>
              <span className="card__hint">{t(`${step}.body` as StringKey)}</span>
            </li>
          ))}
        </ol>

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
      </div>
    </>
  );
}
