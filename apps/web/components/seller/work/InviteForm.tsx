'use client';

import Link from 'next/link';
import { useState, type FormEvent } from 'react';

import { Panel, useSums, useTitle } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import type { ListingView } from '@/lib/market';
import { percentOffer, percentProblem } from '@/lib/market-deals';
import { useApi } from '@/lib/useApi';

/** Ask a creator by their handle to sell a product, if the shop wants with a rate of their own. */
export function InviteForm({ onSent }: { onSent: () => void }) {
  const { t, locale } = useSums();
  const titleOf = useTitle();
  const listings = useApi<{ items: ListingView[] }>('/market/listings', { status: 'ACTIVE' });
  // "Invite" on a creator's page lands here with `?invite=<handle>`.
  const [invite, setInvite] = useState(() => ({
    listing_id: '',
    handle: typeof window === 'undefined' ? '' : (new URLSearchParams(window.location.search).get('invite') ?? '').slice(0, 30),
    rate: '',
    note: '',
  }));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [sent, setSent] = useState<string | null>(null);
  const items = listings.data?.items ?? [];
  const rateWrong = percentProblem(invite.rate, t, locale);

  async function send(event: FormEvent) {
    event.preventDefault();
    const listingId = invite.listing_id || items[0]?.id;
    const handle = invite.handle.trim().replace(/^@/, '');
    // A rate that cannot be read is never sent as "the listing's own terms" (QA-06).
    if (!listingId || !handle || rateWrong) return;
    setBusy(true);
    setError(null);
    setSent(null);
    try {
      await api.post('/market/invites', { listing_id: listingId, handle, terms: invite.rate.trim() ? percentOffer(invite.rate) : null, note: invite.note.trim() || null });
      setSent(handle);
      setInvite({ ...invite, handle: '', rate: '', note: '' });
      onSent();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Panel title={t('s.inv.form')} testId="invite-form">
      <p className="sf-soft">
        {t('s.inv.formHint')}{' '}
        <Link className="sf-link" href="/creators/explore">
          {t('s.inv.find')}
        </Link>
      </p>
      {listings.data && !items.length ? (
        <p>
          {t('s.inv.needProduct')}{' '}
          <Link className="sf-link" href="/creators/deals/new">
            {t('s.work.post')}
          </Link>
        </p>
      ) : (
        <form className="sl-form" onSubmit={(event) => void send(event)}>
          <div className="sf-fields">
            <label className="sf-field">
              <span>{t('s.inv.handle')}</span>
              <input className="sf-input" required maxLength={30} autoCapitalize="none" autoCorrect="off" value={invite.handle} onChange={(event) => setInvite({ ...invite, handle: event.target.value })} />
            </label>
            <label className="sf-field">
              <span>{t('s.offer.product')}</span>
              <select className="sf-input" value={invite.listing_id} onChange={(event) => setInvite({ ...invite, listing_id: event.target.value })}>
                {items.map((item) => (
                  <option key={item.id} value={item.id}>
                    {titleOf(item)}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <details className="sl-moreopts">
            <summary>{t('s.offer.more')}</summary>
            <div className="sf-fields">
              <label className="sf-field">
                <span>{t('s.inv.own')}</span>
                <input
                  className="sf-input"
                  inputMode="decimal"
                  value={invite.rate}
                  aria-invalid={rateWrong ? true : undefined}
                  aria-describedby={rateWrong ? 'invite-rate-problem' : undefined}
                  onChange={(event) => setInvite({ ...invite, rate: event.target.value })}
                />
                <small className="sf-soft">{t('deal.inbox.offerHint')}</small>
              </label>
              <label className="sf-field">
                <span>{t('s.inv.note')}</span>
                <input className="sf-input" maxLength={500} value={invite.note} onChange={(event) => setInvite({ ...invite, note: event.target.value })} />
              </label>
            </div>
          </details>
          {rateWrong ? (
            <p className="sf-bad" role="alert" id="invite-rate-problem">
              {rateWrong}
            </p>
          ) : null}
          {error ? <ErrorState error={error} /> : null}
          {sent ? (
            <p className="notice notice--good" role="status">
              {t('s.inv.done', { handle: `@${sent}` })}
            </p>
          ) : null}
          <div>
            <button className="sf-btn sf-btn--main" type="submit" disabled={busy || !items.length || !invite.handle.trim() || rateWrong !== null}>
              {t('s.inv.send')}
            </button>
          </div>
        </form>
      )}
    </Panel>
  );
}
