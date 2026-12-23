'use client';

import { useState, type FormEvent } from 'react';

import { Field, Problem, problem, useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import { ReasonAction } from '@/components/admin/ReasonAction';
import { LogoLoader } from '@/components/Loader';
import { when } from '@/lib/admin-promos';

/** Who may open this panel, and as what. A person signs in with their e-mail address. */

type Role = 'SUPERADMIN' | 'OPS' | 'SUPPORT';
type Person = {
  id: string;
  name: string;
  email: string | null;
  role: Role;
  live: boolean;
  is_me: boolean;
  added_at: string;
  last_seen_at: string | null;
  ends_at: string | null;
  revoked_at: string | null;
  revoked_reason: string | null;
};
type Told = Person & { door: 'done' | 'manual' | 'failed'; email_sent?: string };

const ROLES: Record<Role, string> = {
  SUPPORT: 'Sees shops, payments and cases; answers support; verifies shops. No money actions.',
  OPS: 'Also flags, repairs, promotions and codes. No payment approval, no prices.',
  SUPERADMIN: 'Everything, also payments, prices and this page.',
};

function outcome(told: Told, invited: boolean): string {
  const parts = [];
  if (invited) parts.push(told.email_sent === 'SENT' ? `Invitation sent to ${told.email}.` : `No invitation was sent to ${told.email}: give them the panel's address yourself.`);
  if (told.door === 'manual') {
    parts.push(`${invited ? 'Also add this address to' : 'Also take this address off'} the e-mail list in Cloudflare (Zero Trust, Access, the panel's policy).`);
  }
  if (told.door === 'failed') parts.push('Cloudflare did not take the new list. Use "Invite again" on any person to try once more.');
  return parts.join(' ');
}

export default function PeoplePage() {
  const admin = useAdmin();
  const { data, error, reload } = useAdminData<{ items: Person[] }>('/people');
  const [notice, setNotice] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | null>(null);

  async function post(person: Person, what: 'revoke' | 'invite', body: object) {
    const told = await admin.call<Told>(`/people/${person.id}/${what}`, { method: 'POST', body });
    setNotice(what === 'revoke' ? `${person.name} has no access any more. ${outcome(told, false)}` : outcome(told, true));
    reload();
  }

  return (
    <>
      <header className="admin__head">
        <h1>People</h1>
      </header>
      {notice ? (
        <p className="card card__body" role="status" data-testid="people-notice">
          {notice}
        </p>
      ) : null}
      <PersonForm
        title="Invite a person"
        button="Give access and invite"
        onSave={async (values) => {
          const told = await admin.call<Told>('/people', { method: 'POST', body: { ...values, panel: admin.base } });
          setNotice(`${told.name} has access as ${told.role}. ${outcome(told, true)}`);
          reload();
        }}
      />
      <section className="card card__body">
        <h2>Who has access</h2>
        {!data ? (
          error ? <Problem text={error} /> : <LogoLoader label="Loading…" />
        ) : data.items.length === 0 ? (
          <p className="card__hint">Nobody yet: only the emergency key opens this panel. Add yourself as SUPERADMIN first.</p>
        ) : (
          <div className="tablewrap">
            <table className="table" data-testid="people">
              <thead>
                <tr>
                  <th>Person</th>
                  <th>Role</th>
                  <th>Last seen</th>
                  <th>Access</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {data.items.map((person) => (
                  <tr key={person.id}>
                    <td>
                      <strong>{person.name}</strong> {person.is_me ? <span className="chip chip--neutral">You</span> : null}
                      <div className="table__sub">{person.email ?? 'A key, no e-mail'}</div>
                    </td>
                    <td>{person.role}</td>
                    <td>{person.last_seen_at ? when(person.last_seen_at) : 'Never'}</td>
                    <td className="admin__wrap">
                      <span className={person.live ? 'chip chip--good' : 'chip chip--neutral'}>{person.live ? 'Has access' : person.revoked_at ? 'Put out' : 'Ended'}</span>
                      <div className="table__sub">
                        {person.revoked_at
                          ? `${when(person.revoked_at)}: ${person.revoked_reason ?? ''}`
                          : person.ends_at
                            ? `${person.live ? 'Until' : 'Since'} ${when(person.ends_at)}`
                            : 'No end date'}
                      </div>
                    </td>
                    <td>
                      {person.revoked_at ? null : editing === person.id ? (
                        <PersonForm
                          person={person}
                          button="Save"
                          onCancel={() => setEditing(null)}
                          onSave={async (values) => {
                            await admin.call(`/people/${person.id}`, { method: 'PUT', body: values });
                            setEditing(null);
                            setNotice(`${values.name} is changed.`);
                            reload();
                          }}
                        />
                      ) : (
                        <div className="admin__row">
                          <button type="button" className="btn btn--sm" onClick={() => setEditing(person.id)} data-testid="person-change">
                            Change
                          </button>
                          {person.live && person.email ? <InviteAgain run={() => post(person, 'invite', { panel: admin.base })} /> : null}
                          <ReasonAction
                            label="Remove access"
                            least={3}
                            reasonLabel="Reason (audited)"
                            warn={person.is_me ? 'This is you: you will be signed out of the panel.' : undefined}
                            testId="person-revoke"
                            run={(reason) => post(person, 'revoke', { reason })}
                          />
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}

function InviteAgain({ run }: { run: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  return (
    <>
      <button
        type="button"
        className="btn btn--ghost btn--sm"
        disabled={busy}
        onClick={() => {
          setBusy(true);
          setFailed(null);
          run()
            .catch((caught: unknown) => setFailed(problem(caught)))
            .finally(() => setBusy(false));
        }}
      >
        Invite again
      </button>
      <Problem text={failed} />
    </>
  );
}

type Values = { name: string; email?: string; role: Role; ends_in_days: number | null; keep_end?: boolean };

function PersonForm({
  title,
  person,
  button,
  onSave,
  onCancel,
}: {
  title?: string;
  person?: Person;
  button: string;
  onSave: (values: Values) => Promise<void>;
  onCancel?: () => void;
}) {
  const [name, setName] = useState(person?.name ?? '');
  const [email, setEmail] = useState('');
  const [role, setRole] = useState<Role>(person?.role ?? 'SUPPORT');
  const [days, setDays] = useState(person?.ends_at ? 'keep' : '');
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setFailed(null);
    try {
      await onSave({
        name: name.trim(),
        role,
        ends_in_days: days && days !== 'keep' ? Number(days) : null,
        ...(person ? { keep_end: days === 'keep' } : { email: email.trim() }),
      });
      if (!person) {
        setName('');
        setEmail('');
        setRole('SUPPORT');
        setDays('');
      }
    } catch (caught) {
      setFailed(problem(caught));
    } finally {
      setBusy(false);
    }
  }

  const form = (
    <form onSubmit={(event) => void save(event)} data-testid={person ? 'person-form' : 'invite-form'}>
      <div className={person ? undefined : 'admin__fields'}>
        <Field label="Name">
          <input className="input" value={name} maxLength={80} required autoComplete="off" onChange={(event) => setName(event.target.value)} data-testid="person-name" />
        </Field>
        {person ? null : (
          <Field label="E-mail address">
            <input className="input" type="email" value={email} maxLength={254} required autoComplete="off" onChange={(event) => setEmail(event.target.value)} data-testid="person-email" />
          </Field>
        )}
        <Field label="Access ends">
          <select className="input" value={days} onChange={(event) => setDays(event.target.value)} data-testid="person-ends">
            {person?.ends_at ? <option value="keep">As it is: {when(person.ends_at)}</option> : null}
            <option value="">No end date</option>
            <option value="7">In 7 days</option>
            <option value="30">In 30 days</option>
            <option value="90">In 90 days</option>
          </select>
        </Field>
        <Field label="Role" hint={ROLES[role]}>
          <select className="input" value={role} onChange={(event) => setRole(event.target.value as Role)} data-testid="person-role">
            {(Object.keys(ROLES) as Role[]).map((code) => (
              <option key={code} value={code}>
                {code}
              </option>
            ))}
          </select>
        </Field>
      </div>
      <div className="admin__row">
        <button type="submit" className="btn btn--primary btn--sm" disabled={busy} data-testid="person-save">
          {button}
        </button>
        {onCancel ? (
          <button type="button" className="btn btn--ghost btn--sm" disabled={busy} onClick={onCancel}>
            Cancel
          </button>
        ) : null}
      </div>
      <Problem text={failed} />
    </form>
  );
  if (!title) return form;
  return (
    <section className="card card__body">
      <h2>{title}</h2>
      {form}
    </section>
  );
}
