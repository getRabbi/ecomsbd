'use client';

import { useEffect, useState } from 'react';

import { useAdmin } from '@/components/admin/AdminConsole';
import { Chip, List, PageHead, ShopLink } from '@/components/admin/parts';
import { LogoLoader } from '@/components/Loader';
import { type Decision, type EarlyAccessRow } from '@/lib/admin-api';
import { safeHref } from '@/lib/admin-links';
import { when } from '@/lib/admin-promos';

/**
 * Pilot prep: the creator waitlist and early-access requests, for support.
 * Approve lets that person create a creator Studio at once (no restart);
 * Decline keeps sign-up closed for them. "Mark as test" keeps a release or
 * pilot test workspace out of metrics. Every action is audited by the API.
 */

type Status = 'PENDING' | 'APPROVED' | 'DECLINED' | 'ALL';

const STATUSES: Status[] = ['PENDING', 'APPROVED', 'DECLINED', 'ALL'];
const FEATURES: { value: string; label: string }[] = [
  { value: 'creator', label: 'Creator waitlist' },
  { value: '', label: 'Every feature' },
];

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
  const { call, can } = useAdmin();
  const [status, setStatus] = useState<Status>('PENDING');
  const [feature, setFeature] = useState('creator');
  const [rows, setRows] = useState<EarlyAccessRow[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [reason, setReason] = useState('Release or pilot test account');

  async function load(nextStatus: Status, nextFeature: string) {
    setLoading(true);
    setError(null);
    try {
      const query = new URLSearchParams({ status: nextStatus });
      if (nextFeature) {
        query.set('feature', nextFeature);
      }
      const result = await call<{ items: EarlyAccessRow[] }>(`/early-access?${query}`);
      setRows(result.items);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void Promise.resolve().then(() => load(status, feature));
    // Once, when the page opens; every filter loads for itself.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [call]);

  function filter(nextStatus: Status, nextFeature: string) {
    setStatus(nextStatus);
    setFeature(nextFeature);
    void load(nextStatus, nextFeature);
  }

  function replace(row: EarlyAccessRow) {
    setRows((current) => current?.map((item) => (item.id === row.id ? row : item)) ?? null);
  }

  async function decide(row: EarlyAccessRow, approve: boolean) {
    setBusy(row.id);
    setError(null);
    setNotice(null);
    try {
      const result = await call<Decision>(`/early-access/${row.id}/${approve ? 'approve' : 'decline'}`, {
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
    setBusy(tenantId);
    setError(null);
    setNotice(null);
    try {
      const result = await call<{ name: string; is_test: boolean }>(`/tenants/${tenantId}/test`, {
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

  const canDecide = can('admin.pilot_manage');
  return (
    <>
      <PageHead title="Early access" hint="People who asked to try a part that is not open to everyone." />
      <section className="card card__body">
      <div className="admin__row">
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
        <button type="button" className="btn btn--ghost" disabled={loading} onClick={() => void load(status, feature)}>
          Refresh
        </button>
      </div>
      {!canDecide ? <p className="formerror">Your role cannot decide requests (needs admin.pilot_manage).</p> : null}
      {error ? (
        <p className="formerror" role="alert">
          {error}
        </p>
      ) : null}
      {notice ? (
        <p className="admin__done" role="status" data-testid="admin-notice">
          {notice}
        </p>
      ) : null}
      {rows === null || loading ? (
        <LogoLoader label="Loading…" />
      ) : (
        <List
          rows={rows}
          rowKey={(row) => row.id}
          rowTestId={() => 'early-access-row'}
          empty="No requests here."
          testId="early-access-table"
          columns={[
            {
              head: 'Person',
              wide: true,
              cell: (row) => (
                <>
                  <strong>{row.name ?? 'No name'}</strong>
                  <div className="card__hint">{row.email ?? 'no e-mail'}</div>
                </>
              ),
            },
            { head: 'Asks for', cell: (row) => (row.feature === 'creator' ? 'a creator Studio' : row.feature) },
            {
              head: 'Channels',
              wide: true,
              cell: (row) =>
                row.channel_links.length === 0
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
                    }),
            },
            { head: 'Requested', cell: (row) => when(row.requested_at) },
            {
              head: 'State',
              cell: (row) => (
                <>
                  <Chip tone={row.status === 'APPROVED' ? 'good' : row.status === 'DECLINED' ? 'bad' : 'warn'}>{row.status.toLowerCase()}</Chip>
                  {row.decided_by ? (
                    <div className="card__hint">
                      {row.decided_by}, {when(row.decided_at)}
                    </div>
                  ) : null}
                </>
              ),
            },
            {
              head: 'Has',
              cell: (row) =>
                row.workspaces.length === 0
                  ? '—'
                  : row.workspaces.map((space) => (
                      <div key={space.tenant_id}>
                        <ShopLink id={space.tenant_id} name={space.name} sub={`${space.kind.toLowerCase()}${space.is_test ? ', test account' : ''}`} />
                        {canDecide ? (
                          <button type="button" className="linkbtn" disabled={busy !== null || reason.trim().length < 3} onClick={() => void markTest(row, space.tenant_id, !space.is_test)} data-testid="early-access-mark-test">
                            {space.is_test ? 'Not a test account' : 'Mark as test'}
                          </button>
                        ) : null}
                      </div>
                    )),
            },
            {
              head: '',
              cell: (row) =>
                row.decidable && canDecide ? (
                  <div className="admin__row">
                    <button type="button" className="btn btn--primary btn--sm" disabled={busy !== null || row.status === 'APPROVED'} onClick={() => void decide(row, true)} data-testid="early-access-approve">
                      Approve
                    </button>
                    <button type="button" className="btn btn--ghost btn--sm" disabled={busy !== null || row.status === 'DECLINED'} onClick={() => void decide(row, false)} data-testid="early-access-decline">
                      Decline
                    </button>
                  </div>
                ) : (
                  <span className="card__hint">{row.decidable ? '' : 'Opens per shop (flags)'}</span>
                ),
            },
          ]}
        />
      )}
      </section>
    </>
  );
}
