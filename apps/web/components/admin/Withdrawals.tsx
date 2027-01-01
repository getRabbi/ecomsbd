'use client';

import { useState } from 'react';

import { Problem, problem, save, useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import { Chip, List, Loaded, PageHead, Pager, Panel, ShopLink, Tabs, usePages } from '@/components/admin/parts';
import { ReasonAction } from '@/components/admin/ReasonAction';
import { age } from '@/lib/admin-menu';
import { taka, takaToPaisa, when } from '@/lib/admin-promos';
import { checksOf, fullNumber, type StaffWithdrawal, type WithdrawalDesk } from '@/lib/admin-withdrawals';

/**
 * Creators' withdrawals, sent by hand. Nothing here sends money: a person sends it from the
 * operator's own account and writes the TrxID down here, or sends the request back.
 */

type Tab = 'waiting' | 'done';
const TABS: Record<Tab, string> = { waiting: 'Waiting', done: 'Finished' };

export function Withdrawals() {
  const admin = useAdmin();
  const [tab, setTab] = useState<Tab>('waiting');
  const [failed, setFailed] = useState<string | null>(null);
  const desk = useAdminData<WithdrawalDesk>('/withdrawals/summary');
  const list = usePages<StaffWithdrawal>(`/withdrawals?done=${tab === 'done'}`);
  const canSend = desk.data?.can_send ?? false;

  const post = async (path: string, body: Record<string, unknown> = {}) => {
    await admin.call(`/withdrawals${path}`, { method: 'POST', body });
    desk.reload();
    list.reload();
  };
  const download = async () => {
    setFailed(null);
    try {
      const file = await admin.call<Blob>('/withdrawals/export', { method: 'POST', body: {}, as: 'blob' });
      save('withdrawals.csv', await file.text());
    } catch (caught) {
      setFailed(problem(caught));
    }
  };

  return (
    <>
      <PageHead title="Withdrawals to send" hint="Money is sent by hand, then marked here with its TrxID.">
        {canSend && desk.data ? (
          <div className="admin__row">
            <button type="button" className="btn btn--sm" disabled={desk.data.waiting === 0} onClick={() => void download()} data-testid="withdrawals-export">
              Download list for the bank
            </button>
            <ReasonAction
              key={String(desk.data.paused)}
              label={desk.data.paused ? 'Let withdrawals in again' : 'Pause all withdrawals'}
              reasonLabel="Why (audited)"
              least={3}
              warn={desk.data.paused ? 'Creators can ask for their money again at once.' : 'Nobody can ask for a new withdrawal. Those on the list stay and still have to be sent.'}
              testId="withdrawals-pause"
              run={(reason) => post('/pause', { paused: !desk.data!.paused, reason })}
            />
          </div>
        ) : null}
      </PageHead>
      <Problem text={failed} />
      <Loaded from={desk}>{(data) => <Sums desk={data} canSend={canSend} onBalance={(amount_paisa) => post('/balance', { amount_paisa })} />}</Loaded>
      <Panel>
        <Tabs label="Withdrawals to show" value={tab} onChange={setTab} tabs={TABS} testId="withdrawals-tab" />
        <Loaded from={list}>{(rows) => <Rows rows={rows} tab={tab} canSend={canSend} post={post} />}</Loaded>
        <Pager {...list} />
        <p className="card__hint">A failed transfer puts all the money back in the balance, takes no fee and does not start the wait for the next one.</p>
      </Panel>
    </>
  );
}

function Sums({ desk, canSend, onBalance }: { desk: WithdrawalDesk; canSend: boolean; onBalance: (paisa: number) => Promise<void> }) {
  const [now] = useState(() => Date.now());
  return (
    <>
      {desk.paused ? (
        <p className="admin__effect" role="status" data-testid="withdrawals-paused">
          Withdrawals are paused. Creators read that their money is safe in their balance.
        </p>
      ) : null}
      {desk.open ? null : <p className="card__hint">Sending by hand is not switched on, so no new request comes here.</p>}
      <div className="admin__tiles">
        <div className="admin__tile" data-waits={desk.waiting > 0 || undefined}>
          <span className="table__sub">Waiting now</span>
          <strong data-testid="withdrawals-waiting">{desk.waiting}</strong>
          <span className="table__sub">{desk.oldest_at ? `Oldest: ${age(desk.oldest_at, now)}` : 'Nothing waits'}</span>
        </div>
        <div className="admin__tile">
          <span className="table__sub">To send</span>
          <strong>{taka(desk.to_send_paisa)}</strong>
          <span className="table__sub">After fees</span>
        </div>
        <div className="admin__tile">
          <span className="table__sub">Creators&apos; money</span>
          <strong>{taka(desk.owed_paisa)}</strong>
          <span className="table__sub">All balances together, and what waits here</span>
        </div>
        <div className="admin__tile" data-waits={(desk.partner !== null && !desk.partner.covers) || undefined}>
          <span className="table__sub">Our account</span>
          <strong data-testid="withdrawals-partner">{desk.partner ? taka(desk.partner.amount_paisa) : 'Not written down'}</strong>
          {desk.partner ? (
            <span className="table__sub">
              {desk.partner.covers ? 'Covers every balance' : `${taka(desk.owed_paisa - desk.partner.amount_paisa)} too little`}, as of {when(desk.partner.at)}
            </span>
          ) : null}
          {canSend ? (
            <ReasonAction
              label="Write it down"
              reasonLabel="What the account holds now (৳)"
              least={1}
              most={16}
              testId="withdrawals-balance"
              run={(text) => {
                const paisa = takaToPaisa(text);
                if (paisa === null) throw new Error('Write the sum in taka, like 12500 or 12500.50.');
                return onBalance(paisa);
              }}
            />
          ) : null}
        </div>
      </div>
    </>
  );
}

function Rows({ rows, tab, canSend, post }: { rows: StaffWithdrawal[]; tab: Tab; canSend: boolean; post: (path: string, body?: Record<string, unknown>) => Promise<void> }) {
  return (
    <List
      rows={rows}
      rowKey={(row) => row.id}
      empty={tab === 'waiting' ? 'No withdrawal waits.' : 'Nothing was sent yet.'}
      testId="withdrawals"
      columns={[
        { head: 'Creator', wide: true, cell: (row) => <ShopLink id={row.tenant_id} name={row.name} sub={row.handle ? `@${row.handle}` : null} /> },
        {
          head: 'Asked for',
          num: true,
          cell: (row) => (
            <>
              {taka(row.amount_paisa)}
              <div className="table__sub">Fee {taka(row.fee_paisa)}</div>
              <div className="table__sub">{when(row.created_at)}</div>
            </>
          ),
        },
        { head: 'Send exactly', num: true, cell: (row) => <strong>{taka(row.send_paisa)}</strong> },
        { head: 'To', wide: true, cell: (row) => <Destination row={row} canSee={canSend && tab === 'waiting'} /> },
        ...(tab === 'waiting'
          ? [
              {
                head: 'Checks',
                cell: (row: StaffWithdrawal) =>
                  checksOf(row).map((check) => (
                    <div key={check.text}>
                      <Chip tone={check.tone}>{check.text}</Chip>
                    </div>
                  )),
              },
              {
                head: '',
                wide: true,
                cell: (row: StaffWithdrawal) =>
                  canSend ? (
                    <div className="admin__row">
                      <ReasonAction
                        label="Mark sent"
                        primary
                        reasonLabel="TrxID, as the message shows it"
                        least={6}
                        most={40}
                        warn={row.name_check === 'DIFFERENT' ? 'The name on the account is not the name on the profile. Send it back if you are not sure whose number this is.' : undefined}
                        tick={`I sent exactly ${taka(row.send_paisa)} to ${row.destination ?? 'this number'}`}
                        testId="withdrawal-sent"
                        run={(reference) => post(`/${row.id}/sent`, { reference, sent_paisa: row.send_paisa })}
                      />
                      <ReasonAction
                        label="Send back"
                        reasonLabel="Reason (the creator reads it)"
                        least={3}
                        most={300}
                        warn={`${taka(row.amount_paisa)} goes back to the creator's balance. Only when the money was not sent.`}
                        testId="withdrawal-back"
                        run={(reason) => post(`/${row.id}/send-back`, { reason })}
                      />
                    </div>
                  ) : (
                    <span className="card__hint">A super admin sends, signed in with their own e-mail.</span>
                  ),
              },
            ]
          : [
              {
                head: 'Result',
                wide: true,
                cell: (row: StaffWithdrawal) => (
                  <>
                    <Chip tone={row.status === 'SUCCEEDED' ? 'good' : 'warn'}>{row.status === 'SUCCEEDED' ? 'Sent' : 'Sent back'}</Chip>
                    <div className="table__sub">{row.status === 'SUCCEEDED' ? `TrxID ${row.reference}` : row.note}</div>
                    <div className="table__sub">{when(row.completed_at)}</div>
                  </>
                ),
              },
            ]),
      ]}
    />
  );
}

/** Masked until somebody asks; each look at the full number is written down by the API. */
function Destination({ row, canSee }: { row: StaffWithdrawal; canSee: boolean }) {
  const admin = useAdmin();
  const [full, setFull] = useState<Record<string, string> | null>(null);
  const [copied, setCopied] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);

  async function show() {
    setFailed(null);
    try {
      const method = await admin.call<Record<string, string>>(`/withdrawals/${row.id}/number`, { method: 'POST', body: {} });
      setFull(method);
      // Refused by the browser: the number is on the screen all the same.
      await navigator.clipboard.writeText(method.number ?? method.account_number ?? '').then(
        () => setCopied(true),
        () => undefined,
      );
    } catch (caught) {
      setFailed(problem(caught));
    }
  }

  return (
    <>
      <strong>{full ? fullNumber(full) : (row.destination ?? '—')}</strong>
      {canSee && !full ? (
        <div>
          <button type="button" className="btn btn--ghost btn--sm" onClick={() => void show()} data-testid="withdrawal-number">
            Show and copy
          </button>
        </div>
      ) : null}
      {full ? (
        <div className="table__sub" role="status">
          {copied ? 'Number copied. ' : ''}This look was logged.
        </div>
      ) : null}
      <Problem text={failed} />
    </>
  );
}
