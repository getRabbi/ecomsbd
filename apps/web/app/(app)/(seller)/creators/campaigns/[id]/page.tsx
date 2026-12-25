'use client';

import { useRouter } from 'next/navigation';
import { use, useState } from 'react';

import { CampaignResults } from '@/components/hire/CampaignResults';
import { SwarmSlots } from '@/components/hire/Growth';
import { HiringNotice } from '@/components/hire/HiringNotice';
import { PredictionLine, RecommendedCreators, TeamSuggestion, ValueLine } from '@/components/hire/Intel';
import { TermsFields, type TermsDraft } from '@/components/hire/TermsFields';
import { RatingBadge } from '@/components/market/TrustViews';
import { PageHeader } from '@/components/shell';
import { Card, Chip, Drawer, EmptyState, ErrorState, LoadingBlock, Row } from '@/components/ui';
import { api } from '@/lib/api';
import { dateLine, formatName, platformName, termsLine } from '@/lib/channel';
import { buildTerms, splitList } from '@/lib/hire';
import { BID_SORTS, type BidSort } from '@/lib/hire-intel';
import {
  bidActions, commissionOnly, OPEN_BIDS, type BidAction, type BidView, type CampaignView, type HireView,
  type HiringState, type QuoteView,
} from '@/lib/hire-work';
import type { StringKey } from '@/lib/i18n';
import { withLoader } from '@/lib/logo-loader';
import { money } from '@/lib/network';
import { useSession } from '@/lib/session';
import { HireFee } from '@/components/fees/HireFee';
import { useApi } from '@/lib/useApi';
import { useShellParam } from '@/lib/use-shell-param';

/** V6 WP-H2.5: one campaign and its sealed bids (spec §7 "Bids screen"); its results (WP-H3.5). */
export default function HireCampaignPage({ params }: { params: Promise<{ id: string }> }) {
  const id = useShellParam(use(params).id, '/creators/campaigns');
  return id ? <HireCampaign key={id} id={id} /> : null;
}

