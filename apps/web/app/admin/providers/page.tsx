'use client';

import { useState, type FormEvent } from 'react';

import { CallReport } from '@/components/admin/CallReport';
import { Field, Problem, problem, useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import { HealthTable, type Health } from '@/components/admin/HealthTable';
import { Chip, Facts, Loaded, PageHead, Panel, words } from '@/components/admin/parts';
import { when } from '@/lib/admin-promos';

/**
 * The accounts the product sends SMS and calls with. A key goes in and never comes out: the
 * page shows only that one is stored, and an empty box keeps it.
 */

type Connection = {
  enabled: boolean;
  has_credentials: boolean;
  has_callback_secret?: boolean;
  masked_identifier: string | null;
  sender_id?: string | null;
  caller_id?: string | null;
  credentials_rotated_at: string | null;
  updated_at: string | null;
  updated_by: string;
};
type Provider = {
  provider: string;
  manifest: { display_name: string; credential_fields: string[]; credential_source?: string; ready_for_calls?: boolean; missing_for_calls?: string[]; call_warnings?: string[] } | null;
  connection: Connection | null;
  flag_enabled?: boolean;
  health?: Health[];
};

export default function ProvidersPage() {
  const sms = useAdminData<Provider[]>('/sms/providers');
  const voice = useAdminData<Provider[]>('/voice/providers');
  return (
    <>
      <PageHead title="SMS and calls" hint="The accounts everything is sent with, for all shops." />
      <Loaded from={sms}>{(rows) => rows.map((row) => <One key={row.provider} kind="sms" row={row} onDone={sms.reload} />)}</Loaded>
      <Loaded from={voice}>{(rows) => rows.map((row) => <One key={row.provider} kind="voice" row={row} onDone={voice.reload} />)}</Loaded>
      <CallReport />
    </>
  );
}

function One({ kind, row, onDone }: { kind: 'sms' | 'voice'; row: Provider; onDone: () => void }) {
  const { can } = useAdmin();
  const { manifest, connection } = row;
  const elsewhere = manifest?.credential_source === 'environment';
  const on = connection?.enabled ?? false;
  return (
    <Panel
      title={`${manifest?.display_name ?? row.provider}: ${kind === 'sms' ? 'SMS' : 'calls'}`}
      actions={<Chip tone={on ? 'good' : 'neutral'}>{on ? 'On' : connection ? 'Off' : 'Not set up'}</Chip>}
      testId={`provider-${row.provider}`}
    >
      <Facts
        items={[
          ['Account', connection?.masked_identifier],
          ['Key', elsewhere ? 'kept on the server, not here' : connection?.has_credentials ? `stored, last changed ${when(connection.credentials_rotated_at)}` : 'none yet'],
          ['Sender name', connection?.sender_id],
          ['Calls come from', connection?.caller_id],
          ['Flag', kind === 'sms' ? (row.flag_enabled ? 'on' : 'off: nothing is sent until it is on') : null],
          ['Still missing', manifest?.missing_for_calls?.map(words).join(', ')],
          ['Last change', connection?.updated_at ? `${when(connection.updated_at)} by ${connection.updated_by}` : null],
        ]}
      />
      {row.health?.length ? <HealthTable rows={row.health} onDone={onDone} /> : null}
      {manifest === null ? <Problem text="We no longer have a checked contract for this one, so it cannot be used." /> : can('admin.provider_credentials_write') ? <Change key={connection?.updated_at ?? 'new'} kind={kind} row={row} onDone={onDone} /> : null}
    </Panel>
  );
}

function Change({ kind, row, onDone }: { kind: 'sms' | 'voice'; row: Provider; onDone: () => void }) {
  const { call } = useAdmin();
  const { manifest, connection } = row;
  const elsewhere = manifest?.credential_source === 'environment';
  const fields = elsewhere ? [] : (manifest?.credential_fields ?? []);
  const first = kind === 'sms' ? (connection?.sender_id ?? '') : (connection?.caller_id ?? '');
  const [open, setOpen] = useState(false);
  const [keys, setKeys] = useState<Record<string, string>>({});
  const [secret, setSecret] = useState('');
  const [name, setName] = useState(first);
  const [on, setOn] = useState(connection?.enabled ?? false);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const typed = fields.filter((field) => keys[field]?.trim());
  const half = typed.length > 0 && typed.length < fields.length;

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setFailed(null);
    const body: Record<string, unknown> = { enabled: on, reason: reason.trim() };
    if (typed.length) body.credentials = Object.fromEntries(typed.map((field) => [field, keys[field]?.trim()]));
    if (secret) body.callback_secret = secret;
    if (!elsewhere && name.trim() !== first) body[kind === 'sms' ? 'sender_id' : 'caller_id'] = name.trim();
    try {
      await call(`/${kind}/providers/${row.provider}`, { method: 'PUT', body });
      onDone();
    } catch (caught) {
      setFailed(problem(caught));
      setBusy(false);
    }
  }

  if (!open) {
    return (
      <button type="button" className="btn btn--sm" onClick={() => setOpen(true)} data-testid={`provider-change-${row.provider}`}>
        Change
      </button>
    );
  }
  return (
    <form className="admin__ask" onSubmit={(event) => void save(event)}>
      {fields.map((field) => (
        <Field key={field} label={`${words(field)}${connection?.has_credentials ? ' (empty keeps the old one)' : ''}`}>
          <input className="input" type="password" autoComplete="new-password" value={keys[field] ?? ''} onChange={(event) => setKeys({ ...keys, [field]: event.target.value })} />
        </Field>
      ))}
      {kind === 'voice' && !elsewhere ? (
        <Field label={`Callback secret, 16 letters or more${connection?.has_callback_secret ? ' (empty keeps the old one)' : ''}`}>
          <input className="input" type="password" autoComplete="new-password" value={secret} onChange={(event) => setSecret(event.target.value)} />
        </Field>
      ) : null}
      {elsewhere ? null : (
        <Field label={kind === 'sms' ? 'Sender name (empty: none)' : 'Calls come from, like +8801…'}>
          <input className="input" maxLength={20} autoComplete="off" value={name} onChange={(event) => setName(event.target.value)} />
        </Field>
      )}
      <label className="choice">
        <input type="checkbox" checked={on} onChange={(event) => setOn(event.target.checked)} /> On for all shops
      </label>
      {connection?.enabled && !on ? <p className="admin__effect">{kind === 'sms' ? 'No SMS goes out through this account any more.' : 'No confirmation call goes out through this account any more.'}</p> : null}
      <Field label="Reason, 8 letters or more (audited)">
        <input className="input" maxLength={400} autoComplete="off" value={reason} onChange={(event) => setReason(event.target.value)} />
      </Field>
      {half ? <Problem text="Fill in every key box, or leave all of them empty." /> : null}
      <div className="admin__row">
        <button type="submit" className="btn btn--primary btn--sm" disabled={busy || half || reason.trim().length < 8 || (secret !== '' && secret.length < 16)}>
          Save
        </button>
        <button type="button" className="btn btn--ghost btn--sm" disabled={busy} onClick={() => setOpen(false)}>
          Cancel
        </button>
      </div>
      <Problem text={failed} />
    </form>
  );
}
