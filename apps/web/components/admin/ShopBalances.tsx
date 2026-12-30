'use client';

import { useState } from 'react';

import { Field, Problem, problem, useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import { Chip, List, Loaded, Panel, ShopLink } from '@/components/admin/parts';
import { PLAN_NAMES, taka, takaToPaisa, when } from '@/lib/admin-promos';

type Shop = {
  tenant_id: string;
  shop_name: string;
  closing: boolean;
  balance_paisa: number;
  auto_renew: boolean;
  auto_plan_code: string | null;
  auto_months: number | null;
  auto_price_paisa: number | null;
};
type Entry = { id: string; kind: string; amount_paisa: number; balance_after_paisa: number; note: string | null; made_by: string | null; created_at: string };

const KINDS: Record<string, string> = {
  TOP_UP: 'Money added',
  RENEWAL: 'Plan renewed',
  PAID_BACK: 'Paid back',
  CORRECTION: 'Corrected',
  TOP_UP_REFUNDED: 'Refunded in EPS',
};

const renews = (shop: Shop): string =>
  shop.auto_renew ? `${(PLAN_NAMES as Record<string, string>)[shop.auto_plan_code ?? ''] ?? shop.auto_plan_code}, ${shop.auto_months === 12 ? 'yearly' : 'monthly'}, up to ${taka(shop.auto_price_paisa ?? 0)}` : 'No';

export function ShopBalances() {
  // The largest 200, closing shops first; paging can come when there are more.
  const list = useAdminData<{ held_paisa: number; shops: Shop[] }>('/balances?limit=200');
  const [open, setOpen] = useState<string | null>(null);
  return (
    <>
      <Panel title="Money held for shops" hint="A shop that is closing stands first: send its money back.">
        <Loaded from={list}>
          {({ held_paisa, shops }) => (
            <>
              <p data-testid="balances-held">
                Together: <strong>{taka(held_paisa)}</strong>
              </p>
              <List
                rows={shops}
                rowKey={(row) => row.tenant_id}
                empty="No shop has money in its balance."
                testId="balances"
                columns={[
                  {
                    head: 'Shop',
                    wide: true,
                    cell: (row) => (
                      <>
                        <ShopLink id={row.tenant_id} name={row.shop_name} />
                        {row.closing ? <Chip tone="bad">Closing: pay it back</Chip> : null}
                      </>
                    ),
                  },
                  { head: 'Balance', num: true, cell: (row) => <strong>{taka(row.balance_paisa)}</strong> },
                  { head: 'Renews by itself', wide: true, cell: renews },
                  {
                    head: '',
                    cell: (row) => (
                      <button type="button" className="btn btn--sm" aria-expanded={open === row.tenant_id} onClick={() => setOpen(open === row.tenant_id ? null : row.tenant_id)} data-testid="balance-open">
                        {open === row.tenant_id ? 'Hide' : 'Open'}
                      </button>
                    ),
                  },
                ]}
              />
            </>
          )}
        </Loaded>
      </Panel>
      {open ? <One key={open} shop={open} onChanged={list.reload} /> : null}
    </>
  );
}

function One({ shop, onChanged }: { shop: string; onChanged: () => void }) {
  const admin = useAdmin();
  const detail = useAdminData<{ shop: Shop; entries: Entry[] }>(`/balances/${shop}`);
  return (
    <Loaded from={detail}>
      {(data) => (
        <Panel title={`${data.shop.shop_name}: what went in and out`} testId="balance-one">
          <List
            rows={data.entries}
            rowKey={(row) => row.id}
            empty="Nothing yet."
            columns={[
              { head: 'When', cell: (row) => when(row.created_at) },
              { head: 'What', cell: (row) => KINDS[row.kind] ?? row.kind.toLowerCase() },
              { head: 'Amount', num: true, cell: (row) => <strong>{`${row.amount_paisa < 0 ? '−' : '+'}${taka(Math.abs(row.amount_paisa))}`}</strong> },
              { head: 'Balance after', num: true, cell: (row) => taka(row.balance_after_paisa) },
              { head: 'Note', wide: true, cell: (row) => [row.note, row.made_by].filter(Boolean).join(' · ') || '—' },
            ]}
          />
          {!admin.can('admin.billing_grant') ? (
            <span className="card__hint">Only a super admin writes money down.</span>
          ) : data.shop.balance_paisa > 0 ? (
            <TakeOut
              shop={data.shop}
              onDone={() => {
                detail.reload();
                onChanged();
              }}
            />
          ) : null}
        </Panel>
      )}
    </Loaded>
  );
}

/** Writing down money that has already left our wallet, or a top-up that was a mistake. */
function TakeOut({ shop, onDone }: { shop: Shop; onDone: () => void }) {
  const admin = useAdmin();
  const [kind, setKind] = useState<'PAID_BACK' | 'CORRECTION'>('PAID_BACK');
  const [form, setForm] = useState({ amount: '', reference: '', note: '' });
  const [seen, setSeen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const paisa = takaToPaisa(form.amount);
  const fits = paisa !== null && paisa > 0 && paisa <= shop.balance_paisa;
  const ready = seen && fits && form.reference.trim().length >= 4 && form.note.trim().length >= 3;

  async function save() {
    setBusy(true);
    setFailed(null);
    try {
      await admin.call(`/balances/${shop.tenant_id}/take-out`, {
        method: 'POST',
        body: { kind, amount_paisa: paisa, reference: form.reference.trim(), note: form.note.trim(), confirmed: true },
      });
      setForm({ amount: '', reference: '', note: '' });
      setSeen(false);
      onDone();
    } catch (caught) {
      setFailed(problem(caught));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="admin__ask">
      <h3>Take money out</h3>
      <p className="admin__effect">This sends no money. Send it to the shop first by bKash, Nagad or bank, then write it down here. The shop sees the amount, not your note. A top-up made on the EPS page is refunded in EPS instead: Online (EPS).</p>
      <Field label="Why">
        <select className="input" value={kind} onChange={(event) => setKind(event.target.value as typeof kind)} data-testid="balance-kind">
          <option value="PAID_BACK">I sent it back to the shop</option>
          <option value="CORRECTION">It was added by mistake</option>
        </select>
      </Field>
      <Field label="Amount in taka" hint={`At most ${taka(shop.balance_paisa)}`}>
        <input className="input" inputMode="decimal" autoComplete="off" value={form.amount} aria-invalid={form.amount !== '' && !fits} onChange={(event) => setForm({ ...form, amount: event.target.value })} data-testid="balance-out-amount" />
      </Field>
      <Field label={kind === 'PAID_BACK' ? 'TrxID of the money you sent' : 'TrxID of the wrong top-up'}>
        <input className="input" autoComplete="off" maxLength={80} value={form.reference} onChange={(event) => setForm({ ...form, reference: event.target.value })} data-testid="balance-out-reference" />
      </Field>
      <Field label="Note, 3 letters or more (audited)">
        <input className="input" autoComplete="off" maxLength={300} value={form.note} onChange={(event) => setForm({ ...form, note: event.target.value })} data-testid="balance-out-note" />
      </Field>
      <label className="choice">
        <input type="checkbox" checked={seen} onChange={(event) => setSeen(event.target.checked)} data-testid="balance-out-seen" /> {kind === 'PAID_BACK' ? 'The money has left our wallet' : 'I looked this top-up up and it was a mistake'}
      </label>
      <button type="button" className="btn btn--primary btn--sm" disabled={busy || !ready} onClick={() => void save()} data-testid="balance-out-save">
        Write it down
      </button>
      <Problem text={failed} />
    </div>
  );
}