function HireCampaign({ id }: { id: string }) {
  const { t, locale } = useSession();
  const router = useRouter();
  const campaign = useApi<CampaignView>(`/hire/campaigns/${id}`);
  const [sort, setSort] = useState<BidSort>('value');
  const bids = useApi<{ items: BidView[] }>(`/hire/campaigns/${id}/bids`, { sort });
  const listings = useApi<{ items: { id: string; title_en: string }[] }>('/market/listings');
  const live = ['DRAFT', 'PENDING_REVIEW', 'OPEN', 'REVIEWING', 'RUNNING'].includes(campaign.data?.state ?? '');
  const free = commissionOnly((campaign.data?.brief?.pricing_models as unknown[] | undefined) ?? []);
  const hiring = useApi<HiringState>(live && !free ? '/hire/campaigns/hiring' : null).data;
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [handles, setHandles] = useState('');
  const [invited, setInvited] = useState<{ sent: unknown[]; skipped: { handle: string; reason: string }[] } | null>(null);
  const [counterFor, setCounterFor] = useState<BidView | null>(null);
  const [counter, setCounter] = useState<TermsDraft>({ model: 'FLAT', amounts: {} });
  const [message, setMessage] = useState('');
  const [hireFor, setHireFor] = useState<BidView | null>(null);
  const [quote, setQuote] = useState<QuoteView | null>(null);
  const [consent, setConsent] = useState(false);
  const [advance, setAdvance] = useState('50');
  const [listingId, setListingId] = useState('');

  async function run<T>(work: () => Promise<T>): Promise<T | undefined> {
    setBusy(true);
    setError(null);
    try {
      const result = await work();
      campaign.reload();
      bids.reload();
      return result;
    } catch (caught) {
      setError(caught);
      return undefined;
    } finally {
      setBusy(false);
    }
  }

  async function act(bid: BidView, action: BidAction) {
    const path = `/hire/bids/${bid.id}`;
    if (action === 'shortlist' || action === 'unshortlist') {
      await run(() => api.post(`${path}/shortlist`, undefined, { on: action === 'shortlist' }));
    } else if (action === 'decline') {
      await run(() => api.post(`${path}/decline`, {}));
    } else if (action === 'counter') {
      setCounter({ model: bid.terms.model, amounts: {} });
      setCounterFor(bid);
    } else {
      setConsent(false);
      setQuote(null);
      setHireFor(bid);
      const priced = await run(() => withLoader(api.get<QuoteView>(`${path}/quote`)));
      if (priced) setQuote(priced);
    }
  }

  /** A code or a proved phone changed the price: the open sheet keeps its place. */
  async function priceAgain() {
    if (!hireFor) return;
    const priced = await run(() => api.get<QuoteView>(`/hire/bids/${hireFor.id}/quote`));
    if (priced) setQuote(priced);
  }

  async function sendCounter() {
    const terms = counterFor ? buildTerms(counter.model, counter.amounts, null) : null;
    if (!counterFor || !terms) return;
    await run(() => api.post(`/hire/bids/${counterFor.id}/counter`, { terms, message: message || null }));
    setCounterFor(null);
  }

  async function hire() {
    if (!hireFor) return;
    const made = await run(() =>
      api.post<HireView>(`/hire/bids/${hireFor.id}/accept`, {
        accept_unprotected: consent,
        advance_bps: Math.min(5000, Math.max(0, Math.round(Number(advance) * 100) || 0)),
        listing_id: listingId || null,
      }),
    );
    if (made) router.push(`/creators/hires/${made.id}`);
  }

  async function lifecycle(step: 'publish' | 'close' | 'cancel') {
    await run(() => api.post(`/hire/campaigns/${id}/${step}`));
  }

  async function invite() {
    const sent = await run(() =>
      api.post<{ sent: unknown[]; skipped: { handle: string; reason: string }[] }>(`/hire/campaigns/${id}/invites`, {
        handles: splitList(handles),
      }),
    );
    if (sent) setInvited(sent);
  }

  if (campaign.error) return <ErrorState error={campaign.error} onRetry={campaign.reload} />;
  const c = campaign.data;
  const commission = hireFor && ['CPA', 'HYBRID'].includes(hireFor.terms.model);
  return (
    <>
      <PageHeader
        title={c?.title ?? t('hire.w.campaigns')}
        subtitle={c ? t('hire.w.bidsUntil', { date: dateLine(c.apply_until, locale) }) : undefined}
        actions={
          c ? (
            <div className="toolbar">
              <Chip label={t(`hire.w.state.${c.state}` as StringKey)} tone={c.accepting ? 'good' : 'neutral'} />
              {c.state === 'DRAFT' ? (
                <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void lifecycle('publish')}>
                  {t('hire.w.publish')}
                </button>
              ) : null}
              {['OPEN', 'REVIEWING', 'RUNNING'].includes(c.state) ? (
                <button type="button" className="btn" disabled={busy} onClick={() => void lifecycle('close')}>
                  {t('hire.w.close')}
                </button>
              ) : null}
              {!['CLOSED', 'CANCELLED'].includes(c.state) ? (
                <button type="button" className="btn" disabled={busy} onClick={() => void lifecycle('cancel')}>
                  {t('hire.w.cancel')}
                </button>
              ) : null}
            </div>
          ) : null
        }
      />
      <div className="content">
        {error ? <ErrorState error={error} /> : null}
        {live && !free ? <HiringNotice hiring={hiring} /> : null}
        {c?.accepting ? (
          <Card title={t('hire.w.invite')}>
            <label className="field">
              <span className="field__label">{t('hire.w.inviteHandles')}</span>
              <textarea rows={3} value={handles} onChange={(e) => setHandles(e.target.value)} />
            </label>
            <button type="button" className="btn" disabled={busy || !handles.trim()} onClick={() => void invite()}>
              {t('hire.w.inviteSend')}
            </button>
            {invited ? (
              <p className="muted">
                {t('hire.w.invited', { n: invited.sent.length })}
                {invited.skipped.length
                  ? ` · ${t('hire.w.skipped', { list: invited.skipped.map((s) => `@${s.handle}`).join(', ') })}`
                  : ''}
              </p>
            ) : null}
          </Card>
        ) : null}
        {c?.pricing_mode === 'SWARM' && ['DRAFT', 'OPEN'].includes(c.state) ? (
          <TeamSuggestion campaignId={id} canInvite={c.accepting} />
        ) : null}
        {c && ['DRAFT', 'OPEN'].includes(c.state) ? <RecommendedCreators campaignId={id} /> : null}
        {!bids.data && !bids.error ? <LoadingBlock rows={3} columns={4} /> : null}
        {bids.data && bids.data.items.length === 0 ? (
          <Card>
            <EmptyState title={t('hire.w.noBids')} />
          </Card>
        ) : null}
        {bids.data && bids.data.items.length > 1 ? (
          <>
            {c && c.pricing_mode !== 'SWARM' ? <TeamSuggestion campaignId={id} canInvite={false} /> : null}
            <label className="field">
              <span className="field__label">{t('hire.i.sort')}</span>
              <select value={sort} onChange={(e) => setSort(e.target.value as BidSort)}>
                {BID_SORTS.map((s) => <option key={s} value={s}>{t(`hire.i.sort.${s}` as StringKey)}</option>)}
              </select>
            </label>
          </>
        ) : null}
        {bids.data?.items.map((bid) => (
          <Card
            key={bid.id}
            title={bid.creator?.display_name ?? `@${bid.creator?.handle ?? ''}`}
            hint={bid.creator?.handle ? `@${bid.creator.handle}` : undefined}
            actions={<Chip label={t(`hire.w.bidState.${bid.state}` as StringKey)} />}
          >
            <RatingBadge rating_avg={bid.creator?.rating_avg} reviews={bid.creator?.reviews} />
            <Row label={t('hire.rc.format')} value={`${formatName(bid.format, locale)}${bid.platform ? ` · ${platformName(bid.platform)}` : ''}`} />
            <Row label={t('hire.rc.model')} value={termsLine(bid.terms, locale)} />
            <Row label={t('hire.w.quote')} value={money(bid.funding_paisa, locale)} />
            {bid.prediction ? (
              <PredictionLine prediction={bid.prediction} />
            ) : (
              <Row
                label={t('hire.ex.views')}
                value={
                  bid.creator?.median_views != null
                    ? `${bid.creator.median_views} · ${t(bid.creator.verified ? 'hire.w.verified' : 'hire.w.unverified')}`
                    : t('hire.w.prediction')
                }
              />
            )}
            {OPEN_BIDS.includes(bid.state) ? <ValueLine value={bid.value} /> : null}
            <Row label={t('hire.w.delivery', { date: dateLine(bid.delivery_date, locale) })} value={t('hire.w.revisions', { n: bid.revisions })} />
            {bid.agreed_at ? <Chip label={t('hire.w.agreed')} tone="good" /> : null}
            <p>{bid.pitch}</p>
            {bid.samples.map((url) => (
              <p key={url} className="muted">{url}</p>
            ))}
            <div className="toolbar">
              {bidActions(bid).map((action) => (
                <button
                  key={action}
                  type="button"
                  className={action === 'hire' ? 'btn btn--primary' : 'btn'}
                  disabled={busy}
                  onClick={() => void act(bid, action)}
                >
                  {t(`hire.w.action.${action}` as StringKey)}
                </button>
              ))}
            </div>
          </Card>
        ))}
      </div>

      {counterFor ? (
        <Drawer title={t('hire.w.action.counter')} onClose={() => setCounterFor(null)}>
          <TermsFields models={[counterFor.terms.model]} value={counter} onChange={setCounter} />
          <label className="field">
            <span className="field__label">{t('hire.w.counterMessage')}</span>
            <input value={message} maxLength={500} onChange={(e) => setMessage(e.target.value)} />
          </label>
          <button
            type="button"
            className="btn btn--primary"
            disabled={busy || !buildTerms(counter.model, counter.amounts, null)}
            onClick={() => void sendCounter()}
          >
            {t('hire.w.send')}
          </button>
        </Drawer>
      ) : null}

      {hireFor ? (
        <Drawer title={t('hire.w.action.hire')} onClose={() => setHireFor(null)}>
          {quote ? (
            <>
              <HireFee quote={quote} onChanged={() => void priceAgain()} />
              {quote.problem ? (
                <p className="notice notice--bad">{t(`hire.w.problem.${quote.problem}` as StringKey)}</p>
              ) : null}
              {quote.protection ? (
                <p className={quote.protection === 'DIRECT_UNPROTECTED' ? 'notice notice--warn' : 'muted'}>
                  {t(`hire.w.protection.${quote.protection}` as StringKey)}
                </p>
              ) : null}
              {quote.protection === 'DIRECT_UNPROTECTED' ? (
                <>
                  <label className="field">
                    <span className="field__label">{t('hire.w.advance')}</span>
                    <input inputMode="numeric" value={advance} onChange={(e) => setAdvance(e.target.value)} />
                  </label>
                  <label className="choice">
                    <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />{' '}
                    {t('hire.w.unprotectedOk')}
                  </label>
                </>
              ) : null}
              {commission ? (
                <label className="field">
                  <span className="field__label">{t('hire.model.CPA')}</span>
                  <select value={listingId} onChange={(e) => setListingId(e.target.value)}>
                    <option value="" />
                    {(listings.data?.items ?? []).map((l) => <option key={l.id} value={l.id}>{l.title_en}</option>)}
                  </select>
                </label>
              ) : null}
              <button
                type="button"
                className="btn btn--primary"
                disabled={
                  busy ||
                  quote.problem !== null ||
                  (quote.protection === 'DIRECT_UNPROTECTED' && !consent) ||
                  Boolean(commission && !listingId)
                }
                onClick={() => void hire()}
              >
                {t('hire.w.confirmHire')}
              </button>
            </>
          ) : (
            <LoadingBlock rows={3} columns={2} />
          )}
        </Drawer>
      ) : null}
      {campaign.data?.swarm && campaign.data.state !== 'DRAFT' ? <SwarmSlots campaignId={id} swarm={campaign.data.swarm} /> : null}
      {campaign.data && campaign.data.state !== 'DRAFT' ? <CampaignResults campaignId={id} /> : null}
    </>
  );
}
