'use client';

import { useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import { Chip, List, Loaded } from '@/components/admin/parts';
import { ReasonAction } from '@/components/admin/ReasonAction';
import { FLAG_GROUPS, flagHelp } from '@/lib/admin-flags';
import { when } from '@/lib/admin-promos';

/** Feature flags by group, for everyone or for one shop. A shop's own row wins over the one for
 * everyone. Every change needs a reason and is in the audit log. */

export type Flag = {
  key: string;
  enabled: boolean;
  gates_billing_provider: boolean;
  own_row: boolean;
  rollout_percentage: number;
  shops: number;
  note: string | null;
  updated_at: string | null;
};

export function FlagTable({ tenant, find = '', only }: { tenant: string | null; find?: string; only?: 'on' | 'own' | '' }) {
  const admin = useAdmin();
  const flags = useAdminData<Flag[]>(`/flags${tenant ? `?tenant_id=${tenant}` : ''}`);
  const canSet = admin.can('admin.feature_flag_write');
  const words = find.trim().toLowerCase();
  const where = tenant ? 'this shop only' : 'every shop without its own setting';
  return (
    <Loaded from={flags}>
      {(all) => {
        const rows = all.filter(
          (flag) =>
            (!words || flag.key.includes(words.replace(/\s+/g, '_')) || flagHelp(flag.key).text.toLowerCase().includes(words)) &&
            (only !== 'on' || flag.enabled) &&
            (only !== 'own' || (tenant ? flag.own_row : flag.shops > 0)),
        );
        if (rows.length === 0) return <p className="admin__empty">No flag here.</p>;
        return FLAG_GROUPS.map((group) => {
          const here = rows.filter((flag) => flagHelp(flag.key).group === group);
          return here.length === 0 ? null : (
            <div key={group} className="admin__even">
              <h3>{group}</h3>
              <List
                rows={here}
                rowKey={(flag) => flag.key}
                rowTestId={(flag) => `flag-${flag.key}`}
                empty=""
                testId="flags"
                columns={[
                  {
                    head: 'Flag',
                    wide: true,
                    cell: (flag) => (
                      <>
                        {flagHelp(flag.key).text}
                        <div className="table__sub">
                          <code>{flag.key}</code>
                          {flag.gates_billing_provider ? ' · takes payments' : ''}
                        </div>
                      </>
                    ),
                  },
                  {
                    head: tenant ? 'For this shop' : 'For everyone',
                    cell: (flag) => (
                      <>
                        <Chip tone={flag.enabled ? 'good' : 'neutral'}>{flag.enabled ? 'On' : 'Off'}</Chip>
                        {tenant ? <div className="table__sub">{flag.own_row ? 'its own setting' : 'as for everyone'}</div> : null}
                        {!flag.enabled && flag.rollout_percentage > 0 ? <div className="table__sub">on for {flag.rollout_percentage} % of shops</div> : null}
                        {!tenant && flag.shops ? <div className="table__sub">{flag.shops} with their own setting</div> : null}
                      </>
                    ),
                  },
                  {
                    head: 'Last change',
                    wide: true,
                    cell: (flag) => (
                      <>
                        {when(flag.updated_at)}
                        {flag.note ? <div className="table__sub">{flag.note}</div> : null}
                      </>
                    ),
                  },
                  {
                    head: '',
                    cell: (flag) =>
                      canSet ? (
                        <ReasonAction
                          key={`${flag.key}-${flag.enabled}-${tenant ?? 'all'}`}
                          label={flag.enabled ? 'Turn off' : 'Turn on'}
                          warn={`This changes it for ${where}, at once.`}
                          testId="flag-set"
                          run={async (reason) => {
                            await admin.call('/repairs/disable_provider_capability', {
                              method: 'POST',
                              // A key of its own: turning a flag on again is not a repeat of last week's.
                              body: { reason, tenant_id: tenant, params: { flag: flag.key, enabled: !flag.enabled }, idempotency_key: crypto.randomUUID() },
                            });
                            flags.reload();
                          }}
                        />
                      ) : null,
                  },
                ]}
              />
            </div>
          );
        });
      }}
    </Loaded>
  );
}
