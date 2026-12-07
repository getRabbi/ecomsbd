'use client';

import Link from 'next/link';

import { Card, Chip, EmptyState, ErrorState, LoadingRows, Row } from '@/components/ui';
import { termsLine } from '@/lib/channel';
import { HIRE_GROUPS, hireActions, hireGroup, timeLeft, type HireView } from '@/lib/hire-work';
import type { StringKey } from '@/lib/i18n';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

/** V6 WP-H2.5: hires grouped by what happens next, with the countdown that matters. */
export function HireList({ base }: { base: '/creators/hires' | '/studio/hires' }) {
  const { t, locale } = useSession();
  const hires = useApi<{ items: HireView[] }>('/hires');
  if (hires.error) return <ErrorState error={hires.error} onRetry={hires.reload} />;
  if (!hires.data) return <LoadingRows rows={4} columns={3} />;
  if (hires.data.items.length === 0) {
    return (
      <Card>
        <EmptyState title={t('hire.w.noHires')} />
      </Card>
    );
  }
  return (
    <>
      {HIRE_GROUPS.map((group) => {
        const rows = hires.data!.items.filter((h) => hireGroup(h.state) === group);
        if (!rows.length) return null;
        return (
          <Card key={group} title={t(`hire.w.group.${group}` as StringKey)}>
            {rows.map((h) => {
              const due = h.respond_by ?? h.fund_by ?? (group === 'working' ? h.draft_due_at : null);
              const left = due ? timeLeft(due) : null;
              const name = h.counterpart.display_name ?? h.counterpart.name ?? '';
              return (
                <div key={h.id} className="stack">
                  <Row
                    label={<Link href={`${base}/${h.id}`}>{h.title}</Link>}
                    value={
                      <Chip
                        label={t(`hire.w.hireState.${h.state}` as StringKey)}
                        tone={hireActions(h).length ? 'warn' : 'neutral'}
                      />
                    }
                  />
                  <p className="muted">
                    {t('hire.w.with', { name })} · {termsLine(h.terms, locale)}
                    {left ? ` · ${t(left.key, { n: left.n })}` : ''}
                  </p>
                </div>
              );
            })}
          </Card>
        );
      })}
    </>
  );
}
