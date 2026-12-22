'use client';

import { useState } from 'react';

import { Problem, useAdminData } from '@/components/admin/AdminConsole';
import { LogoLoader } from '@/components/Loader';
import { when } from '@/lib/admin-promos';

/** Support cases, newest first: feedback from the apps, and what the system asks a person to check. */

type Case = {
  id: string;
  reference: string;
  tenant_id: string | null;
  case_type: string;
  severity: 'LOW' | 'NORMAL' | 'HIGH' | 'CRITICAL';
  status: string;
  subject: string;
  detail: string | null;
  assigned_to: string | null;
  resolution: string | null;
  created_at: string;
  resolved_at: string | null;
};

const STATUS = {
  OPEN: 'Open',
  INVESTIGATING: 'Being looked at',
  WAITING_ON_SELLER: 'Waiting for the seller',
  WAITING_ON_PROVIDER: 'Waiting for a provider',
  RESOLVED: 'Solved',
  CLOSED: 'Closed',
} as Record<string, string>;

export default function SupportPage() {
  const [status, setStatus] = useState('OPEN');
  const { data, error } = useAdminData<Case[]>(`/support-cases?limit=100${status ? `&status=${status}` : ''}`);
  return (
    <>
      <header className="admin__head">
        <h1>Support cases</h1>
      </header>
      <section className="card card__body">
        <label className="field" style={{ maxWidth: 260 }}>
          <span className="field__label">Show</span>
          <select className="input" value={status} onChange={(event) => setStatus(event.target.value)} data-testid="case-status">
            <option value="">All</option>
            {Object.entries(STATUS).map(([code, name]) => (
              <option key={code} value={code}>
                {name}
              </option>
            ))}
          </select>
        </label>
        {!data ? (
          error ? <Problem text={error} /> : <LogoLoader label="Loading…" />
        ) : data.length === 0 ? (
          <p className="card__hint">No case here.</p>
        ) : (
          <div className="tablewrap">
            <table className="table" data-testid="support-cases">
              <thead>
                <tr>
                  <th>Case</th>
                  <th>What</th>
                  <th>State</th>
                  <th>Opened</th>
                </tr>
              </thead>
              <tbody>
                {data.map((row) => (
                  <tr key={row.id}>
                    <td>
                      {row.reference}
                      <div className="table__sub">{row.case_type}</div>
                    </td>
                    <td className="admin__wrap">
                      <strong>{row.subject}</strong>
                      {row.detail ? <div style={{ whiteSpace: 'pre-wrap' }}>{row.detail}</div> : null}
                      <div className="table__sub">{row.tenant_id ?? 'no shop'}</div>
                      {row.resolution ? <div className="table__sub">Solved: {row.resolution}</div> : null}
                    </td>
                    <td>
                      <span className={row.severity === 'HIGH' || row.severity === 'CRITICAL' ? 'chip chip--warn' : 'chip chip--neutral'}>{STATUS[row.status] ?? row.status}</span>
                      {row.assigned_to ? <div className="table__sub">{row.assigned_to}</div> : null}
                    </td>
                    <td>{when(row.created_at)}</td>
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
