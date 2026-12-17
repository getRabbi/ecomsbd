'use client';

import { useState, type FormEvent } from 'react';

import { LogoLoader } from '@/components/Loader';
import { AdminApiError, adminRequest, type Decision, type EarlyAccessRow } from '@/lib/admin-api';
import { safeHref } from '@/lib/admin-links';

/**
 * Pilot prep: the creator waitlist and early-access requests, for support.
 * Approve lets that person create a creator Studio at once (no restart);
 * Decline keeps sign-up closed for them. "Mark as test" keeps a release or
 * pilot test workspace out of metrics. Every action is audited by the API.
 */

type Status = 'PENDING' | 'APPROVED' | 'DECLINED' | 'ALL';
type Identity = { label: string; role: string; permissions: string[] };

const STATUSES: Status[] = ['PENDING', 'APPROVED', 'DECLINED', 'ALL'];
const FEATURES: { value: string; label: string }[] = [
  { value: 'creator', label: 'Creator waitlist' },
  { value: '', label: 'Every feature' },
];

function when(value: string | null): string {
  if (!value) {
    return '';
  }
  return new Date(value).toLocaleString('en-GB', { timeZone: 'Asia/Dhaka', dateStyle: 'medium', timeStyle: 'short' });
}

function chip(status: EarlyAccessRow['status']): string {
  return status === 'APPROVED' ? 'chip chip--good' : status === 'DECLINED' ? 'chip chip--bad' : 'chip chip--warn';
}

function emailNotice(outcome: string): string {
  switch (outcome) {
    case 'SENT':
      return 'approval email sent';
    case 'NOT_CONFIGURED':
      return 'no email sent (email transport not configured)';
    case 'NO_EMAIL':
      return 'no email on the account';
    case 'NOT_SENT':
      return 'no email';
    default:
      return `email: ${outcome}`;
  }
}

