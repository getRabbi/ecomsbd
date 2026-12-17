'use client';

import { useState, type FormEvent } from 'react';

import { LogoLoader } from '@/components/Loader';
import { AdminApiError, adminRequest, type AccessDecision, type AccessRow } from '@/lib/admin-api';
import { safeHref } from '@/lib/admin-links';

/**
 * R2 R3 "Verification" (was "Access requests"): the one queue of shops and
 * creators that submitted their account. Filters: kind, state, test or real
 * accounts, profile completeness, connected channels, invited by a shop. Verify
 * or Ask for changes (what to change is required) takes effect on the next
 * request, with no restart; the API audits it and sends the email and the in-app
 * notice. Waitlist rows from before the personas release (people without a Studio
 * yet) are decided on the Early access page.
 */

type Kind = 'ALL' | 'SELLER' | 'CREATOR';
type Status = 'NONE' | 'REQUESTED' | 'APPROVED' | 'DECLINED' | 'ALL';
type Identity = { label: string; role: string; permissions: string[] };
type Filters = {
  kind: Kind;
  status: Status;
  test: '' | 'true' | 'false';
  complete: '' | 'true' | 'false';
  minChannels: string;
  invited: '' | 'true';
};

const START: Filters = { kind: 'ALL', status: 'REQUESTED', test: '', complete: '', minChannels: '0', invited: '' };

/** The verification state staff see for each `network_status`. */
const STATE: Record<Status, string> = {
  NONE: 'not submitted',
  REQUESTED: 'in review',
  APPROVED: 'verified',
  DECLINED: 'needs changes',
  ALL: 'all submitted',
};

function when(value: string | null | undefined): string {
  if (!value) return '';
  return new Date(value).toLocaleString('en-GB', { timeZone: 'Asia/Dhaka', dateStyle: 'medium', timeStyle: 'short' });
}

function chip(status: AccessRow['status']): string {
  return status === 'APPROVED'
    ? 'chip chip--good'
    : status === 'DECLINED'
      ? 'chip chip--bad'
      : status === 'NONE'
        ? 'chip'
        : 'chip chip--warn';
}

function emailNotice(outcome: string): string {
  switch (outcome) {
    case 'SENT':
      return 'email sent';
    case 'NOT_CONFIGURED':
      return 'no email sent (email transport not configured)';
    case 'NO_EMAIL':
      return 'no email on file';
    default:
      return `email ${outcome.toLowerCase()}`;
  }
}

