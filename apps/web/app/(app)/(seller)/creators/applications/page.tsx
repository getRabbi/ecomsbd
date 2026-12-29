'use client';

import { useState, type FormEvent } from 'react';

import { RatingBadge } from '@/components/market/TrustViews';
import { DealTabs } from '@/components/network/DealTabs';
import { PageHeader } from '@/components/shell';
import { Card, Chip, EmptyState, ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import type { ListingView } from '@/lib/market';
import {
  percentOffer,
  percentProblem,
  rateLabel,
  type ApplicationView,
  type ClaimView,
  type InviteView,
  type SampleView,
} from '@/lib/market-deals';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';
import { categoryText } from '@/lib/words';

/**
 * Applications, invites and sample requests (V5 §5.4.4): approve or decline in
 * one tap, invite a creator by handle (optionally at a private rate), and send
 * free samples as zero-value orders.
 */
export default function CreatorRequestsPage() {
  const { t, locale } = useSession();
  const applications = useApi<{ items: ApplicationView[] }>('/market/applications', { state: 'PENDING' });
  const invites = useApi<{ items: InviteView[] }>('/market/invites');
  const samples = useApi<{ items: SampleView[] }>('/market/sample-requests');
  const listings = useApi<{ items: ListingView[] }>('/market/listings', { status: 'ACTIVE' });
  const claims = useApi<{ items: ClaimView[] }>('/market/attribution-claims', { state: 'PENDING' });
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<string | null>(null);
  // WP "Two personas": "Invite to deal" on a creator's profile lands here with `?invite=<handle>`.
  const [invite, setInvite] = useState(() => ({
    listing_id: '',
    handle: typeof window === 'undefined' ? '' : (new URLSearchParams(window.location.search).get('invite') ?? '').slice(0, 30),
    rate: '',
    note: '',
  }));

  async function act(path: string, body?: unknown, message?: string) {
    setError(null);
    setNotice(null);
    try {
      const result = await api.post<{ order_number?: string | null }>(path, body);
      if (message && result?.order_number) setNotice(t('deal.seller.sampleOrder', { number: result.order_number }));
      applications.reload();
      invites.reload();
      samples.reload();
      claims.reload();
    } catch (caught) {
      setError(caught);
    }
  }

  const rateWrong = percentProblem(invite.rate, t, locale);

  function send(event: FormEvent) {
    event.preventDefault();
    const listingId = invite.listing_id || listings.data?.items[0]?.id;
    // A rate that cannot be read is never sent as "the listing's own terms" (QA-06).
    if (!listingId || !invite.handle.trim() || rateWrong) return;
    void act('/market/invites', {
      listing_id: listingId,
      handle: invite.handle.trim().replace(/^@/, ''),
      terms: invite.rate.trim() ? percentOffer(invite.rate) : null,
      note: invite.note.trim() || null,
    }).then(() => setInvite({ ...invite, handle: '', rate: '', note: '' }));
  }

  const title = (item: { listing: { title_en?: string; title_bn?: string | null } }) =>
    (locale === 'bn' ? item.listing.title_bn : null) ?? item.listing.title_en ?? '';
  const who = (item: { counterpart: { name?: string; handle?: string | null; level?: number } }) =>
    item.counterpart.handle ? `${item.counterpart.name ?? ''} (@${item.counterpart.handle})` : item.counterpart.name ?? '';

  return (
    <>
      <PageHeader title={t('mkt.deals.title')} subtitle={t('mkt.creatorsSubtitle')} />
      <DealTabs active="requests" />
      <div className="content">
        {error ? <ErrorState error={error} /> : null}
        {notice ? <p className="card__hint">{notice}</p> : null}

        <Card title={t('deal.applications')}>
          {applications.data && applications.data.items.length === 0 ? <EmptyState title={t('deal.seller.applicationsEmpty')} /> : null}
          {(applications.data?.items ?? []).map((item) => (
            <div key={item.id} style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', padding: '6px 0' }}>
              <span style={{ flex: 1, minWidth: 200 }}>
                <strong>{who(item)}</strong> <RatingBadge rating_avg={item.counterpart.rating_avg} reviews={item.counterpart.reviews} /> · {title(item)}
                {item.counterpart.niches?.length ? ` · ${item.counterpart.niches.map((niche) => categoryText(niche, locale)).join(', ')}` : ''}
                {item.note ? <span className="card__hint"> — {item.note}</span> : null}
              </span>
              <button type="button" className="btn btn--primary btn--sm" onClick={() => void act(`/market/applications/${item.id}/approve`)}>
                {t('deal.approve')}
              </button>
              <button type="button" className="btn btn--sm" onClick={() => void act(`/market/applications/${item.id}/decline`, {})}>
                {t('deal.decline')}
              </button>
            </div>
          ))}
        </Card>

        <Card title={t('deal.seller.inviteTitle')}>
          <form onSubmit={send} style={{ display: 'grid', gap: 8, maxWidth: 480 }}>
            <label style={{ display: 'grid', gap: 4 }}>
              <span>{t('deal.seller.inviteDeal')}</span>
              <select className="select" value={invite.listing_id} onChange={(event) => setInvite({ ...invite, listing_id: event.target.value })}>
                {(listings.data?.items ?? []).map((listing) => (
                  <option key={listing.id} value={listing.id}>
                    {(locale === 'bn' ? listing.title_bn : null) ?? listing.title_en}
                  </option>
                ))}
              </select>
            </label>
            <label style={{ display: 'grid', gap: 4 }}>
              <span>{t('deal.seller.inviteHandle')}</span>
              <input className="input" required maxLength={30} value={invite.handle} onChange={(event) => setInvite({ ...invite, handle: event.target.value })} />
            </label>
            <label style={{ display: 'grid', gap: 4 }}>
              <span>{t('deal.seller.inviteRate')}</span>
              <input
                className="input"
                inputMode="decimal"
                value={invite.rate}
                aria-invalid={rateWrong ? true : undefined}
                aria-describedby={rateWrong ? 'invite-rate-problem' : undefined}
                onChange={(event) => setInvite({ ...invite, rate: event.target.value })}
              />
              <span className="card__hint">{t('deal.inbox.offerHint')}</span>
            </label>
            {rateWrong ? (
              <p className="notice notice--warn" role="alert" id="invite-rate-problem">
                {rateWrong}
              </p>
            ) : null}
            <label style={{ display: 'grid', gap: 4 }}>
              <span>{t('deal.seller.inviteNote')}</span>
              <input className="input" maxLength={500} value={invite.note} onChange={(event) => setInvite({ ...invite, note: event.target.value })} />
            </label>
            <div>
              <button className="btn btn--primary" type="submit" disabled={!listings.data?.items.length || !invite.handle.trim() || rateWrong !== null}>
                {t('deal.seller.inviteSend')}
              </button>
            </div>
          </form>
        </Card>

        <Card title={t('deal.invites')}>
          {invites.data && invites.data.items.length === 0 ? <EmptyState title={t('deal.seller.invitesEmpty')} /> : null}
          {(invites.data?.items ?? []).map((item) => (
            <div key={item.id} style={{ display: 'flex', gap: 8, alignItems: 'center', padding: '6px 0' }}>
              <span style={{ flex: 1 }}>
                <strong>{who(item)}</strong> · {title(item)} · {rateLabel(item.terms, locale)}
              </span>
              <Chip label={t(`deal.state.${item.state}`)} tone={item.state === 'ACCEPTED' ? 'good' : 'neutral'} />
              {item.state === 'PENDING' ? (
                <button type="button" className="btn btn--ghost btn--sm" onClick={() => void act(`/market/invites/${item.id}/withdraw`)}>
                  {t('deal.withdraw')}
                </button>
              ) : null}
            </div>
          ))}
        </Card>

        <Card title={t('earn.claims.title')}>
          {claims.data && claims.data.items.length === 0 ? <EmptyState title={t('earn.claims.empty')} /> : null}
          {(claims.data?.items ?? []).map((claim) => (
            <div key={claim.id} style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', padding: '6px 0' }}>
              <span style={{ flex: 1, minWidth: 200 }}>
                <strong>{claim.creator_handle ? `@${claim.creator_handle}` : ''}</strong> · {claim.order_number}
                {claim.note ? <span className="card__hint"> — {claim.note}</span> : null}
              </span>
              <button type="button" className="btn btn--primary btn--sm" onClick={() => void act(`/market/attribution-claims/${claim.id}/decide`, { approve: true })}>
                {t('deal.approve')}
              </button>
              <button type="button" className="btn btn--sm" onClick={() => void act(`/market/attribution-claims/${claim.id}/decide`, { approve: false })}>
                {t('deal.decline')}
              </button>
            </div>
          ))}
        </Card>

        <Card title={t('deal.seller.samples')}>
          {samples.data && samples.data.items.length === 0 ? <EmptyState title={t('deal.seller.samplesEmpty')} /> : null}
          {(samples.data?.items ?? []).map((item) => (
            <div key={item.id} style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', padding: '6px 0' }}>
              <span style={{ flex: 1, minWidth: 200 }}>
                <strong>{who(item)}</strong> · {title(item)} · {item.district}
                {item.order_number ? ` · ${item.order_number}` : ''}
                {item.note ? <span className="card__hint"> — {item.note}</span> : null}
              </span>
              <Chip label={t(`deal.state.${item.state}`)} tone={item.state === 'APPROVED' ? 'good' : 'neutral'} />
              {item.state === 'PENDING' ? (
                <>
                  <button type="button" className="btn btn--primary btn--sm" onClick={() => void act(`/market/sample-requests/${item.id}/approve`, undefined, 'order')}>
                    {t('deal.seller.sendSample')}
                  </button>
                  <button type="button" className="btn btn--sm" onClick={() => void act(`/market/sample-requests/${item.id}/decline`, {})}>
                    {t('deal.decline')}
                  </button>
                </>
              ) : null}
            </div>
          ))}
        </Card>
      </div>
    </>
  );
}
