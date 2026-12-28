'use client';

import { useRouter, useSearchParams } from 'next/navigation';
import { Suspense, useEffect, useState } from 'react';

import { PageHeader } from '@/components/shell';
import { Card, ErrorState, LoadingBlock, Row } from '@/components/ui';
import { api } from '@/lib/api';
import { formatName, platformName, termsLine, type ChannelProfile } from '@/lib/channel';
import { addDays, dhakaToday, type HireView, type QuoteView } from '@/lib/hire-work';
import type { StringKey } from '@/lib/i18n';
import { money } from '@/lib/network';
import { useSession } from '@/lib/session';
import { HireFee } from '@/components/fees/HireFee';
import { useApi } from '@/lib/useApi';

/** V6 WP-H2.5: "Hire now" from a creator's rate card (`ecomsbd.com/@handle` links here). */
export default function DirectHirePage() {
  return (
    <Suspense fallback={null}>
      <DirectHire />
    </Suspense>
  );
}

function DirectHire() {
  const { t, locale } = useSession();
  const router = useRouter();
  const query = useSearchParams();
  const handle = query.get('handle') ?? '';
  const profile = useApi<{ display_name?: string; channel: ChannelProfile | null }>(
    // WP "Two personas": packages are for signed-in shops (the public page shows "from" only).
    handle ? `/network/creators/${encodeURIComponent(handle)}` : null,
  );
  const packages = profile.data?.channel?.rate_card?.packages ?? [];
  const [picked, setPackageId] = useState(query.get('package') ?? '');
  const [rush, setRush] = useState(query.get('rush') === '1');
  const [instructions, setInstructions] = useState('');
  const [dueChoice, setDraftDue] = useState('');
  const [quote, setQuote] = useState<QuoteView | null>(null);
  const [consent, setConsent] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  /** Counts up when a code or a proved phone changes the price. */
  const [again, setAgain] = useState(0);
  const packageId = picked || packages[0]?.id || '';
  const chosen = packages.find((p) => p.id === packageId);
  const days = chosen ? (rush && chosen.extras.rush_days ? chosen.extras.rush_days : chosen.delivery_days) : null;
  const draftDue = dueChoice || (days ? addDays(dhakaToday(), days) : '');

  useEffect(() => {
    if (!handle || !packageId) return;
    let live = true;
    api
      .post<QuoteView>('/hires/quote', { creator_handle: handle, package_id: packageId, rush })
      .then((q) => live && setQuote(q))
      .catch((caught: unknown) => live && setError(caught));
    return () => {
      live = false;
    };
  }, [handle, packageId, rush, again]);

  async function offer() {
    setBusy(true);
    setError(null);
    try {
      const made = await api.post<HireView>('/hires', {
        creator_handle: handle,
        package_id: packageId,
        rush,
        instructions,
        draft_due: draftDue || null,
        accept_unprotected: consent,
      });
      router.push(`/creators/hires/${made.id}`);
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader title={t('hire.w.action.hire')} subtitle={profile.data?.display_name ?? (handle ? `@${handle}` : '')} />
      <div className="content">
        {error ? <ErrorState error={error} /> : null}
        {profile.error ? <ErrorState error={profile.error} onRetry={profile.reload} /> : null}
        {!profile.data && !profile.error ? <LoadingBlock rows={3} columns={2} /> : null}
        {packages.length ? (
          <Card title={t('hire.ex.packages')}>
            {packages.map((p) => (
              <label key={p.id} className="choice">
                <input type="radio" checked={p.id === packageId} onChange={() => setPackageId(p.id)} />{' '}
                {p.title ?? formatName(p.format, locale)}
                {p.platform ? ` · ${platformName(p.platform)}` : ''} · {termsLine(p.terms, locale)}
              </label>
            ))}
            {chosen?.extras.rush_days ? (
              <label className="choice">
                <input type="checkbox" checked={rush} onChange={(e) => setRush(e.target.checked)} />{' '}
                {t('hire.w.rush')}
              </label>
            ) : null}
          </Card>
        ) : null}
        <Card>
          <label className="field">
            <span className="field__label">{t('hire.w.instructions')}</span>
            <textarea rows={4} maxLength={2000} value={instructions} onChange={(e) => setInstructions(e.target.value)} />
          </label>
          <label className="field">
            <span className="field__label">{t('hire.w.draftDue')}</span>
            <input type="date" value={draftDue} min={addDays(dhakaToday(), 1)} onChange={(e) => setDraftDue(e.target.value)} />
          </label>
          {quote ? (
            <>
              <HireFee quote={quote} onChanged={() => setAgain((n) => n + 1)} />
              {quote.problem ? (
                <p className="notice notice--bad">{t(`hire.w.problem.${quote.problem}` as StringKey)}</p>
              ) : null}
              {quote.protection ? (
                <p className={quote.protection === 'DIRECT_UNPROTECTED' ? 'notice notice--warn' : 'muted'}>
                  {t(`hire.w.protection.${quote.protection}` as StringKey)}
                </p>
              ) : null}
              {quote.protection === 'DIRECT_UNPROTECTED' ? (
                <label className="choice">
                  <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />{' '}
                  {t('hire.w.unprotectedOk')}
                </label>
              ) : null}
            </>
          ) : null}
          <button
            type="button"
            className="btn btn--primary"
            disabled={
              busy || !quote || quote.problem !== null || (quote.protection === 'DIRECT_UNPROTECTED' && !consent)
            }
            onClick={() => void offer()}
          >
            {t('hire.w.confirmHire')}
          </button>
        </Card>
      </div>
    </>
  );
}
