'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';

import { useAdmin } from '@/components/admin/AdminConsole';
import { Chip, List, PageHead, ShopLink, type Tone } from '@/components/admin/parts';
import { LogoLoader } from '@/components/Loader';
import { type AccessDecision, type AccessRow } from '@/lib/admin-api';
import { safeHref } from '@/lib/admin-links';
import { when } from '@/lib/admin-promos';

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

const TONE: Record<AccessRow['status'], Tone> = { APPROVED: 'good', DECLINED: 'bad', REQUESTED: 'warn', NONE: 'neutral' };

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
  const { call, can, href } = useAdmin();
  const [filters, setFilters] = useState<Filters>(START);
  const [rows, setRows] = useState<AccessRow[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [reasons, setReasons] = useState<Record<string, string>>({});

  async function load(next: Filters) {
    setLoading(true);
    setError(null);
    try {
      const query = new URLSearchParams({ kind: next.kind, status: next.status, min_channels: next.minChannels || '0' });
      if (next.complete) query.set('complete', next.complete);
      if (next.invited) query.set('invited', next.invited);
      if (next.test) query.set('test', next.test);
      const result = await call<{ items: AccessRow[] }>(`/access-requests?${query}`);
      setRows(result.items);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void Promise.resolve().then(() => load(filters));
    // Once, when the page opens; every filter loads for itself.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [call]);

  function change(next: Partial<Filters>) {
    const merged = { ...filters, ...next };
    setFilters(merged);
    void load(merged);
  }

  async function decide(row: AccessRow, approve: boolean) {
    if (!row.tenant_id) return;
    const reason = (reasons[row.tenant_id] ?? '').trim();
    if (!approve && reason.length < 3) {
      setError('Write what needs to change (it is sent to them).');
      return;
    }
    setBusy(row.tenant_id);
    setError(null);
    setNotice(null);
    try {
      const result = await call<AccessDecision>(`/access-requests/${row.tenant_id}/${approve ? 'verify' : 'request-changes'}`, {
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

  const canDecide = can('admin.pilot_manage');
  return (
    <>
      <PageHead title="Verification" hint="Shops and creators that sent their account in. A verified account can use the creator network." />
      <section className="card card__body">
      <div className="admin__row">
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
        <button type="button" className="btn btn--ghost" disabled={loading} onClick={() => void load(filters)}>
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
          rowKey={(row) => row.tenant_id ?? row.request_id ?? ''}
          rowTestId={() => 'access-row'}
          empty="No requests here."
          testId="access-table"
          columns={[
            {
              head: 'Workspace',
              wide: true,
              cell: (row) => (
                <ShopLink
                  id={row.tenant_id}
                  name={row.name ?? '—'}
                  sub={
                    <>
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
                    </>
                  }
                />
              ),
            },
            {
              head: 'Owner',
              cell: (row) => (
                <>
                  {row.owner.name ?? '—'}
                  {row.owner.email ? <div className="card__hint">{row.owner.email}</div> : null}
                </>
              ),
            },
            {
              head: 'Note and links',
              wide: true,
              cell: (row) => (
                <>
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
                </>
              ),
            },
            {
              head: 'Checklist',
              wide: true,
              cell: (row) =>
                row.missing ? (
                  <span data-testid="access-missing">
                    {row.missing.length ? `missing: ${row.missing.join(', ')}` : 'done'}
                    {row.kind === 'CREATOR' ? ` · ${row.channels} channel(s)` : ''}
                  </span>
                ) : (
                  '—'
                ),
            },
            { head: 'Invited by', cell: (row) => (row.invited_by ? <ShopLink id={row.invited_by.tenant_id} name={row.invited_by.name} /> : '—') },
            { head: 'Submitted', cell: (row) => when(row.requested_at) },
            {
              head: 'State',
              wide: true,
              cell: (row) => (
                <>
                  <Chip tone={TONE[row.status]}>{STATE[row.status]}</Chip>
                  {row.decided_by ? (
                    <div className="card__hint">
                      {row.decided_by}, {when(row.decided_at)}
                    </div>
                  ) : null}
                  {row.reason ? <div className="card__hint">{row.reason}</div> : null}
                </>
              ),
            },
            {
              head: '',
              cell: (row) =>
                row.source === 'workspace' && row.tenant_id && canDecide ? (
                  <div className="admin__ask">
                    <input
                      className="input"
                      placeholder="What to change (needed to ask for changes)"
                      aria-label={`What ${row.name ?? 'they'} must change`}
                      maxLength={300}
                      value={reasons[row.tenant_id] ?? ''}
                      onChange={(event) => setReasons({ ...reasons, [row.tenant_id!]: event.target.value })}
                      data-testid="access-reason"
                    />
                    <div className="admin__row">
                      <button type="button" className="btn btn--primary btn--sm" disabled={busy !== null || row.status === 'APPROVED'} onClick={() => void decide(row, true)} data-testid="access-approve">
                        Verify
                      </button>
                      <button type="button" className="btn btn--ghost btn--sm" disabled={busy !== null || row.status === 'DECLINED'} onClick={() => void decide(row, false)} data-testid="access-decline">
                        Ask for changes
                      </button>
                    </div>
                  </div>
                ) : row.source === 'waitlist' ? (
                  <Link className="linkbtn" href={href('/early-access')}>
                    Decide on Early access
                  </Link>
                ) : null,
            },
          ]}
        />
      )}
      </section>
    </>
  );
}
