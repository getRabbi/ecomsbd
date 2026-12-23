'use client';

import { useEffect, useId, useRef, useState, type ReactNode } from 'react';

import HoverLink from '@/components/HoverLink';
import { LogoLoader } from '@/components/Loader';

import { Problem, problem, useAdmin, useAdminData } from './AdminConsole';

/** What every page of the staff panel is built from: one table, one pager, one shop picker. */

export type Tone = 'good' | 'warn' | 'bad' | 'neutral';

export function Chip({ tone = 'neutral', children }: { tone?: Tone; children: ReactNode }) {
  return <span className={`chip chip--${tone}`}>{children}</span>;
}

export function PageHead({ title, hint, children }: { title: ReactNode; hint?: ReactNode; children?: ReactNode }) {
  return (
    <header className="admin__head">
      <div>
        <h1>{title}</h1>
        {hint ? <p className="card__hint">{hint}</p> : null}
      </div>
      {children}
    </header>
  );
}

/** A card with a title. */
export function Panel({ title, hint, actions, testId, children }: { title?: ReactNode; hint?: ReactNode; actions?: ReactNode; testId?: string; children: ReactNode }) {
  return (
    <section className="card card__body" data-testid={testId}>
      {title || actions ? (
        <div className="admin__head">
          <h2>{title}</h2>
          {actions}
        </div>
      ) : null}
      {hint ? <p className="card__hint admin__lead">{hint}</p> : null}
      {children}
    </section>
  );
}

/** The error, the loading picture, or the page: whichever is true now. */
export function Loaded<T>({ from, children }: { from: { data: T | null; error: string | null }; children: (data: T) => ReactNode }) {
  if (from.data === null) return from.error ? <Problem text={from.error} /> : <LogoLoader label="Loading…" />;
  return (
    <>
      <Problem text={from.error} />
      {children(from.data)}
    </>
  );
}

export interface Column<T> {
  /** Also the label of the value on a phone, where a row is a card. Empty: no label. */
  head: string;
  cell: (row: T) => ReactNode;
  num?: boolean;
  /** Long text that may take more than one line. */
  wide?: boolean;
}

