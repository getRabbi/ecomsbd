'use client';

import { useAdmin } from '@/components/admin/AdminConsole';
import { Chip, List, words, type Tone } from '@/components/admin/parts';
import { ReasonAction } from '@/components/admin/ReasonAction';
import { when } from '@/lib/admin-promos';

/** How the services the product depends on answered lately. */

export type Health = {
  kind: string;
  provider: string;
  capability: string;
  state: string;
  last_error_code: string | null;
  last_error_at: string | null;
  last_success_at: string | null;
  /** Not CLOSED: too many errors, so we do not call it now. */
  breaker_state: string;
  own: boolean;
};

const TONE: Record<string, Tone> = { HEALTHY: 'good', DEGRADED: 'warn', NEEDS_RECONNECT: 'bad', DOWN: 'bad' };

/** `shop`: whose own accounts are in the list. `onDone`: reads the list again after a repair. */
export function HealthTable({ rows, shop, onDone }: { rows: Health[]; shop?: string; onDone?: () => void }) {
  const { can, call } = useAdmin();
  return (
    <List
      rows={rows}
      rowKey={(row) => `${row.kind}-${row.provider}-${row.capability}-${row.own}`}
      empty="No service was used yet."
      testId="health"
      columns={[
        {
          head: 'Service',
          cell: (row) => (
            <>
              <strong>{words(row.provider)}</strong>
              <div className="table__sub">{words(row.capability)}</div>
            </>
          ),
        },
        {
          head: 'State',
          cell: (row) => (
            <>
              <Chip tone={TONE[row.state] ?? 'neutral'}>{words(row.state)}</Chip>
              {row.breaker_state === 'CLOSED' ? null : (
                <>
                  <div className="table__sub">too many errors: we call it only now and then</div>
                  {onDone && can('admin.repair_run') ? (
                    <ReasonAction
                      label="Call it again"
                      warn="We call it for every order again. If it is still broken, it stops again by itself."
                      testId="health-reset"
                      run={async (reason) => {
                        await call('/repairs/refresh_provider_health', {
                          method: 'POST',
                          body: { reason, idempotency_key: crypto.randomUUID(), tenant_id: row.own ? shop : null, params: { provider: row.provider, capability: row.capability } },
                        });
                        onDone();
                      }}
                    />
                  ) : null}
                </>
              )}
            </>
          ),
        },
        { head: 'Last good answer', cell: (row) => when(row.last_success_at) },
        {
          head: 'Last error',
          cell: (row) =>
            row.last_error_at ? (
              <>
                {row.last_error_code ? words(row.last_error_code) : 'error'}
                <div className="table__sub">{when(row.last_error_at)}</div>
              </>
            ) : (
              '—'
            ),
        },
      ]}
    />
  );
}
