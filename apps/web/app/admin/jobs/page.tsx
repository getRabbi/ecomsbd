'use client';

import { Problem, useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import { ReasonAction } from '@/components/admin/ReasonAction';
import { LogoLoader } from '@/components/Loader';
import { when } from '@/lib/admin-promos';

/**
 * Work that failed: background jobs that gave up after their last try (each can go back on
 * the queue), and billing messages from Google Play or bKash that were refused or broke.
 */

type Job = { id: string; topic: string; tenant_id: string | null; attempts: number; error: string; created_at: string };
type Hook = { id: string; provider: string; state: 'FAILED' | 'REJECTED'; event_type: string | null; delivery_count: number; error: string | null; received_at: string };

export default function JobsPage() {
  return (
    <>
      <header className="admin__head">
        <h1>Failed jobs</h1>
      </header>
      <Jobs />
      <Webhooks />
    </>
  );
}

function Jobs() {
  const admin = useAdmin();
  const { data, error, reload } = useAdminData<Job[]>('/ops/jobs?limit=100');
  const canRetry = admin.can('admin.repair_run');
  return (
    <section className="card card__body">
      <h2>Background jobs that gave up</h2>
      {!data ? (
        error ? <Problem text={error} /> : <LogoLoader label="Loading…" />
      ) : data.length === 0 ? (
        <p className="card__hint">None. Every job finished or is still being tried.</p>
      ) : (
        <div className="tablewrap">
          <table className="table" data-testid="failed-jobs">
            <thead>
              <tr>
                <th>Job</th>
                <th>Tries</th>
                <th>Last error</th>
                <th>From</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {data.map((job) => (
                <tr key={job.id}>
                  <td className="admin__wrap">
                    <code>{job.topic}</code>
                    <div className="table__sub">{job.tenant_id ?? 'no shop'}</div>
                  </td>
                  <td>{job.attempts}</td>
                  <td className="admin__wrap">{job.error || '—'}</td>
                  <td>{when(job.created_at)}</td>
                  <td>
                    {canRetry ? (
                      <ReasonAction
                        label="Try again"
                        testId="job-retry"
                        run={async (reason) => {
                          await admin.call('/repairs/retry_outbox_event', { method: 'POST', body: { reason, target_id: job.id, idempotency_key: crypto.randomUUID() } });
                          reload();
                        }}
                      />
                    ) : null}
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

function Webhooks() {
  const { data, error } = useAdminData<Hook[]>('/ops/webhooks?limit=100');
  return (
    <section className="card card__body">
      <h2>Billing messages refused or broken</h2>
      <p className="card__hint">Google Play and bKash send these. A refused one had no valid signature. There is no retry here: the sender tries again by itself.</p>
      {!data ? (
        error ? <Problem text={error} /> : <LogoLoader label="Loading…" />
      ) : data.length === 0 ? (
        <p className="card__hint">None.</p>
      ) : (
        <div className="tablewrap">
          <table className="table" data-testid="failed-webhooks">
            <thead>
              <tr>
                <th>From</th>
                <th>State</th>
                <th>Error</th>
                <th>Received</th>
              </tr>
            </thead>
            <tbody>
              {data.map((hook) => (
                <tr key={hook.id}>
                  <td>
                    {hook.provider}
                    <div className="table__sub">{hook.event_type ?? 'unknown event'}</div>
                  </td>
                  <td>
                    <span className="chip chip--warn">{hook.state === 'REJECTED' ? 'Refused' : 'Broke'}</span>
                    {hook.delivery_count > 1 ? <div className="table__sub">{hook.delivery_count} times</div> : null}
                  </td>
                  <td className="admin__wrap">{hook.error ?? '—'}</td>
                  <td>{when(hook.received_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
