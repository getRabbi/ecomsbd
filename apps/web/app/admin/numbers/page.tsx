'use client';

import { useState } from 'react';

import { Field, useAdminData } from '@/components/admin/AdminConsole';
import { Chip, List, Loaded, PageHead, Panel, Tabs, words } from '@/components/admin/parts';
import { percent, toDhakaInput } from '@/lib/admin-promos';

/** How far shops and creators get, what is stuck in the machine, and today's social readings. */

const STEP: Record<string, string> = {
  shop_created: 'Made a shop',
  first_order: 'First order',
  first_courier_connected: 'Connected a courier',
  first_booking: 'First booking',
  first_payout_import: 'First payout file',
  first_reconcile: 'First payout checked',
  first_capture: 'First order read from a chat',
  first_confirmation_call: 'First confirmation call',
  first_autopilot_order: 'First order done by itself',
  plan_paid: 'Paid for a plan',
  weekly_active: 'Active in a week',
  first_listing: 'First listing',
  first_contract: 'First deal',
  first_attributed_order: 'First order through a creator',
  first_delivered_commission: 'First commission earned',
  first_settlement: 'First payment settled',
  creator_created: 'Made a creator account',
  creator_onboarded: 'Finished the profile',
};

const COUNTS: [string, string, string][] = [
  ['booking_unknown', 'Bookings with no clear answer', 'The courier did not say yes or no.'],
  ['reconciliation_cases_open', 'Payout questions open', 'Sellers have to answer these.'],
  ['payout_imports_unparsed', 'Payout files not read', ''],
  ['billing_webhook_failures', 'Billing messages that broke', 'See Failed jobs.'],
  ['billing_verification_failures', 'Billing messages refused', 'No valid signature.'],
  ['outbox_dead_letters', 'Jobs that gave up', 'See Failed jobs.'],
  ['sync_conflicts', 'App changes that did not fit', 'Two phones changed the same thing.'],
  ['notifications_unsent', 'Notices not sent', ''],
  ['admin_repairs_today', 'Repairs by staff today', ''],
];

type Social = {
  platforms: { code: string; name: string; needs_connection: boolean; flag_on: boolean; configured: boolean; available: boolean; blocked: string | null }[];
  quota: { platform: string; purposes: Record<string, { used: number; budget: number }> }[];
};

export default function NumbersPage() {
  const counts = useAdminData<Record<string, number>>('/ops/counts');
  const social = useAdminData<Social>('/social/status');
  return (
    <>
      <PageHead title="Numbers" />
      <Funnel />
      <Panel title="Stuck now">
        <Loaded from={counts}>
          {(row) => (
            <div className="admin__tiles">
              {COUNTS.map(([key, label, hint]) => (
                <div key={key} className="admin__tile">
                  <strong>{(row[key] ?? 0).toLocaleString('en-US')}</strong>
                  <span>{label}</span>
                  <span className="table__sub">{hint}</span>
                </div>
              ))}
            </div>
          )}
        </Loaded>
      </Panel>
      <Panel title="Reading social accounts" hint="Followers and views of creators, read by us.">
        <Loaded from={social}>
          {({ platforms, quota }) => (
            <List
              rows={platforms}
              rowKey={(row) => row.code}
              empty="No platform is set up."
              testId="social"
              columns={[
                { head: 'Platform', cell: (row) => <strong>{row.name}</strong> },
                { head: 'State', cell: (row) => <Chip tone={row.available ? 'good' : 'neutral'}>{row.available ? 'Works' : row.configured ? 'Flag is off' : 'No key yet'}</Chip> },
                { head: 'Creator signs in there', cell: (row) => (row.needs_connection ? 'yes' : 'no') },
                {
                  head: 'Used today',
                  wide: true,
                  cell: (row) => {
                    const used = Object.entries(quota.find(({ platform }) => platform === row.code)?.purposes ?? {});
                    return used.length ? used.map(([name, { used: units, budget }]) => <div key={name}>{`${words(name)}: ${units} of ${budget}`}</div>) : '—';
                  },
                },
              ]}
            />
          )}
        </Loaded>
      </Panel>
    </>
  );
}

function Funnel() {
  const [kind, setKind] = useState<'SELLER' | 'CREATOR'>('SELLER');
  const [now] = useState(() => Date.now());
  const day = (ago: number) => toDhakaInput(new Date(now - ago * 86_400_000).toISOString()).slice(0, 10);
  const [from, setFrom] = useState(() => day(29));
  const [to, setTo] = useState(() => day(0));
  const good = from !== '' && to !== '' && from <= to && Date.parse(to) - Date.parse(from) < 366 * 86_400_000;
  const found = useAdminData<{ steps: { name: string; shops: number }[] }>(good ? `/ops/funnel?from=${from}&to=${to}&kind=${kind}` : null);
  return (
    <Panel title="How far they get" hint="Each step counts a shop or creator once if it did it in these days. Test accounts are left out.">
      <Tabs label="Who" value={kind} onChange={setKind} tabs={{ SELLER: 'Shops', CREATOR: 'Creators' }} />
      <div className="admin__row">
        <Field label="From">
          <input className="input" type="date" value={from} max={to} onChange={(event) => setFrom(event.target.value)} />
        </Field>
        <Field label="To">
          <input className="input" type="date" value={to} min={from} onChange={(event) => setTo(event.target.value)} />
        </Field>
      </div>
      {good ? (
        <Loaded from={found}>
          {({ steps }) => {
            const start = steps[0]?.shops ?? 0;
            return (
              <List
                rows={steps}
                rowKey={(row) => row.name}
                empty="No step."
                testId="funnel"
                columns={[
                  { head: 'Step', cell: (row) => STEP[row.name] ?? words(row.name) },
                  { head: 'How many', num: true, cell: (row) => <strong>{row.shops}</strong> },
                  { head: 'Of the first step', num: true, cell: (row) => (start ? percent(Math.round((row.shops / start) * 100) * 100) : '—') },
                ]}
              />
            );
          }}
        </Loaded>
      ) : (
        <p className="admin__empty">Pick days in order, at most one year.</p>
      )}
    </Panel>
  );
}
