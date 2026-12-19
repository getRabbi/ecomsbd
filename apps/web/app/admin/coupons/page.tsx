'use client';

import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { Suspense, useState } from 'react';

import { Field, Problem, problem, save, useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import { StatusChip, Uses } from '@/components/admin/PromotionParts';
import { LogoLoader } from '@/components/Loader';
import { count, toCsv, when, type CodeRow, type PromotionRow, type PromotionUse } from '@/lib/admin-promos';

/** Fees program P5: the codes of every coupon, new ones, and SMS or calls for one shop. */
export default function CouponsPage() {
  return (
    <Suspense fallback={<LogoLoader label="Loading…" />}>
      <Coupons />
    </Suspense>
  );
}

const COLUMNS = ['code', 'promotion_name', 'single_use', 'used_count', 'channel', 'created_at'];

function Coupons() {
  const admin = useAdmin();
  const [search, setSearch] = useState('');
  const [asked, setAsked] = useState('');
  const [open, setOpen] = useState<CodeRow | null>(null);
  const codes = useAdminData<{ items: CodeRow[] }>(`/promotions/coupons?q=${encodeURIComponent(asked)}`);
  return (
    <>
      <header className="admin__head">
        <h1>Codes and credit</h1>
      </header>
      {admin.can('admin.promo_write') ? <NewCodes onMade={codes.reload} /> : null}
      <section className="card card__body">
        <form
          className="admin__head"
          onSubmit={(event) => {
            event.preventDefault();
            setAsked(search.trim());
          }}
        >
          <h2>{asked ? `Codes that start with "${asked}"` : 'Latest codes'}</h2>
          <input className="input" placeholder="Start of a code" aria-label="Search codes" value={search} onChange={(event) => setSearch(event.target.value)} data-testid="code-search" />
          <button type="submit" className="btn btn--ghost btn--sm">
            Search
          </button>
          <button type="button" className="btn btn--ghost btn--sm" disabled={!codes.data?.items.length} onClick={() => save('codes.csv', toCsv((codes.data?.items ?? []) as unknown as Record<string, unknown>[], COLUMNS))}>
            Export (CSV)
          </button>
        </form>
        <Problem text={codes.error} />
        {codes.data ? (
          <div className="tablewrap">
            <table className="table" data-testid="code-table">
              <thead>
                <tr>
                  <th>Code</th>
                  <th>Promotion</th>
                  <th>For</th>
                  <th className="num">Used</th>
                  <th>Channel</th>
                  <th>Made</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {codes.data.items.map((row) => (
                  <tr key={row.id}>
                    <td className="table__primary">{row.code}</td>
                    <td>
                      <Link href={`/admin/promotions/${row.promotion_id}`}>{row.promotion_name}</Link> <StatusChip status={row.promotion_status} />
                    </td>
                    <td>{row.single_use ? 'one shop' : 'many shops'}</td>
                    <td className="num">{row.used_count}</td>
                    <td>{row.channel ?? '—'}</td>
                    <td>{when(row.created_at)}</td>
                    <td>
                      <button type="button" className="btn btn--ghost btn--sm" onClick={() => setOpen(open?.id === row.id ? null : row)}>
                        Who used it
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
        {open ? <UsesOf code={open} /> : null}
      </section>
      {admin.can('admin.billing_grant') ? <GiveCredit /> : null}
    </>
  );
}

function UsesOf({ code }: { code: CodeRow }) {
  const { data, error } = useAdminData<{ items: PromotionUse[] }>(`/promotions/${code.promotion_id}/redemptions?code_id=${code.id}`);
  return (
    <>
      <h3>{code.code}</h3>
      <Problem text={error} />
      {data ? <Uses items={data.items} /> : null}
    </>
  );
}

function NewCodes({ onMade }: { onMade: () => void }) {
  const { call } = useAdmin();
  const asked = useSearchParams().get('promotion');
  const promotions = useAdminData<{ items: PromotionRow[] }>('/promotions');
  const coupons = (promotions.data?.items ?? []).filter((row) => row.type === 'COUPON' && row.status !== 'ENDED');
  const [chosen, setChosen] = useState(asked);
  const [bulk, setBulk] = useState(false);
  const [text, setText] = useState('');
  const [size, setSize] = useState('50');
  const [channel, setChannel] = useState('');
  const [made, setMade] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const id = coupons.find((row) => row.id === chosen)?.id ?? coupons[0]?.id;

  async function make() {
    const amount = count(size);
    if (bulk && !amount) {
      setFailed('How many codes?');
      return;
    }
    setFailed(null);
    setMade(null);
    const body = { channel: channel.trim() || null };
    try {
      if (bulk) {
        const result = await call<{ items: CodeRow[] }>(`/promotions/${id}/codes/bulk`, { method: 'POST', body: { ...body, count: amount, prefix: text } });
        save('new-codes.csv', toCsv(result.items as unknown as Record<string, unknown>[], ['code', 'channel', 'created_at']));
        setMade(`${result.items.length} codes made and downloaded.`);
      } else {
        setMade(`${(await call<CodeRow>(`/promotions/${id}/codes`, { method: 'POST', body: { ...body, code: text } })).code} is ready.`);
      }
      setText('');
      onMade();
    } catch (caught) {
      setFailed(problem(caught));
    }
  }
  return (
    <section className="card card__body">
      <h2>New codes</h2>
      <Problem text={promotions.error} />
      {promotions.data && coupons.length === 0 ? (
        <p className="card__hint">
          Make a coupon on the <Link href="/admin/promotions">Promotions</Link> page first.
        </p>
      ) : (
        <div className="admin__row">
          <Field label="Coupon">
            <select className="input" value={id} onChange={(event) => setChosen(event.target.value)}>
              {coupons.map((row) => (
                <option key={row.id} value={row.id}>
                  {row.name_en}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Kind">
            <select className="input" value={bulk ? 'bulk' : 'shared'} onChange={(event) => setBulk(event.target.value === 'bulk')} data-testid="code-kind">
              <option value="shared">One code for many shops</option>
              <option value="bulk">Many codes, one shop each</option>
            </select>
          </Field>
          <Field label={bulk ? 'They start with (optional)' : 'Code, 5 to 12 letters and digits'}>
            <input className="input" value={text} onChange={(event) => setText(event.target.value.toUpperCase())} data-testid="code-text" />
          </Field>
          {bulk ? (
            <Field label="How many (up to 2,000)">
              <input className="input" inputMode="numeric" value={size} onChange={(event) => setSize(event.target.value)} />
            </Field>
          ) : null}
          <Field label="Channel (optional)">
            <input className="input" value={channel} maxLength={40} onChange={(event) => setChannel(event.target.value)} />
          </Field>
          <button type="button" className="btn btn--primary" style={{ marginBottom: 12 }} disabled={!id || (!bulk && !text.trim())} onClick={() => void make()} data-testid="code-make">
            Make
          </button>
        </div>
      )}
      {made ? <p role="status">{made}</p> : null}
      <Problem text={failed} />
    </section>
  );
}

/** Support: SMS or calls for one shop, outside any promotion. */
function GiveCredit() {
  const { call } = useAdmin();
  const [shop, setShop] = useState('');
  const [kind, setKind] = useState<'sms' | 'calls'>('sms');
  const [units, setUnits] = useState('');
  const [reason, setReason] = useState('');
  // The same key until it worked, so a second click after a lost answer gives nothing twice.
  const [key, setKey] = useState(() => crypto.randomUUID());
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const amount = count(units);

  async function give() {
    setBusy(true);
    setFailed(null);
    setDone(null);
    const id = shop.trim();
    try {
      await call(kind === 'sms' ? `/sms/credits/${id}/packs` : `/voice/credits/${id}/packs`, {
        method: 'POST',
        body: { [kind === 'sms' ? 'units' : 'calls']: amount, reason, idempotency_key: key },
      });
      setKey(crypto.randomUUID());
      setDone(`${amount} ${kind === 'sms' ? 'SMS' : 'calls'} given. They last 90 days.`);
      setUnits('');
    } catch (caught) {
      setFailed(problem(caught));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="card card__body">
      <h2>Give one shop SMS or calls</h2>
      <div className="admin__row">
        <Field label="Shop id">
          <input className="input" value={shop} onChange={(event) => setShop(event.target.value)} style={{ minWidth: 300 }} />
        </Field>
        <Field label="What">
          <select className="input" value={kind} onChange={(event) => setKind(event.target.value as 'sms' | 'calls')}>
            <option value="sms">SMS</option>
            <option value="calls">Calls</option>
          </select>
        </Field>
        <Field label="How many">
          <input className="input" inputMode="numeric" value={units} onChange={(event) => setUnits(event.target.value)} />
        </Field>
        <Field label="Reason, 8 letters or more (audited)">
          <input className="input" value={reason} maxLength={400} onChange={(event) => setReason(event.target.value)} style={{ minWidth: 260 }} />
        </Field>
        <button type="button" className="btn btn--primary" style={{ marginBottom: 12 }} disabled={busy || !/^[0-9a-f-]{36}$/i.test(shop.trim()) || !amount || reason.trim().length < 8} onClick={() => void give()}>
          Give
        </button>
      </div>
      {done ? <p role="status">{done}</p> : null}
      <Problem text={failed} />
    </section>
  );
}
