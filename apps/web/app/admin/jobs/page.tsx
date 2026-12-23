'use client';

import { useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import { Chip, List, Loaded, PageHead, Panel, ShopLink } from '@/components/admin/parts';
import { ReasonAction } from '@/components/admin/ReasonAction';
import { when } from '@/lib/admin-promos';

/**
 * Work that failed: background jobs that gave up after their last try (each can go back on
 * the queue), and billing messages from Google Play or bKash that were refused or broke.
 */

type Job = { id: string; topic: string; tenant_id: string | null; shop_name: string | null; attempts: number; error: string; created_at: string };
type Hook = { id: string; provider: string; state: 'FAILED' | 'REJECTED'; event_type: string | null; tenant_id: string | null; shop_name: string | null; delivery_count: number; error: string | null; received_at: string };

export default function JobsPage() {
  return (
    <>
      <PageHead title="Failed jobs" />
      <Jobs />
      <Webhooks />
    </>
  );
}

function Jobs() {
  const admin = useAdmin();
  const jobs = useAdminData<Job[]>('/ops/jobs?limit=100');
  const canRetry = admin.can('admin.repair_run');
  return (
    <Panel title="Background jobs that gave up" hint="Look at the error first: a job that failed for a reason that is still there fails again.">
      <Loaded from={jobs}>
        {(rows) => (
          <List
            rows={rows}
            rowKey={(job) => job.id}
            empty="None. Every job finished or is still being tried."
            testId="failed-jobs"
            columns={[
              {
                head: 'Job',
                wide: true,
                cell: (job) => (
                  <>
                    <code>{job.topic}</code>
                    {job.tenant_id ? (
                      <div>
                        <ShopLink id={job.tenant_id} name={job.shop_name} />
                      </div>
                    ) : null}
                  </>
                ),
              },
              { head: 'Tries', num: true, cell: (job) => job.attempts },
              { head: 'Last error', wide: true, cell: (job) => job.error || '—' },
              { head: 'From', cell: (job) => when(job.created_at) },
              {
                head: '',
                cell: (job) =>
                  canRetry ? (
                    <ReasonAction
                      label="Try again"
                      testId="job-retry"
                      run={async (reason) => {
                        await admin.call('/repairs/retry_outbox_event', { method: 'POST', body: { reason, target_id: job.id, idempotency_key: crypto.randomUUID() } });
                        jobs.reload();
                      }}
                    />
                  ) : null,
              },
            ]}
          />
        )}
      </Loaded>
    </Panel>
  );
}

function Webhooks() {
  const hooks = useAdminData<Hook[]>('/ops/webhooks?limit=100');
  return (
    <Panel title="Billing messages refused or broken" hint="Google Play and bKash send these. A refused one had no valid signature. There is no retry here: the sender tries again by itself.">
      <Loaded from={hooks}>
        {(rows) => (
          <List
            rows={rows}
            rowKey={(hook) => hook.id}
            empty="None."
            testId="failed-webhooks"
            columns={[
              {
                head: 'From',
                cell: (hook) => (
                  <>
                    {hook.provider}
                    <div className="table__sub">{hook.event_type ?? 'unknown event'}</div>
                    {hook.tenant_id ? <ShopLink id={hook.tenant_id} name={hook.shop_name} /> : null}
                  </>
                ),
              },
              {
                head: 'State',
                cell: (hook) => (
                  <>
                    <Chip tone="warn">{hook.state === 'REJECTED' ? 'Refused' : 'Broke'}</Chip>
                    {hook.delivery_count > 1 ? <div className="table__sub">{hook.delivery_count} times</div> : null}
                  </>
                ),
              },
              { head: 'Error', wide: true, cell: (hook) => hook.error ?? '—' },
              { head: 'Received', cell: (hook) => when(hook.received_at) },
            ]}
          />
        )}
      </Loaded>
    </Panel>
  );
}
