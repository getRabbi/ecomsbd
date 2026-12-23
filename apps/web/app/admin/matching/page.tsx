'use client';

import { useState } from 'react';

import { Field, useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import { Chip, Facts, List, Loaded, PageHead, Panel, Tabs, words, type Tone } from '@/components/admin/parts';
import { ReasonAction } from '@/components/admin/ReasonAction';
import { taka, when } from '@/lib/admin-promos';

/** How well shops and creators find each other: who saw what, the ranking models, prices and room left. */

type Feed = { surfaces: { side: string; surface: string; impressions: number; opens: number; actions: number; accepted: number; delivered: number; delivered_per_1000: number | null }[] };
type Hire = { items: { entity: string; surface: string; seen: number; opened: number; asked: number; hired: number; declined: number }[] };
type Model = { id: string; head: string; version: number | string; status: string; metrics: Record<string, unknown>; status_changed_at: string | null; created_at: string };
type Prices = { min_data_points: number; cells: { platform: string; format: string; tier: string; niche: string; data_points: number; answers: boolean; cpm_p25_paisa: number | null; cpm_median_paisa: number | null; cpm_p75_paisa: number | null; computed_at: string }[] };
type Room = {
  database: { size_mb: number | null; state: string; soft_mb: number; hard_mb: number; growth_mb_per_day: number | null; days_to_hard: number | null };
  embeddings: { neurons_today: number; neuron_budget: number; degraded_today: number; queue: number };
  events_buffer: number;
  new_match_queue: number;
};

const TABS = { feed: 'Deals', hire: 'Hires', models: 'Ranking', prices: 'Prices', room: 'Room left' };

export default function MatchingPage() {
  const [tab, setTab] = useState<keyof typeof TABS>('feed');
  return (
    <>
      <PageHead title="Matching" hint="How shops and creators find each other." />
      <Tabs label="What to look at" value={tab} onChange={setTab} tabs={TABS} testId="matching" />
      {tab === 'feed' || tab === 'hire' ? <Seen key={tab} kind={tab} /> : tab === 'models' ? <Models /> : tab === 'prices' ? <Prices /> : <RoomLeft />}
    </>
  );
}

function Seen({ kind }: { kind: 'feed' | 'hire' }) {
  const [days, setDays] = useState('30');
  const feed = useAdminData<Feed>(kind === 'feed' ? `/market/discovery/funnel?days=${days}` : null);
  const hire = useAdminData<Hire>(kind === 'hire' ? `/hire-campaigns/funnel?days=${days}` : null);
  const list = (surface: string) => words(surface.replace(/^seller_/, ''));
  return (
    <Panel title={kind === 'feed' ? 'From seeing a listing to a delivered order' : 'From seeing a brief or creator to a hire'}>
      <div className="admin__row">
        <Field label="Show">
          <select className="input" value={days} onChange={(event) => setDays(event.target.value)}>
            <option value="7">7 days</option>
            <option value="30">30 days</option>
            <option value="90">90 days</option>
          </select>
        </Field>
      </div>
      {kind === 'feed' ? (
        <Loaded from={feed}>
          {({ surfaces }) => (
            <List
              rows={surfaces}
              rowKey={(row) => `${row.side}-${row.surface}`}
              empty="Nobody looked in these days."
              testId="feed-funnel"
              columns={[
                { head: 'List', cell: (row) => list(row.surface) },
                { head: 'Who looks', cell: (row) => (row.side === 'seller' ? 'shops' : 'creators') },
                { head: 'Seen', num: true, cell: (row) => row.impressions },
                { head: 'Opened', num: true, cell: (row) => row.opens },
                { head: 'Took or invited', num: true, cell: (row) => row.actions },
                { head: 'Deals', num: true, cell: (row) => row.accepted },
                { head: 'Delivered orders', num: true, cell: (row) => row.delivered },
                { head: 'Delivered per 1,000 seen', num: true, cell: (row) => row.delivered_per_1000 ?? '—' },
              ]}
            />
          )}
        </Loaded>
      ) : (
        <Loaded from={hire}>
          {({ items }) => (
            <List
              rows={items}
              rowKey={(row) => `${row.entity}-${row.surface}`}
              empty="Nobody looked in these days."
              testId="hire-funnel"
              columns={[
                { head: 'List', cell: (row) => list(row.surface) },
                { head: 'Of', cell: (row) => (row.entity === 'CREATOR' ? 'creators' : 'briefs') },
                { head: 'Seen', num: true, cell: (row) => row.seen },
                { head: 'Opened', num: true, cell: (row) => row.opened },
                { head: 'Asked', num: true, cell: (row) => row.asked },
                { head: 'Hired', num: true, cell: (row) => row.hired },
                { head: 'Said no', num: true, cell: (row) => row.declined },
              ]}
            />
          )}
        </Loaded>
      )}
    </Panel>
  );
}

const HEAD: Record<string, string> = { open: 'Will they open it', take: 'Will they take it', sales: 'Will it sell' };
const STATE: Record<string, [Tone, string]> = {
  TRAINING: ['neutral', 'learning'],
  SHADOW: ['neutral', 'watching only'],
  INTERLEAVE: ['warn', 'on trial with 1 of 10 people'],
  ACTIVE: ['good', 'in use'],
  RETIRED: ['neutral', 'put away'],
  ROLLED_BACK: ['bad', 'taken back'],
  REJECTED: ['bad', 'not good enough'],
};
/** The same moves the API allows, with what each one does. */
const MOVES: Record<string, [string, string, string][]> = {
  SHADOW: [
    ['INTERLEAVE', 'Try it', 'For 1 of 10 people, half of the list is picked by this model. We see which half they like more.'],
    ['RETIRED', 'Put away', 'The model is not used any more.'],
  ],
  INTERLEAVE: [
    ['ACTIVE', 'Use it', 'This model orders the lists for everyone.'],
    ['SHADOW', 'Only watch', 'The trial stops. The model only watches.'],
    ['RETIRED', 'Put away', 'The trial stops. The model is not used any more.'],
  ],
  ACTIVE: [
    ['ROLLED_BACK', 'Take it back', 'The lists are ordered the way they were before this model.'],
    ['RETIRED', 'Put away', 'The lists are ordered by the fixed rules again.'],
  ],
  ROLLED_BACK: [
    ['SHADOW', 'Watch again', 'The model only watches.'],
    ['RETIRED', 'Put away', 'The model is not used any more.'],
  ],
};

function Models() {
  const { call } = useAdmin();
  const list = useAdminData<{ learned_ranker_enabled: boolean; items: Model[] }>('/market/discovery/models');
  return (
    <Panel title="Ranking models" hint="They learn every night from what people open and take, and move up and down by themselves.">
      <Loaded from={list}>
        {({ learned_ranker_enabled, items }) => (
          <>
            {learned_ranker_enabled ? null : <p className="card__hint">The flag for learned ranking is off, so the fixed rules order the lists.</p>}
            <List
              rows={items}
              rowKey={(row) => row.id}
              empty="No model yet: there is not enough to learn from."
              testId="models"
              columns={[
                {
                  head: 'Question',
                  cell: (row) => (
                    <>
                      <strong>{HEAD[row.head] ?? words(row.head)}</strong>
                      <div className="table__sub">version {row.version}</div>
                    </>
                  ),
                },
                { head: 'State', cell: (row) => <Chip tone={STATE[row.status]?.[0] ?? 'neutral'}>{STATE[row.status]?.[1] ?? words(row.status)}</Chip> },
                {
                  head: 'Test results',
                  wide: true,
                  cell: (row) =>
                    Object.entries(row.metrics)
                      .filter(([, value]) => typeof value === 'number')
                      .slice(0, 6)
                      .map(([name, value]) => `${name.replace(/_/g, ' ')} ${Math.round(Number(value) * 1000) / 1000}`)
                      .join(', ') || '—',
                },
                { head: 'Since', cell: (row) => when(row.status_changed_at ?? row.created_at) },
                {
                  head: '',
                  cell: (row) => (
                    <div className="admin__row">
                      {(MOVES[row.status] ?? []).map(([to, label, warn]) => (
                        <ReasonAction
                          key={to}
                          label={label}
                          least={3}
                          most={200}
                          warn={warn}
                          testId={`model-${to.toLowerCase()}`}
                          run={async (reason) => {
                            await call(`/market/discovery/models/${row.id}/move`, { method: 'POST', body: { to, reason } });
                            list.reload();
                          }}
                        />
                      ))}
                    </div>
                  ),
                },
              ]}
            />
          </>
        )}
      </Loaded>
    </Panel>
  );
}

function Prices() {
  const list = useAdminData<Prices>('/hire-campaigns/benchmarks');
  return (
    <Panel title="Usual prices for 1,000 views" hint={list.data ? `Learned every night from price lists, accepted offers and finished hires. Shown to people from ${list.data.min_data_points} prices on.` : undefined}>
      <Loaded from={list}>
        {({ cells }) => (
          <List
            rows={cells}
            rowKey={(row) => `${row.platform}-${row.format}-${row.tier}-${row.niche}`}
            empty="No price is known yet."
            testId="benchmarks"
            columns={[
              { head: 'For', cell: (row) => [row.platform, row.format, row.tier, row.niche].map(words).join(', ') },
              { head: 'Prices known', num: true, cell: (row) => row.data_points },
              { head: 'Low', num: true, cell: (row) => taka(row.cpm_p25_paisa) },
              { head: 'Middle', num: true, cell: (row) => <strong>{taka(row.cpm_median_paisa)}</strong> },
              { head: 'High', num: true, cell: (row) => taka(row.cpm_p75_paisa) },
              { head: 'Shown', cell: (row) => <Chip tone={row.answers ? 'good' : 'neutral'}>{row.answers ? 'Yes' : 'Not yet'}</Chip> },
            ]}
          />
        )}
      </Loaded>
    </Panel>
  );
}

function RoomLeft() {
  const found = useAdminData<Room>('/market/discovery/budgets');
  return (
    <Panel title="Room left on the free plans">
      <Loaded from={found}>
        {({ database, embeddings, events_buffer, new_match_queue }) => (
          <Facts
            items={[
              ['Database', `${database.size_mb ?? '?'} MB of ${database.hard_mb} MB${database.state === 'OK' ? '' : ' (we already keep less, to save room)'}`],
              ['Grows', database.growth_mb_per_day === null ? 'not known yet' : `${database.growth_mb_per_day} MB a day`],
              ['Full in', database.days_to_hard === null ? null : `${Math.round(database.days_to_hard)} days`],
              ['AI units today', `${embeddings.neurons_today.toLocaleString('en-US')} of ${embeddings.neuron_budget.toLocaleString('en-US')}`],
              ['AI answers replaced by simple rules today', embeddings.degraded_today],
              ['Waiting', `${embeddings.queue} texts, ${events_buffer} events, ${new_match_queue} matches`],
            ]}
          />
        )}
      </Loaded>
    </Panel>
  );
}
