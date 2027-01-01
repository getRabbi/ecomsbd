'use client';

import { useState, type FormEvent } from 'react';

import { DisputesView } from '@/components/market/MoneyViews';
import { ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import type { ClaimView, ContractView } from '@/lib/market-deals';
import { useApi } from '@/lib/useApi';

import { Panel, Pill, useSums } from './parts';

const TONE = { PENDING: 'wait', APPROVED: 'good', DECLINED: 'bad' } as const;

/** Orders the creator brought that were not counted, and the disputes; as before, in one tab. */
export function Claims({ disputes, commissionId }: { disputes: boolean | undefined; commissionId: string | null }) {
  const contracts = useApi<{ items: ContractView[] }>('/market/contracts');
  const items = contracts.data?.items ?? [];
  return (
    <div className="sf-block">
      <ClaimForm contracts={items} />
      <DisputesView
        enabled={disputes}
        commissionId={commissionId}
        contracts={items.map((c) => ({ id: c.id, label: `${c.listing.title_en ?? c.id} · ${c.counterpart.name ?? ''}` }))}
      />
    </div>
  );
}

function ClaimForm({ contracts }: { contracts: ContractView[] }) {
  const { t, locale } = useSums();
  const claims = useApi<{ items: ClaimView[] }>('/market/attribution-claims');
  const [form, setForm] = useState({ contract_id: '', order_number: '', note: '' });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const contractId = form.contract_id || contracts[0]?.id;
    if (!contractId || !form.order_number.trim() || busy) return;
    setBusy(true);
    setError(null);
    try {
      await api.post('/market/attribution-claims', { contract_id: contractId, order_number: form.order_number.trim(), note: form.note.trim() || null });
      setForm({ ...form, order_number: '', note: '' });
      claims.reload();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Panel title={t('earn.claim.title')} testId="claim-order">
      <p className="sf-soft">{t('earn.claim.hint')}</p>
      {error ? <ErrorState error={error} /> : null}
      <form className="sf-form" onSubmit={(event) => void submit(event)}>
        <label>
          <span>{t('se.col.product')}</span>
          <select className="select" value={form.contract_id} onChange={(event) => setForm({ ...form, contract_id: event.target.value })}>
            {contracts.map((contract) => (
              <option key={contract.id} value={contract.id}>
                {(locale === 'bn' ? contract.listing.title_bn : null) ?? contract.listing.title_en ?? contract.id} · {contract.counterpart.name ?? ''}
              </option>
            ))}
          </select>
        </label>
        <label>
          <span>{t('earn.claim.number')}</span>
          <input className="input" required maxLength={40} value={form.order_number} onChange={(event) => setForm({ ...form, order_number: event.target.value })} />
        </label>
        <label>
          <span>{t('earn.claim.note')}</span>
          <input className="input" maxLength={500} value={form.note} onChange={(event) => setForm({ ...form, note: event.target.value })} />
        </label>
        <button className="sf-btn sf-btn--main" type="submit" disabled={!contracts.length || busy}>
          {t('earn.claim.send')}
        </button>
      </form>
      {claims.data ? (
        <>
          <h3>{t('se.claims')}</h3>
          {claims.data.items.length ? (
            <ul className="sf-plain">
              {claims.data.items.map((claim) => (
                <li key={claim.id}>
                  <b className="sf-grow">{claim.order_number}</b>
                  {claim.decline_reason ? <span className="sf-soft">{claim.decline_reason}</span> : null}
                  <Pill tone={TONE[claim.state]}>{t(`deal.state.${claim.state}`)}</Pill>
                </li>
              ))}
            </ul>
          ) : (
            <p className="sf-soft">{t('se.claimsNone')}</p>
          )}
        </>
      ) : null}
    </Panel>
  );
}
