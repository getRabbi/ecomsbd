'use client';

import Link from 'next/link';
import { useState } from 'react';

import { Problem, useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import { PromotionForm } from '@/components/admin/PromotionForm';
import { Budget, Moves, StatusChip } from '@/components/admin/PromotionParts';
import { Chip, List, Panel } from '@/components/admin/parts';
import { TrialStats } from '@/components/admin/TrialStats';
import { LogoLoader } from '@/components/Loader';
import { runwayDays, when, type PromotionRow, type PromotionStats } from '@/lib/admin-promos';

/** Fees program P5: every promotion, what it has spent, and what it brought back. */
export default function PromotionsPage() {
  const admin = useAdmin();
  const { data, error, reload } = useAdminData<{ items: PromotionRow[] }>('/promotions');
  const [editing, setEditing] = useState<PromotionRow | 'new' | null>(null);
  const [now] = useState(() => Date.now());
  const canWrite = admin.can('admin.promo_write');

  if (editing) {
    return (
      <>
        <header className="admin__head">
          <h1>Promotions</h1>
        </header>
        <PromotionForm
          row={editing === 'new' ? undefined : editing}
          onCancel={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            reload();
          }}
        />
      </>
    );
  }
  return (
    <>
      <header className="admin__head">
        <h1>Promotions</h1>
        {canWrite ? (
          <button type="button" className="btn btn--primary" onClick={() => setEditing('new')} data-testid="promo-new">
            New promotion
          </button>
        ) : null}
      </header>
      <Problem text={error} />
      <TrialStats />
      {!data ? (
        error ? null : <LogoLoader label="Loading…" />
      ) : (
        <Panel>
          <List
            rows={data.items}
            rowKey={(row) => row.id}
            empty="No promotion yet."
            testId="promo-table"
            columns={[
              {
                head: 'Promotion',
                wide: true,
                cell: (row) => (
                  <>
                    <Link className="table__primary" href={admin.href(`/promotions/${row.id}`)}>
                      {row.name_en}
                    </Link>
                    <div className="table__sub">{row.rule_en}</div>
                  </>
                ),
              },
              {
                head: 'Status',
                cell: (row) => (
                  <>
                    <StatusChip status={row.status} /> {row.advertised ? <Chip>public</Chip> : null}
                  </>
                ),
              },
              {
                head: 'Spent of budget',
                cell: (row) => {
                  const runway = row.status === 'ACTIVE' ? runwayDays(row, now) : null;
                  return (
                    <>
                      <Budget row={row} />
                      {runway == null ? null : <span className="table__sub">lasts about {runway} days</span>}
                    </>
                  );
                },
              },
              { head: 'Uses', num: true, cell: (row) => `${row.redemption_count} of ${row.max_redemptions}` },
              { head: 'Return, 90 days', num: true, cell: (row) => (row.redemption_count > 0 ? <Return id={row.id} /> : '—') },
              { head: 'Ends', cell: (row) => when(row.valid_to) },
              {
                head: '',
                cell: (row) => (
                  <div className="table__actions">
                    {canWrite && row.status !== 'ENDED' ? (
                      <button type="button" className="btn btn--ghost btn--sm" onClick={() => setEditing(row)}>
                        Change
                      </button>
                    ) : null}
                    {canWrite ? <Moves row={row} onChange={reload} /> : null}
                  </div>
                ),
              },
            ]}
          />
        </Panel>
      )}
    </>
  );
}

/** Read per row, after the list: it adds up 90 days of deals. */
function Return({ id }: { id: string }) {
  const { data, error } = useAdminData<{ stats: PromotionStats }>(`/promotions/${id}`);
  if (!data) return <>{error ? '—' : '…'}</>;
  return <>{data.stats.roi_90d == null ? '—' : `${Math.round(data.stats.roi_90d * 100)} %`}</>;
}