/** A table; on a phone each row is a card. */
export function List<T>({
  rows,
  columns,
  rowKey,
  rowTestId,
  empty,
  testId,
}: {
  rows: T[];
  columns: Column<T>[];
  rowKey: (row: T) => string;
  rowTestId?: (row: T) => string;
  empty: string;
  testId?: string;
}) {
  if (rows.length === 0) {
    return (
      <p className="admin__empty" data-testid={testId ? `${testId}-empty` : undefined}>
        {empty}
      </p>
    );
  }
  return (
    <div className="tablewrap">
      <table className="table table--cards" data-testid={testId}>
        <thead>
          <tr>
            {columns.map((column, at) => (
              <th key={at} className={column.num ? 'num' : undefined}>
                {column.head}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={rowKey(row)} data-testid={rowTestId?.(row)}>
              {columns.map((column, at) => (
                <td key={at} data-label={column.head || undefined} className={[column.num ? 'num' : '', column.wide ? 'admin__wrap' : ''].join(' ').trim() || undefined}>
                  {column.cell(row)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** One page of a list the API gives in parts: it asks for one row more to know if there is a next page. */
export function usePages<T>(path: string | null, size = 50) {
  const [at, setAt] = useState({ path, page: 0 });
  // Another filter starts at the first page again.
  const page = at.path === path ? at.page : 0;
  const { data, error, reload } = useAdminData<T[]>(
    path === null ? null : `${path}${path.includes('?') ? '&' : '?'}limit=${size + 1}&offset=${page * size}`,
  );
  return {
    data: data ? data.slice(0, size) : null,
    error,
    reload,
    page,
    more: (data?.length ?? 0) > size,
    go: (next: number) => setAt({ path, page: next }),
  };
}

export function Pager({ page, more, go }: { page: number; more: boolean; go: (page: number) => void }) {
  if (page === 0 && !more) return null;
  return (
    <nav className="admin__pager" aria-label="Pages">
      <button type="button" className="btn btn--sm" disabled={page === 0} onClick={() => go(page - 1)}>
        Newer
      </button>
      <span className="card__hint">Page {page + 1}</span>
      <button type="button" className="btn btn--sm" disabled={!more} onClick={() => go(page + 1)} data-testid="page-next">
        Older
      </button>
    </nav>
  );
}

export function Tabs<K extends string>({ tabs, value, onChange, label, testId }: { tabs: Record<K, ReactNode>; value: K; onChange: (tab: K) => void; label: string; testId?: string }) {
  return (
    <div className="admin__tabs" role="group" aria-label={label}>
      {(Object.keys(tabs) as K[]).map((key) => (
        <button key={key} type="button" aria-pressed={key === value} onClick={() => onChange(key)} data-testid={testId ? `${testId}-${key || 'all'}` : undefined}>
          {tabs[key]}
        </button>
      ))}
    </div>
  );
}

/** Short lines of "what: value". An empty value is not shown. */
export function Facts({ items }: { items: [string, ReactNode][] }) {
  return (
    <dl className="admin__facts">
      {items
        .filter(([, value]) => value !== null && value !== undefined && value !== '' && value !== false)
        .map(([name, value]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
    </dl>
  );
}

/** A shop's or creator's name, open to its page. */
export function ShopLink({ id, name, sub }: { id: string | null | undefined; name?: string | null; sub?: ReactNode }) {
  const { href, can } = useAdmin();
  const shown = name || (id ? `${id.slice(0, 8)}…` : 'No shop');
  return (
    <>
      {id && can('admin.tenant_read') ? (
        <HoverLink className="admin__shop" href={`${href('/shops/one')}?id=${id}`} title={id}>
          {shown}
        </HoverLink>
      ) : (
        <span title={id ?? undefined}>{shown}</span>
      )}
      {sub ? <div className="table__sub">{sub}</div> : null}
    </>
  );
}

/** `NEEDS_RECONNECT` as "needs reconnect". */
export const words = (code: string) => code.toLowerCase().replace(/_/g, ' ');

export type Shop = {
  tenant_id: string;
  name: string;
  status: string;
  kind: string;
  plan: string;
  owner_masked_phone: string | null;
  is_test: boolean;
};

/**
 * Finds a shop or creator by name, id, the last 4 digits of the owner's number or a whole
 * e-mail address. `onPick` gets the one that was clicked.
 */
export function ShopSearch({ onPick, label, kind = 'ALL', compact = false }: { onPick: (shop: Shop) => void; label: string; kind?: 'ALL' | 'SELLER' | 'CREATOR'; compact?: boolean }) {
  const { call } = useAdmin();
  const [text, setText] = useState('');
  const [found, setFound] = useState<{ text: string; rows: Shop[]; error: string | null } | null>(null);
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const listId = useId();
  const asked = text.trim();
  const ready = asked.length >= 2;

  useEffect(() => {
    if (!ready) return undefined;
    let live = true;
    const timer = window.setTimeout(() => {
      call<Shop[]>(`/tenants?q=${encodeURIComponent(asked)}&kind=${kind}&limit=8`).then(
        (rows) => live && setFound({ text: asked, rows, error: null }),
        (caught: unknown) => live && setFound({ text: asked, rows: [], error: problem(caught) }),
      );
    }, 300);
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [asked, ready, kind, call]);

  const shown = open && ready;
  const current = found?.text === asked ? found : null;
  return (
    <div
      className={compact ? 'admin__find admin__find--compact' : 'admin__find'}
      ref={box}
      onBlur={(event) => {
        if (!box.current?.contains(event.relatedTarget)) setOpen(false);
      }}
      onKeyDown={(event) => {
        if (event.key === 'Escape') setOpen(false);
      }}
    >
      <input
        className="input"
        type="search"
        autoComplete="off"
        aria-label={label}
        placeholder={label}
        aria-controls={listId}
        value={text}
        onFocus={() => setOpen(true)}
        onChange={(event) => {
          setText(event.target.value);
          setOpen(true);
        }}
        data-testid="shop-search"
      />
      {shown ? (
        <div className="admin__found" id={listId}>
          {!current ? (
            <p className="card__hint">Searching…</p>
          ) : current.error ? (
            <Problem text={current.error} />
          ) : current.rows.length === 0 ? (
            <p className="card__hint">Nothing found. Try a part of the name, the last 4 digits of the owner&apos;s number, or a whole e-mail address.</p>
          ) : (
            current.rows.map((shop) => (
              <button
                key={shop.tenant_id}
                type="button"
                onClick={() => {
                  setText('');
                  setOpen(false);
                  onPick(shop);
                }}
                data-testid="shop-found"
              >
                <strong>{shop.name}</strong>
                <span className="table__sub">
                  {shop.kind === 'CREATOR' ? 'creator' : 'shop'} · {shop.owner_masked_phone ?? 'no number'}
                  {shop.is_test ? ' · test' : ''}
                  {shop.status === 'ACTIVE' ? '' : ` · ${shop.status === 'SUSPENDED' ? 'blocked' : words(shop.status)}`}
                </span>
              </button>
            ))
          )}
        </div>
      ) : null}
    </div>
  );
}

/** A field that holds one shop: search, then the name with a way to take it off again. */
export function ShopPicker({ value, onChange, label, kind }: { value: Pick<Shop, 'tenant_id' | 'name'> | null; onChange: (shop: Pick<Shop, 'tenant_id' | 'name'> | null) => void; label: string; kind?: 'ALL' | 'SELLER' | 'CREATOR' }) {
  return (
    <div className="field admin__picker">
      <span className="field__label">{label}</span>
      {value ? (
        <span className="admin__picked" data-testid="shop-picked">
          <strong>{value.name}</strong>
          <button type="button" className="btn btn--ghost btn--sm" onClick={() => onChange(null)}>
            Change
          </button>
        </span>
      ) : (
        <ShopSearch onPick={onChange} label="Name, last 4 digits or e-mail" kind={kind} />
      )}
    </div>
  );
}

/** Whether a workspace is open, in words. */
export function StateChip({ status }: { status: string }) {
  if (status === 'ACTIVE') return <Chip tone="good">Open</Chip>;
  return <Chip tone={status === 'SUSPENDED' ? 'bad' : 'warn'}>{status === 'SUSPENDED' ? 'Blocked' : words(status)}</Chip>;
}
