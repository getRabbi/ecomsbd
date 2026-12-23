'use client';

import { useState } from 'react';

import { Problem, problem, useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import { PageHead, ShopLink } from '@/components/admin/parts';
import { LogoLoader } from '@/components/Loader';
import { flagText, LINK_TEXT, taka, when, type PromotionUse } from '@/lib/admin-promos';

/** Fees program P5: the uses that look like one person paying themselves. The deal already
 * went on at the normal fee; Clear pays the discount back, Keep charged leaves it. */
export default function ReviewPage() {
  const { data, error, reload } = useAdminData<{ items: PromotionUse[] }>('/promotions/review');
  return (
    <>
      <PageHead title="Held discounts" hint="They look like one person paying themselves. These deals went on at the normal fee. Clear pays the discount back to the shop. Keep charged frees the money for others.">
        <button type="button" className="btn btn--ghost" onClick={reload}>
          Refresh
        </button>
      </PageHead>
      <Problem text={error} />
      {!data ? (
        error ? null : <LogoLoader label="Loading…" />
      ) : data.items.length === 0 ? (
        <p className="admin__empty" data-testid="review-empty">
          Nothing waits for you.
        </p>
      ) : (
        data.items.map((row) => <Held key={row.id} row={row} onDone={reload} />)
      )}
    </>
  );
}

function Held({ row, onDone }: { row: PromotionUse; onDone: () => void }) {
  const admin = useAdmin();
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const links = useAdminData<{ links: string[] }>(`/promotions/review/${row.id}/links`);
  const canWrite = admin.can('admin.promo_write');

  async function decide(decision: 'clear' | 'reject') {
    setBusy(true);
    setFailed(null);
    try {
      await admin.call(`/promotions/review/${row.id}/${decision}`, { method: 'POST', body: { reason } });
      onDone();
    } catch (caught) {
      setFailed(problem(caught));
      setBusy(false);
    }
  }
  return (
    <section className="card card__body" data-testid="review-row">
      <div className="admin__head">
        <h2>
          <ShopLink id={row.tenant_id} name={row.shop_name} /> with {row.creator_name ?? 'no creator'}
        </h2>
        <span className="card__hint">
          {row.deal_type.toLowerCase()} · {when(row.created_at)} · up to {taka(row.reserved_paisa)}
        </span>
      </div>
      <ul>
        {flagText(row.flags).map((line) => (
          <li key={line}>{line}</li>
        ))}
        <li>
          {links.data
            ? links.data.links.length === 0
              ? 'The shop and the creator share nothing we can see now'
              : `The shop and the creator share: ${links.data.links.map((name) => LINK_TEXT[name] ?? name.toLowerCase()).join(', ')}`
            : (links.error ?? 'Checking what they share…')}
        </li>
      </ul>
      {canWrite ? (
        <div className="admin__row">
          <input className="input" style={{ flex: 1, minWidth: 260 }} placeholder="Reason (audited)" aria-label="Reason" value={reason} maxLength={300} onChange={(event) => setReason(event.target.value)} />
          <button type="button" className="btn btn--primary" disabled={busy || reason.trim().length < 3} onClick={() => void decide('clear')} data-testid="review-clear">
            Clear
          </button>
          <button type="button" className="btn btn--ghost" disabled={busy || reason.trim().length < 3} onClick={() => void decide('reject')} data-testid="review-reject">
            Keep charged
          </button>
        </div>
      ) : null}
      <Problem text={failed} />
    </section>
  );
}
