'use client';

import { useSearchParams } from 'next/navigation';
import { useState } from 'react';

import HoverLink from '@/components/HoverLink';
import { Field, Problem, problem, save, useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import { AuditTable } from '@/components/admin/AuditTable';
import { CaseList, NewCase } from '@/components/admin/Cases';
import { FlagTable } from '@/components/admin/FlagTable';
import { GiveCredit } from '@/components/admin/GiveCredit';
import { HealthTable, type Health } from '@/components/admin/HealthTable';
import { Chip, Facts, List, Loaded, PageHead, Panel, StateChip, Tabs, words, type Tone } from '@/components/admin/parts';
import { ReasonAction } from '@/components/admin/ReasonAction';
import { ShopCalls } from '@/components/admin/ShopCalls';
import { OnlinePayments } from '@/components/admin/OnlinePayments';
import { TrxPayments } from '@/components/admin/TrxPayments';
import { safeHref } from '@/lib/admin-links';
import { PLAN_NAMES, taka, when } from '@/lib/admin-promos';
import { SITE } from '@/lib/network';

/** One shop or creator: everything staff need to know and do, without pasting an id. */

type Member = {
  user_id: string;
  name: string | null;
  role: string;
  is_active: boolean;
  user_status: string;
  masked_phone: string | null;
  masked_email: string | null;
  joined_at: string;
};
type Detail = {
  tenant: {
    tenant_id: string;
    name: string;
    status: string;
    kind: 'SELLER' | 'CREATOR' | 'PLATFORM';
    business_category: string;
    created_at: string;
    plan: string;
    subscription_status: string;
    order_count: number;
    is_test: boolean;
    workspace_mode: string | null;
    network_status: string;
    network_reason: string | null;
  };
  subscription: {
    plan: string;
    status: string;
    provider: string;
    distribution_channel: string | null;
    current_period_end: string | null;
    grace_until: string | null;
    cancel_at_period_end: boolean;
    grant_reason: string | null;
  } | null;
  members: Member[];
  provider_health: Health[];
  counts: { orders: number; customers: number; payouts: number; open_cases: number; booking_unknown: number };
};

const VERIFIED: Record<string, [Tone, string]> = {
  APPROVED: ['good', 'Verified'],
  REQUESTED: ['warn', 'Waits to be verified'],
  DECLINED: ['bad', 'Needs changes'],
};

export default function ShopPage() {
  const id = useSearchParams().get('id') ?? '';
  const known = /^[0-9a-f-]{36}$/i.test(id);
  const shop = useAdminData<Detail>(known ? `/tenants/${id}` : null);
  if (!known) return <Problem text="This link names no shop. Search for it at the top." />;
  return <Loaded from={shop}>{(data) => <Shop key={id} data={data} reload={shop.reload} />}</Loaded>;
}

function Shop({ data, reload }: { data: Detail; reload: () => void }) {
  const admin = useAdmin();
  const { tenant } = data;
  const id = tenant.tenant_id;
  const seller = tenant.kind === 'SELLER';
  const [tab, setTab] = useState<'about' | 'money' | 'cases' | 'calls' | 'flags' | 'log'>('about');
  const tabs = {
    about: 'About',
    ...(admin.can('admin.billing_read') ? { money: 'Money' } : {}),
    ...(admin.can('admin.support_case_write') ? { cases: 'Cases' } : {}),
    ...(seller && admin.can('admin.ops_read') ? { calls: 'Calls' } : {}),
    ...(admin.can('admin.ops_read') ? { flags: 'Flags' } : {}),
    ...(admin.can('admin.audit_read') ? { log: 'Log' } : {}),
  } as Record<typeof tab, string>;
  const [tone, state] = VERIFIED[tenant.network_status] ?? ['neutral', 'Not verified'];
  return (
    <>
      <PageHead
        title={tenant.name}
        hint={
          <>
            {tenant.kind === 'CREATOR' ? 'Creator' : 'Shop'} · joined {when(tenant.created_at)} · <code>{id}</code>
          </>
        }
      >
        <StateChip status={tenant.status} />
        <Chip tone={tone}>{state}</Chip>
        {tenant.is_test ? <Chip tone="warn">Test account</Chip> : null}
      </PageHead>
      <Tabs label="Parts of this page" value={tab} onChange={setTab} tabs={tabs} testId="shop-tab" />
      {tab === 'about' ? <About data={data} reload={reload} /> : null}
      {tab === 'money' ? <Money data={data} onChanged={reload} /> : null}
      {tab === 'cases' ? (
        <>
          <NewCase shop={tenant} />
          <Panel title="Cases and feedback">
            <CaseList path={`/support-cases?tenant_id=${id}`} empty="No case about this shop." withShop={false} />
          </Panel>
        </>
      ) : null}
      {tab === 'calls' ? <ShopCalls id={id} /> : null}
      {tab === 'flags' ? (
        <Panel title="Flags for this shop" hint="A change here works for this shop only.">
          <FlagTable tenant={id} />
        </Panel>
      ) : null}
      {tab === 'log' ? (
        <Panel title="What happened">
          <AuditTable path={`/ops/audit?tenant_id=${id}`} withShop={false} />
        </Panel>
      ) : null}
    </>
  );
}

function About({ data, reload }: { data: Detail; reload: () => void }) {
  const admin = useAdmin();
  const { tenant, counts } = data;
  const id = tenant.tenant_id;
  const block = admin.can('admin.tenant_block');
  const blocked = tenant.status === 'SUSPENDED';
  return (
    <>
      <Panel>
        <Facts
          items={[
            ['Orders', counts.orders.toLocaleString('en-US')],
            ['Customers', counts.customers.toLocaleString('en-US')],
            ['Payout files', counts.payouts],
            ['Money differences open', counts.open_cases],
            ['Bookings with an unclear answer', counts.booking_unknown],
            ['Category', words(tenant.business_category)],
            ['Works as', tenant.workspace_mode ? words(tenant.workspace_mode) : null],
            ['Asked to change', tenant.network_reason],
          ]}
        />
        <div className="admin__row">
          {tenant.network_status === 'REQUESTED' && admin.can('admin.pilot_manage') ? (
            <HoverLink className="btn btn--primary btn--sm" href={admin.href('/access-requests')}>
              Verify it
            </HoverLink>
          ) : null}
          {admin.can('admin.pilot_manage') ? (
            <ReasonAction
              key={`test-${tenant.is_test}`}
              label={tenant.is_test ? 'Not a test account' : 'Mark as a test account'}
              warn={tenant.is_test ? 'It counts in the numbers again.' : 'It is left out of the numbers and queues.'}
              testId="shop-test"
              run={async (reason) => {
                await admin.call(`/tenants/${id}/test`, { method: 'PUT', body: { is_test: !tenant.is_test, reason } });
                reload();
              }}
            />
          ) : null}
          {admin.can('admin.support_bundle_export') ? <Bundle id={id} /> : null}
          {block ? (
            <ReasonAction
              key={`block-${blocked}`}
              label={blocked ? 'Unblock' : 'Block'}
              reasonLabel="Reason, 8 letters or more (staff read it, not the shop)"
              warn={
                blocked ? (
                  'They can work again at once. Their public page and deals come back.'
                ) : (
                  <>
                    <strong>Stops at once:</strong> nobody can open it, its public page and deals disappear, no SMS, calls or Autopilot orders go out.{' '}
                    <strong>Goes on:</strong> parcels already with a courier, and money that is owed to creators or by them. Pay or settle that apart.
                  </>
                )
              }
              testId="shop-block"
              run={async (reason) => {
                await admin.call(`/tenants/${id}/${blocked ? 'unblock' : 'block'}`, { method: 'POST', body: { reason } });
                reload();
              }}
            />
          ) : null}
        </div>
      </Panel>
      <Panel title="People" hint="Numbers and addresses are hidden in part.">
        <List
          rows={data.members}
          rowKey={(row) => row.user_id}
          empty="Nobody is in it."
          testId="shop-members"
          columns={[
            {
              head: 'Person',
              wide: true,
              cell: (row) => (
                <>
                  <strong>{row.name ?? 'No name'}</strong>
                  <div className="table__sub">{[row.masked_phone, row.masked_email].filter(Boolean).join(' · ')}</div>
                </>
              ),
            },
            { head: 'Role', cell: (row) => words(row.role) },
            {
              head: 'State',
              cell: (row) => (row.user_status === 'SUSPENDED' ? <Chip tone="bad">Blocked</Chip> : row.is_active ? <Chip tone="good">In</Chip> : <Chip>Out</Chip>),
            },
            { head: 'Joined', cell: (row) => when(row.joined_at) },
            {
              head: '',
              cell: (row) =>
                block && ['ACTIVE', 'SUSPENDED'].includes(row.user_status) ? (
                  <ReasonAction
                    key={row.user_status}
                    label={row.user_status === 'SUSPENDED' ? 'Unblock person' : 'Block person'}
                    warn={row.user_status === 'SUSPENDED' ? 'They can sign in again.' : 'They are signed out and cannot open any shop or Studio. The others in this shop work on.'}
                    testId="user-block"
                    run={async (reason) => {
                      await admin.call(`/users/${row.user_id}/${row.user_status === 'SUSPENDED' ? 'unblock' : 'block'}`, { method: 'POST', body: { reason } });
                      reload();
                    }}
                  />
                ) : null,
            },
          ]}
        />
      </Panel>
      {tenant.kind === 'SELLER' ? (
        <Panel title="Connections" hint="How the services this shop uses answered lately.">
          <HealthTable rows={data.provider_health} shop={id} onDone={reload} />
        </Panel>
      ) : null}
      <Market id={id} kind={tenant.kind} />
      {tenant.kind === 'SELLER' && admin.can('admin.pii_reveal') ? <Reveal id={id} /> : null}
    </>
  );
}

/** A file for the developers. It holds ids and states, no phone number and no key. */
function Bundle({ id }: { id: string }) {
  const { call } = useAdmin();
  const [failed, setFailed] = useState<string | null>(null);
  return (
    <>
      <button
        type="button"
        className="btn btn--sm"
        onClick={() => {
          setFailed(null);
          call<object>(`/tenants/${id}/support-bundle`).then(
            (bundle) => save(`shop-${id.slice(0, 8)}.json`, JSON.stringify(bundle, null, 2), 'application/json'),
            (caught: unknown) => setFailed(problem(caught)),
          );
        }}
      >
        Download a report
      </button>
      <Problem text={failed} />
    </>
  );
}

type MarketSide = {
  seller: { settlement_mode: 'DIRECT' | 'ESCROW' | null } | null;
  channels: { id: string; platform: string; url: string; followers_declared: number; followers_verified: number | null; verified_at: string | null; verified_by: string | null }[];
  listings: { id: string; title: string; slug: string; status: string; price_paisa: number; published_at: string | null; moderation_reason: string | null }[];
};

const DEAL: Record<string, [Tone, string]> = {
  ACTIVE: ['good', 'Live'],
  PAUSED: ['warn', 'Paused by the shop'],
  PENDING_REVIEW: ['warn', 'Waits for staff'],
  REJECTED: ['bad', 'Refused or taken down'],
  ENDED: ['neutral', 'Ended'],
};

function Market({ id, kind }: { id: string; kind: string }) {
  const admin = useAdmin();
  const market = useAdminData<MarketSide>(`/tenants/${id}/market`);
  const [mode, setMode] = useState<string | null>(null);
  if (market.data && !market.data.seller && market.data.channels.length + market.data.listings.length === 0) return null;
  return (
    <Panel title={kind === 'CREATOR' ? 'Channels' : 'Creator network'}>
      <Loaded from={market}>
        {({ seller, channels, listings }) => (
          <>
            {channels.length ? (
              <List
                rows={channels}
                rowKey={(row) => row.id}
                empty=""
                testId="shop-channels"
                columns={[
                  {
                    head: 'Channel',
                    wide: true,
                    cell: (row) => {
                      const link = safeHref(row.url);
                      return (
                        <>
                          <strong>{words(row.platform)}</strong>
                          <div className="table__sub">
                            {link ? (
                              <a href={link} target="_blank" rel="noopener noreferrer nofollow">
                                {row.url}
                              </a>
                            ) : (
                              row.url
                            )}
                          </div>
                        </>
                      );
                    },
                  },
                  { head: 'Followers, they say', num: true, cell: (row) => row.followers_declared.toLocaleString('en-US') },
                  {
                    head: 'Followers, we checked',
                    num: true,
                    cell: (row) => (
                      <>
                        {row.followers_verified === null ? 'not checked' : row.followers_verified.toLocaleString('en-US')}
                        {row.verified_at ? (
                          <div className="table__sub">
                            {row.verified_by}, {when(row.verified_at)}
                          </div>
                        ) : null}
                      </>
                    ),
                  },
                  { head: '', cell: (row) => (admin.can('admin.market_moderate') ? <Followers channel={row.id} onDone={market.reload} /> : null) },
                ]}
              />
            ) : null}
            {seller ? (
              <>
                <Facts items={[['Commission is paid', seller.settlement_mode === 'ESCROW' ? 'through the payment partner (own setting)' : seller.settlement_mode === 'DIRECT' ? 'by the shop itself (own setting)' : 'as for everyone']]} />
                {admin.can('admin.feature_flag_write') ? (
                  <div className="admin__row">
                    <Field label="Change it to">
                      <select className="input" value={mode ?? seller.settlement_mode ?? ''} onChange={(event) => setMode(event.target.value)}>
                        <option value="">As for everyone</option>
                        <option value="DIRECT">The shop pays the creator itself</option>
                        <option value="ESCROW">Through the payment partner</option>
                      </select>
                    </Field>
                    {mode !== null && mode !== (seller.settlement_mode ?? '') ? (
                      <ReasonAction
                        label="Change how commission is paid"
                        warn="Only commissions that become ready to pay after this follow it. The older ones stay as they are."
                        testId="shop-settlement"
                        run={async (reason) => {
                          await admin.call(`/market/sellers/${id}/settlement-mode`, { method: 'PUT', body: { mode: mode || null, reason } });
                          setMode(null);
                          market.reload();
                        }}
                      />
                    ) : null}
                  </div>
                ) : null}
              </>
            ) : null}
            {listings.length ? (
              <List
                rows={listings}
                rowKey={(row) => row.id}
                empty=""
                testId="shop-listings"
                columns={[
                  {
                    head: 'Deal',
                    wide: true,
                    cell: (row) => (
                      <>
                        {row.status === 'ACTIVE' ? (
                          <a href={`${SITE}/deals/${row.slug}`} target="_blank" rel="noopener noreferrer">
                            <strong>{row.title}</strong>
                          </a>
                        ) : (
                          <strong>{row.title}</strong>
                        )}
                        {row.status === 'REJECTED' && row.moderation_reason ? <div className="table__sub">{row.moderation_reason}</div> : null}
                      </>
                    ),
                  },
                  { head: 'State', cell: (row) => <Chip tone={DEAL[row.status]?.[0] ?? 'neutral'}>{DEAL[row.status]?.[1] ?? words(row.status)}</Chip> },
                  { head: 'Price', num: true, cell: (row) => taka(row.price_paisa) },
                  { head: 'First shown', cell: (row) => (row.published_at ? when(row.published_at) : '—') },
                  {
                    head: '',
                    cell: (row) =>
                      admin.can('admin.market_moderate') && (row.status === 'ACTIVE' || row.status === 'PAUSED') ? (
                        <ReasonAction
                          label="Take down"
                          reasonLabel="Why (the shop reads it), 8 letters or more"
                          most={300}
                          warn={
                            <>
                              <strong>Stops at once:</strong> nobody can find this deal, and creators&apos; links stop leading to it.{' '}
                              <strong>Goes on:</strong> orders already made and the commission on them. The shop is told. If it publishes the deal again, it waits for staff under Listings and briefs.
                            </>
                          }
                          testId="listing-take-down"
                          run={async (reason) => {
                            await admin.call(`/market/listings/${row.id}/take-down`, { method: 'POST', body: { reason } });
                            market.reload();
                          }}
                        />
                      ) : null,
                  },
                ]}
              />
            ) : null}
          </>
        )}
      </Loaded>
    </Panel>
  );
}

function Followers({ channel, onDone }: { channel: string; onDone: () => void }) {
  const { call } = useAdmin();
  const [text, setText] = useState('');
  const [failed, setFailed] = useState<string | null>(null);
  const number = /^[\d,\s]{1,11}$/.test(text) ? Number(text.replace(/[,\s]/g, '')) : null;
  return (
    <>
      <div className="admin__row">
        <input className="input" style={{ width: 120 }} inputMode="numeric" aria-label="Followers you saw on the channel" placeholder="You saw" value={text} onChange={(event) => setText(event.target.value)} data-testid="channel-followers" />
        <button
          type="button"
          className="btn btn--sm"
          disabled={number === null || !text.trim()}
          onClick={() => {
            setFailed(null);
            call(`/market/channels/${channel}/verify`, { method: 'POST', body: { followers_verified: number } }).then(
              () => {
                setText('');
                onDone();
              },
              (caught: unknown) => setFailed(problem(caught)),
            );
          }}
          data-testid="channel-verify"
        >
          Save
        </button>
      </div>
      <Problem text={failed} />
    </>
  );
}

/** One customer's whole number, for a case that needs it. The API writes it down first. */
function Reveal({ id }: { id: string }) {
  const { call } = useAdmin();
  const [customer, setCustomer] = useState('');
  const [phone, setPhone] = useState<string | null>(null);
  return (
    <Panel title="A customer's whole number" hint="One at a time, only for a case that needs it. It is written in the audit log.">
      <div className="admin__row">
        <Field label="Customer id (the shop finds it in the customer's address bar)">
          <input className="input" autoComplete="off" value={customer} onChange={(event) => setCustomer(event.target.value)} style={{ minWidth: 300 }} />
        </Field>
        {/^[0-9a-f-]{36}$/i.test(customer.trim()) ? (
          <ReasonAction
            label="Show the number"
            testId="reveal-phone"
            run={async (reason) => {
              const answer = await call<{ phone: string; expires_in_seconds: number }>(`/tenants/${id}/customers/${customer.trim()}/reveal-phone`, { method: 'POST', body: { reason } });
              setPhone(answer.phone);
              window.setTimeout(() => setPhone(null), answer.expires_in_seconds * 1000);
            }}
          />
        ) : null}
      </div>
      {phone ? (
        <p className="admin__done" role="status">
          {phone} (it hides again soon)
        </p>
      ) : null}
    </Panel>
  );
}

type Bill = { id: string; provider: string; plan: string | null; kind: string; state: string; amount_paisa: number; detail: string | null; occurred_at: string };

/** A cheaper plan or none, from now on. Money is given back by hand. */
function LowerPlan({ id, plan, provider, onDone }: { id: string; plan: string; provider: string; onDone: () => void }) {
  const { call } = useAdmin();
  if (provider !== 'manual_admin') {
    return <p className="admin__empty">{provider === 'play' ? 'Google Play' : 'bKash'} charges for this plan, so the shop has to stop it there. The panel follows by itself.</p>;
  }
  const lower = (to: 'free' | 'starter') => async (reason: string) => {
    await call(`/plans/${id}/lower`, { method: 'POST', body: { plan: to, reason } });
    onDone();
  };
  return (
    <div className="admin__row">
      {plan === 'pro' ? (
        <ReasonAction
          label={`Move to ${PLAN_NAMES.starter}`}
          warn={`From now on this shop has the fee, SMS and calls of ${PLAN_NAMES.starter}. The end date stays. The shop is told. No money goes back by itself: send it by hand and write it in the reason.`}
          testId="plan-lower"
          run={lower('starter')}
        />
      ) : null}
      <ReasonAction
        label="Stop the plan"
        warn="This shop is on Free from now on, with no extra days. Its data, bought SMS and bought calls stay. The shop is told. No money goes back by itself: send it by hand and write it in the reason."
        testId="plan-stop"
        run={lower('free')}
      />
    </div>
  );
}

function Money({ data, onChanged }: { data: Detail; onChanged: () => void }) {
  const admin = useAdmin();
  const { tenant, subscription } = data;
  const id = tenant.tenant_id;
  const bills = useAdminData<Bill[]>(`/tenants/${id}/billing?limit=100`);
  return (
    <>
      <Panel title="Plan">
        <Facts
          items={[
            ['Plan now', (PLAN_NAMES as Record<string, string>)[tenant.plan] ?? tenant.plan],
            ['State', subscription ? words(subscription.status) : 'never had a plan'],
            ['Ends', subscription?.current_period_end ? when(subscription.current_period_end) : null],
            ['Grace until', subscription?.grace_until ? when(subscription.grace_until) : null],
            ['Paid by', subscription ? words(subscription.provider) : null],
            ['Given because', subscription?.grant_reason],
            ['Stops at the end', subscription?.cancel_at_period_end ? 'Yes' : null],
          ]}
        />
        {subscription && tenant.plan !== 'free' && admin.can('admin.billing_grant') ? <LowerPlan id={id} plan={tenant.plan} provider={subscription.provider} onDone={onChanged} /> : null}
      </Panel>
      {tenant.kind === 'SELLER' ? <TrxPayments shop={id} /> : null}
      {tenant.kind === 'SELLER' ? <OnlinePayments shop={id} /> : null}
      {tenant.kind === 'SELLER' && admin.can('admin.billing_grant') ? <GiveCredit shop={tenant} /> : null}
      <Panel title="Billing history">
        <Loaded from={bills}>
          {(rows) => (
            <List
              rows={rows}
              rowKey={(row) => row.id}
              empty="No payment yet."
              testId="shop-billing"
              columns={[
                { head: 'When', cell: (row) => when(row.occurred_at) },
                {
                  head: 'What',
                  wide: true,
                  cell: (row) => (
                    <>
                      {words(row.kind)} {row.plan ? `· ${(PLAN_NAMES as Record<string, string>)[row.plan] ?? row.plan}` : ''}
                      {row.detail ? <div className="table__sub">{row.detail}</div> : null}
                    </>
                  ),
                },
                { head: 'By', cell: (row) => words(row.provider) },
                { head: 'Amount', num: true, cell: (row) => taka(row.amount_paisa) },
                { head: 'State', cell: (row) => words(row.state) },
              ]}
            />
          )}
        </Loaded>
      </Panel>
    </>
  );
}
