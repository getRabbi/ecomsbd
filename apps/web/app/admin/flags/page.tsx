'use client';

import { useState } from 'react';

import { Field, Problem, useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import { ReasonAction } from '@/components/admin/ReasonAction';
import { LogoLoader } from '@/components/Loader';
import { when } from '@/lib/admin-promos';

/**
 * Feature flags: what is on for everyone, or for one shop, and a switch. A shop's own row
 * wins over the one for everyone. Every change needs a reason and is in the audit trail.
 */

type Flag = {
  key: string;
  enabled: boolean;
  gates_billing_provider: boolean;
  own_row: boolean;
  rollout_percentage: number;
  shops: number;
  note: string | null;
  updated_at: string | null;
};

const TENANT = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;

export default function FlagsPage() {
  const admin = useAdmin();
  const [shop, setShop] = useState('');
  const [find, setFind] = useState('');
  const tenant = TENANT.test(shop.trim()) ? shop.trim() : null;
  const { data, error, reload } = useAdminData<Flag[]>(`/flags${tenant ? `?tenant_id=${tenant}` : ''}`);
  const canSet = admin.can('admin.feature_flag_write');
  const rows = (data ?? []).filter((flag) => flag.key.includes(find.trim().toLowerCase().replace(/\s+/g, '_')));
  const where = tenant ? 'this shop only' : 'every shop';

  return (
    <>
      <header className="admin__head">
        <h1>Flags</h1>
      </header>
      <section className="card card__body">
        <div className="admin__row">
          <Field label="Find a flag">
            <input className="input" type="search" autoComplete="off" value={find} onChange={(event) => setFind(event.target.value)} data-testid="flag-find" />
          </Field>
          <Field label="For one shop (its id), or empty for everyone" hint={shop.trim() && !tenant ? 'Not a shop id yet: showing everyone.' : undefined}>
            <input className="input" autoComplete="off" value={shop} onChange={(event) => setShop(event.target.value)} style={{ minWidth: 300 }} data-testid="flag-shop" />
          </Field>
        </div>
        {!data ? (
          error ? <Problem text={error} /> : <LogoLoader label="Loading…" />
        ) : (
          <div className="tablewrap">
            <table className="table" data-testid="flags">
              <thead>
                <tr>
                  <th>Flag</th>
                  <th>{tenant ? 'For this shop' : 'For everyone'}</th>
                  <th>Shops with their own setting</th>
                  <th>Last change</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {rows.map((flag) => (
                  <tr key={flag.key} data-testid={`flag-${flag.key}`}>
                    <td>
                      <code>{flag.key}</code>
                      {flag.gates_billing_provider ? <div className="table__sub">Takes payments</div> : null}
                    </td>
                    <td>
                      <span className={flag.enabled ? 'chip chip--good' : 'chip chip--neutral'}>{flag.enabled ? 'On' : 'Off'}</span>
                      {tenant ? <div className="table__sub">{flag.own_row ? 'its own setting' : 'as for everyone'}</div> : null}
                      {!flag.enabled && flag.rollout_percentage > 0 ? <div className="table__sub">on for {flag.rollout_percentage} % of shops</div> : null}
                    </td>
                    <td>{flag.shops}</td>
                    <td className="admin__wrap">
                      {when(flag.updated_at)}
                      {flag.note ? <div className="table__sub">{flag.note}</div> : null}
                    </td>
                    <td>
                      {canSet ? (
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
    </>
  );
}