export default function EarlyAccessAdminPage() {
  const [tokenInput, setTokenInput] = useState('');
  const [token, setToken] = useState<string | null>(null);
  const [identity, setIdentity] = useState<Identity | null>(null);
  const [status, setStatus] = useState<Status>('PENDING');
  const [feature, setFeature] = useState('creator');
  const [rows, setRows] = useState<EarlyAccessRow[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [reason, setReason] = useState('Release or pilot test account');

  async function load(useToken: string, nextStatus: Status, nextFeature: string) {
    setLoading(true);
    setError(null);
    try {
      const query = new URLSearchParams({ status: nextStatus });
      if (nextFeature) {
        query.set('feature', nextFeature);
      }
      const result = await adminRequest<{ items: EarlyAccessRow[] }>(useToken, `/early-access?${query}`);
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
    if (!candidate) {
      return;
    }
    setError(null);
    try {
      const me = await adminRequest<Identity>(candidate, '/me');
      setIdentity(me);
      setToken(candidate);
      setTokenInput('');
      await load(candidate, status, feature);
    } catch (caught) {
      setError(caught instanceof AdminApiError && caught.status === 401 ? 'That admin token was not accepted.' : String(caught));
    }
  }

  function signOut() {
    setToken(null);
    setIdentity(null);
    setRows(null);
    setNotice(null);
  }

  function filter(nextStatus: Status, nextFeature: string) {
    setStatus(nextStatus);
    setFeature(nextFeature);
    if (token) {
      void load(token, nextStatus, nextFeature);
    }
  }

  function replace(row: EarlyAccessRow) {
    setRows((current) => current?.map((item) => (item.id === row.id ? row : item)) ?? null);
  }

  async function decide(row: EarlyAccessRow, approve: boolean) {
    if (!token) {
      return;
    }
    setBusy(row.id);
    setError(null);
    setNotice(null);
    try {
      const result = await adminRequest<Decision>(token, `/early-access/${row.id}/${approve ? 'approve' : 'decline'}`, {
        method: 'POST',
        body: {},
      });
      replace(result);
      const who = result.email ?? result.name ?? result.user_id;
      setNotice(
        !result.changed
          ? `${who} was already ${result.status.toLowerCase()}.`
          : approve
            ? `${who} approved: they can create a Studio now (in the app), ${emailNotice(result.notice.email)}.`
            : `${who} declined.`,
      );
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setBusy(null);
    }
  }

  async function markTest(row: EarlyAccessRow, tenantId: string, isTest: boolean) {
    if (!token) {
      return;
    }
    setBusy(tenantId);
    setError(null);
    setNotice(null);
    try {
      const result = await adminRequest<{ name: string; is_test: boolean }>(token, `/tenants/${tenantId}/test`, {
        method: 'PUT',
        body: { is_test: isTest, reason },
      });
      replace({
        ...row,
        workspaces: row.workspaces.map((space) => (space.tenant_id === tenantId ? { ...space, is_test: result.is_test } : space)),
      });
      setNotice(`${result.name}: ${result.is_test ? 'marked as a test account' : 'no longer a test account'}.`);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setBusy(null);
    }
  }

  if (!token) {
    return (
      <section className="card" style={{ maxWidth: 480, margin: '64px auto' }}>
        <h1 style={{ marginTop: 0 }}>Early access</h1>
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
        <h1 style={{ margin: 0 }}>Early access</h1>
        <span className="card__hint">
          {identity?.label} · {identity?.role}{' '}
          <button type="button" className="linkbtn" onClick={signOut}>
            Sign out
          </button>
        </span>
      </header>
      <div className="toolbar" style={{ margin: '16px 0', display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'end' }}>
        <label className="field">
          <span className="field__label">Status</span>
          <select className="input" value={status} onChange={(event) => filter(event.target.value as Status, feature)} data-testid="admin-status">
            {STATUSES.map((value) => (
              <option key={value} value={value}>
                {value.toLowerCase()}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span className="field__label">Requests</span>
          <select className="input" value={feature} onChange={(event) => filter(status, event.target.value)}>
            {FEATURES.map((option) => (
              <option key={option.label} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
        <label className="field" style={{ minWidth: 280 }}>
          <span className="field__label">Reason for test marks (audited)</span>
          <input className="input" value={reason} maxLength={200} onChange={(event) => setReason(event.target.value)} />
        </label>
        <button type="button" className="btn btn--ghost" disabled={loading} onClick={() => void load(token, status, feature)}>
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
          <table className="table" data-testid="early-access-table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Email</th>
                <th>Feature</th>
                <th>Channel links</th>
                <th>Requested</th>
                <th>Status</th>
                <th>Actions</th>
                <th>Workspaces</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id} data-testid="early-access-row" data-email={row.email ?? ''}>
                  <td>{row.name ?? '—'}</td>
                  <td>{row.email ?? '—'}</td>
                  <td>{row.feature}</td>
                  <td>
                    {row.channel_links.length === 0
                      ? '—'
                      : row.channel_links.map((link) => {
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
                  </td>
                  <td>{when(row.requested_at)}</td>
                  <td>
                    <span className={chip(row.status)}>{row.status.toLowerCase()}</span>
                    {row.decided_by ? (
                      <div className="card__hint">
                        {row.decided_by}, {when(row.decided_at)}
                      </div>
                    ) : null}
                  </td>
                  <td>
                    {row.decidable && canDecide ? (
                      <div style={{ display: 'flex', gap: 8 }}>
                        <button
                          type="button"
                          className="btn btn--primary btn--sm"
                          disabled={busy !== null || row.status === 'APPROVED'}
                          onClick={() => void decide(row, true)}
                          data-testid="early-access-approve"
                        >
                          Approve
                        </button>
                        <button
                          type="button"
                          className="btn btn--ghost btn--sm"
                          disabled={busy !== null || row.status === 'DECLINED'}
                          onClick={() => void decide(row, false)}
                          data-testid="early-access-decline"
                        >
                          Decline
                        </button>
                      </div>
                    ) : (
                      <span className="card__hint">{row.decidable ? '' : 'Opens per shop (flags)'}</span>
                    )}
                  </td>
                  <td>
                    {row.workspaces.length === 0
                      ? '—'
                      : row.workspaces.map((space) => (
                          <div key={space.tenant_id} style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                            <span>
                              {space.name} ({space.kind.toLowerCase()})
                            </span>
                            {canDecide ? (
                              <button
                                type="button"
                                className="linkbtn"
                                disabled={busy !== null || reason.trim().length < 3}
                                onClick={() => void markTest(row, space.tenant_id, !space.is_test)}
                                data-testid="early-access-mark-test"
                              >
                                {space.is_test ? 'Test account: unmark' : 'Mark as test'}
                              </button>
                            ) : null}
                          </div>
                        ))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
