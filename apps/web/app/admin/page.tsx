'use client';

import HoverLink from '@/components/HoverLink';
import { useAdmin } from '@/components/admin/AdminConsole';
import { Loaded, PageHead, Panel } from '@/components/admin/parts';
import { age, QUEUES } from '@/lib/admin-menu';
import { when } from '@/lib/admin-promos';

/** The first page: what waits for this person and for how long, then the main numbers. */

const NUMBERS: [string, string, string?][] = [
  ['shops', 'Shops', 'open now, no test shops'],
  ['shops_new_7d', 'New shops', 'last 7 days'],
  ['shops_ordering_7d', 'Shops with orders', 'last 7 days'],
  ['orders_7d', 'Orders', 'last 7 days'],
  ['plans', 'Shops on a plan', 'Growth or Pro, trials too'],
  ['creators', 'Verified creators'],
  ['shops_blocked', 'Blocked', 'shops and creators'],
];

export default function AdminHome() {
  const { home, homeError, refreshHome, href } = useAdmin();
  return (
    <>
      <PageHead title="Home" hint={home ? `As of ${when(home.at)}` : undefined}>
        <button type="button" className="btn btn--ghost" onClick={refreshHome}>
          Refresh
        </button>
      </PageHead>
      <Loaded from={{ data: home, error: homeError }}>
        {({ waiting, numbers, at }) => {
          const open = waiting.filter(({ count }) => count > 0);
          const now = Date.parse(at);
          return (
            <>
              <Panel title="Waiting for you" testId="home-waiting">
                {open.length === 0 ? (
                  <p className="admin__empty">Nothing waits. Well done.</p>
                ) : (
                  <div className="admin__tiles">
                    {/* The longest wait first. */}
                    {[...open]
                      .sort((a, b) => (a.oldest_at ?? '').localeCompare(b.oldest_at ?? ''))
                      .map(({ key, count, oldest_at }) => (
                        <HoverLink key={key} className="admin__tile" data-waits href={href(QUEUES[key].page)} data-testid={`home-${key}`}>
                          <strong>{count}</strong>
                          <span>{QUEUES[key].label}</span>
                          <span className="table__sub">{oldest_at ? `oldest waits ${age(oldest_at, now)}` : ''}</span>
                        </HoverLink>
                      ))}
                  </div>
                )}
                {open.length > 0 && open.length < waiting.length ? (
                  <p className="card__hint">
                    Nothing in:{' '}
                    {waiting
                      .filter(({ count }) => count === 0)
                      .map(({ key }) => QUEUES[key].label.toLowerCase())
                      .join(', ')}
                    .
                  </p>
                ) : null}
              </Panel>
              {Object.keys(numbers).length ? (
                <Panel title="Numbers" testId="home-numbers">
                  <div className="admin__tiles">
                    {NUMBERS.map(([key, label, hint]) => (
                      <div key={key} className="admin__tile">
                        <strong>{(numbers[key] ?? 0).toLocaleString('en-US')}</strong>
                        <span>{label}</span>
                        <span className="table__sub">{hint}</span>
                      </div>
                    ))}
                  </div>
                </Panel>
              ) : null}
            </>
          );
        }}
      </Loaded>
    </>
  );
}