export default function AccessRequestsPage() {
  const [token, setToken] = useState<string | null>(null);
  const [tokenInput, setTokenInput] = useState('');
  const [identity, setIdentity] = useState<Identity | null>(null);
  const [filters, setFilters] = useState<Filters>(START);
  const [rows, setRows] = useState<AccessRow[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [reasons, setReasons] = useState<Record<string, string>>({});

  async function load(useToken: string, next: Filters) {
    setLoading(true);
    setError(null);
    try {
      const query = new URLSearchParams({ kind: next.kind, status: next.status, min_channels: next.minChannels || '0' });
      if (next.complete) query.set('complete', next.complete);
      if (next.invited) query.set('invited', next.invited);
      if (next.test) query.set('test', next.test);
      const result = await adminRequest<{ items: AccessRow[] }>(useToken, `/access-requests?${query}`);
      setRows(result.items);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setLoading(false);
    }
  }

  async function signIn(event: FormEvent) {
    event.preventDefault();
    const candidate = tokenInput.trim();
    if (!candidate) return;
    setError(null);
    try {
      const me = await adminRequest<Identity>(candidate, '/me');
      setIdentity(me);
      setToken(candidate);
      setTokenInput('');
      await load(candidate, filters);
    } catch (caught) {
      setError(caught instanceof AdminApiError && caught.status === 401 ? 'That admin token was not accepted.' : String(caught));
    }
  }

  function change(next: Partial<Filters>) {
    const merged = { ...filters, ...next };
    setFilters(merged);
    if (token) void load(token, merged);
  }

  async function decide(row: AccessRow, approve: boolean) {
    if (!token || !row.tenant_id) return;
    const reason = (reasons[row.tenant_id] ?? '').trim();
    if (!approve && reason.length < 3) {
      setError('Write what needs to change (it is sent to them).');
      return;
    }
    setBusy(row.tenant_id);
    setError(null);
    setNotice(null);
    try {
      const result = await adminRequest<AccessDecision>(token, `/access-requests/${row.tenant_id}/${approve ? 'verify' : 'request-changes'}`, {
        method: 'POST',
        body: reason ? { reason } : {},
      });
      setRows((current) => current?.map((item) => (item.tenant_id === row.tenant_id ? { ...item, status: result.status, reason: result.reason } : item)) ?? null);
      setNotice(
        !result.changed
          ? `${result.name} was already ${STATE[result.status]}.`
          : `${result.name} ${approve ? 'verified' : 'asked for changes'}: in-app notice ${result.notice.in_app ? 'sent' : 'not sent'}, ${emailNotice(result.notice.email)}.`,
      );
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setBusy(null);
    }
  }

  if (!token) {
    return (
      <section className="card" style={{ maxWidth: 480, margin: '64px auto' }}>
        <h1 style={{ marginTop: 0 }}>Verification</h1>
        <p className="card__hint">Admin console. Sign in with your admin token; it stays in this tab only.</p>
        <form className="form" onSubmit={(event) => void signIn(event)}>
          <label className="field">
            <span className="field__label">Admin token</span>
            <input
              className="input"
              type="password"
              autoComplete="off"
              value={tokenInput}
              onChange={(event) => setTokenInput(event.target.value)}
              data-testid="admin-token"
            />
          </label>
          <button className="btn btn--primary" type="submit" data-testid="admin-sign-in">
            Sign in
          </button>
        </form>
        {error ? (
          <p className="formerror" role="alert">
            {error}
          </p>
        ) : null}
      </section>
    );
  }

  const canDecide = identity?.permissions.includes('admin.pilot_manage') ?? false;
  return (
    <section>
      <header style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 16, flexWrap: 'wrap' }}>
        <h1 style={{ margin: 0 }}>Verification</h1>
        <span className="card__hint">
          {identity?.label} · {identity?.role}{' '}
          <a className="linkbtn" href="/admin/early-access">
            Early access
          </a>{' '}
          <button
            type="button"
            className="linkbtn"
            onClick={() => {
              setToken(null);
              setIdentity(null);
              setRows(null);
            }}
          >
            Sign out
          </button>
        </span>
      </header>
      <div className="toolbar" style={{ margin: '16px 0', display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'end' }}>
        <label className="field">
          <span className="field__label">Kind</span>
          <select className="input" value={filters.kind} onChange={(event) => change({ kind: event.target.value as Kind })} data-testid="access-kind">
            <option value="ALL">shops and creators</option>
            <option value="SELLER">shops</option>
            <option value="CREATOR">creators</option>
          </select>
        </label>
        <label className="field">
          <span className="field__label">State</span>
          <select className="input" value={filters.status} onChange={(event) => change({ status: event.target.value as Status })} data-testid="access-status">
            {(['REQUESTED', 'DECLINED', 'APPROVED', 'NONE', 'ALL'] as const).map((value) => (
              <option key={value} value={value}>
                {STATE[value]}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span className="field__label">Accounts</span>
          <select className="input" value={filters.test} onChange={(event) => change({ test: event.target.value as Filters['test'] })} data-testid="access-test">
            <option value="">test and real</option>
            <option value="false">real only</option>
            <option value="true">test only</option>
          </select>
        </label>
        <label className="field">
          <span className="field__label">Profile</span>
          <select className="input" value={filters.complete} onChange={(event) => change({ complete: event.target.value as Filters['complete'] })}>
            <option value="">any</option>
            <option value="true">checklist complete</option>
            <option value="false">checklist incomplete</option>
          </select>
        </label>
        <label className="field">
          <span className="field__label">Connected channels (min)</span>
          <input
            className="input"
            inputMode="numeric"
            value={filters.minChannels}
            onChange={(event) => setFilters({ ...filters, minChannels: event.target.value.replace(/\D/g, '').slice(0, 2) })}
            onBlur={() => change({})}
            style={{ width: 90 }}
          />
        </label>
        <label className="choice">
          <input type="checkbox" checked={filters.invited === 'true'} onChange={(event) => change({ invited: event.target.checked ? 'true' : '' })} /> invited by
          a shop
        </label>
        <button type="button" className="btn btn--ghost" disabled={loading} onClick={() => void load(token, filters)}>
          Refresh
        </button>
      </div>
      {!canDecide ? <p className="formerror">This token cannot decide requests (needs admin.pilot_manage).</p> : null}
      {error ? (
        <p className="formerror" role="alert">
          {error}
        </p>
      ) : null}
      {notice ? (
        <p className="card__hint" role="status" data-testid="admin-notice">
          {notice}
        </p>
      ) : null}
      {rows === null || loading ? (
        <LogoLoader label="Loading…" />
      ) : rows.length === 0 ? (
        <p className="card__hint" data-testid="admin-empty">
          No requests here.
        </p>
      ) : (
        <div style={{ overflowX: 'auto' }}>
          <table className="table" data-testid="access-table">
            <thead>
              <tr>
                <th>Workspace</th>
                <th>Owner</th>
                <th>Note / links</th>
                <th>Checklist</th>
                <th>Invited by</th>
                <th>Submitted</th>
                <th>Status</th>
                <th>Decide</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => {
                const key = row.tenant_id ?? row.request_id ?? '';
                return (
                  <tr key={key} data-testid="access-row" data-name={row.name ?? ''} data-kind={row.kind}>
                    <td>
                      <strong>{row.name ?? '—'}</strong>
                      <div className="card__hint">
                        {row.kind === 'CREATOR' ? 'creator' : 'shop'}
                        {row.is_test ? (
                          <>
                            {' '}
                            <span className="chip chip--warn" data-testid="access-test-marker">
                              TEST
                            </span>
                          </>
                        ) : null}
                        {row.source === 'waitlist' ? ' · waitlist (no Studio yet)' : ''}
                      </div>
                    </td>
                    <td>
                      {row.owner.name ?? '—'}
                      {row.owner.email ? <div className="card__hint">{row.owner.email}</div> : null}
                    </td>
                    <td style={{ maxWidth: 260 }}>
                      {row.note ? <div>{row.note}</div> : null}
                      {(row.channel_links ?? []).map((link) => {
                        const href = safeHref(link);
                        return (
                          <div key={link}>
                            {href ? (
                              <a href={href} target="_blank" rel="noopener noreferrer nofollow">
                                {link}
                              </a>
                            ) : (
                              link
                            )}
                          </div>
                        );
                      })}
                      {!row.note && !(row.channel_links ?? []).length ? '—' : null}
                    </td>
                    <td>
                      {row.missing ? (
                        <div className="card__hint" data-testid="access-missing">
                          {row.missing.length ? `missing: ${row.missing.join(', ')}` : 'checklist done ✓'}
                          {row.kind === 'CREATOR' ? ` · ${row.channels} channel(s)` : ''}
                        </div>
                      ) : (
                        '—'
                      )}
                    </td>
                    <td>{row.invited_by?.name ?? '—'}</td>
                    <td>{when(row.requested_at)}</td>
                    <td>
                      <span className={chip(row.status)}>{STATE[row.status]}</span>
                      {row.decided_by ? (
                        <div className="card__hint">
                          {row.decided_by}, {when(row.decided_at)}
                        </div>
                      ) : null}
                      {row.reason ? <div className="card__hint">{row.reason}</div> : null}
                    </td>
                    <td>
                      {row.source === 'workspace' && row.tenant_id && canDecide ? (
                        <div style={{ display: 'grid', gap: 6, minWidth: 220 }}>
                          <input
                            className="input"
                            placeholder="What to change (needed to ask for changes)"
                            maxLength={300}
                            value={reasons[row.tenant_id] ?? ''}
                            onChange={(event) => setReasons({ ...reasons, [row.tenant_id!]: event.target.value })}
                            data-testid="access-reason"
                          />
                          <div style={{ display: 'flex', gap: 8 }}>
                            <button
                              type="button"
                              className="btn btn--primary btn--sm"
                              disabled={busy !== null || row.status === 'APPROVED'}
                              onClick={() => void decide(row, true)}
                              data-testid="access-approve"
                            >
                              Verify
                            </button>
                            <button
                              type="button"
                              className="btn btn--ghost btn--sm"
                              disabled={busy !== null || row.status === 'DECLINED'}
                              onClick={() => void decide(row, false)}
                              data-testid="access-decline"
                            >
                              Ask for changes
                            </button>
                          </div>
                        </div>
                      ) : row.source === 'waitlist' ? (
                        <a className="linkbtn" href="/admin/early-access">
                          Decide on Early access
                        </a>
                      ) : null}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
