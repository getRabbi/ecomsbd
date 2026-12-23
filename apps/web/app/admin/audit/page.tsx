'use client';

import { useState } from 'react';

import { Field } from '@/components/admin/AdminConsole';
import { AuditTable } from '@/components/admin/AuditTable';
import { PageHead, Panel, ShopPicker, Tabs } from '@/components/admin/parts';

/** Who did what in the panel and in the shops. */

const ACTIONS: Record<string, string> = {
  '': 'Everything',
  'admin.tenant_': 'Shops: looked at, blocked, test marks',
  'admin.user_': 'People blocked or let back in',
  'admin.network_access': 'Verification',
  'admin.pii_revealed': 'Whole numbers shown',
  'admin.searched_by_email': 'Searches by e-mail',
  'support.': 'Support cases',
  'billing.manual_payment': 'Payments by TrxID',
  'admin.payment_accounts': 'Our bKash and Nagad numbers',
  'admin.pricing': 'Prices',
  'admin.promotion': 'Promotions and codes',
  'admin.market': 'Marketplace decisions',
  'admin.repair': 'Repairs, flags and retries',
  'admin.person': 'People of the panel',
  'admin.access_denied': 'Refused at the door',
};

export default function AuditPage() {
  const [staff, setStaff] = useState<'staff' | 'all'>('staff');
  const [who, setWho] = useState('');
  const [asked, setAsked] = useState('');
  const [action, setAction] = useState('');
  const [shop, setShop] = useState<{ tenant_id: string; name: string } | null>(null);
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const query = new URLSearchParams();
  if (staff === 'staff') query.set('staff', 'true');
  if (asked) query.set('who', asked);
  if (action) query.set('action', action);
  if (shop) query.set('tenant_id', shop.tenant_id);
  if (from) query.set('from', from);
  if (to) query.set('to', to);
  return (
    <>
      <PageHead title="Audit log" hint="Nobody can change or delete a line here." />
      <Panel>
        <Tabs label="Whose actions" value={staff} onChange={setStaff} tabs={{ staff: 'The panel', all: 'Shops and the system too' }} />
        <form
          className="admin__row"
          onSubmit={(event) => {
            event.preventDefault();
            setAsked(who.trim());
          }}
        >
          <Field label="Name of the person">
            <input className="input" type="search" autoComplete="off" value={who} onChange={(event) => setWho(event.target.value)} onBlur={() => setAsked(who.trim())} data-testid="audit-who" />
          </Field>
          <Field label="What">
            <select className="input" value={action} onChange={(event) => setAction(event.target.value)} data-testid="audit-action">
              {Object.entries(ACTIONS).map(([code, name]) => (
                <option key={code} value={code}>
                  {name}
                </option>
              ))}
            </select>
          </Field>
          <Field label="From">
            <input className="input" type="date" value={from} max={to || undefined} onChange={(event) => setFrom(event.target.value)} />
          </Field>
          <Field label="To">
            <input className="input" type="date" value={to} min={from || undefined} onChange={(event) => setTo(event.target.value)} />
          </Field>
          <ShopPicker label="Shop or creator" value={shop} onChange={setShop} />
        </form>
        <AuditTable path={`/ops/audit?${query}`} />
      </Panel>
    </>
  );
}
