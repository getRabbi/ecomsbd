'use client';

// Q-1 item 4: this screen's strings load with it.
import '@/lib/network-screen-register';
import Link from 'next/link';
import { useState } from 'react';

import { toast } from '@/components/glass/toast';
import { Chip, EmptyState, ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import type { StringKey } from '@/lib/i18n';
import { bestWindow, conversion, earnFromTerms, hourLabel, listingPreviews, toBnDigits } from '@/lib/listings';
import type { ListingView } from '@/lib/market';
import { NETWORK_ORIGIN, shareLink, type InviteView } from '@/lib/market-deals';
import { formatPaisa } from '@/lib/money';
import { writeHundredths } from '@/lib/numbers';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

type Listing = ListingView & {
  deal_mode: 'OPEN' | 'APPROVAL';
  destination: string;
  /** A test shop's page is hidden: this opens it for an hour. */
  preview?: string | null;
  /** How long a lower deal waits before it reaches creators; absent from an older API, which has 7. */
  notice_days?: number;
  terms_history?: { version: number; change: string; created_at: string }[];
};

interface CreatorRow {
  id: string;
  status: 'ACTIVE' | 'PAUSED' | 'ENDED';
  counterpart: { name?: string; handle?: string | null; level?: number };
  links: { code: string; path: string; active: boolean }[];
  promo_code: { code: string } | null;
  clicks: { total: number; human: number };
  stats: { orders: number; delivered: number; earned_paisa: number };
}

interface Performance {
  totals: { clicks_30d: number; orders: number; delivered: number; earned_paisa: number };
  weeks: { week_start: string; orders: number; delivered: number }[];
  order_hours: number[];
  orders_counted: number;
}

interface Application {
  id: string;
  state: string;
  note: string | null;
  listing: { id?: string };
  counterpart: { name?: string; handle?: string | null; level?: number };
  requirements: { ok: boolean; unmet: string[] } | null;
}

interface Pick {
  handle: string;
  name: string;
  reason_chips: { code: string; en: string; bn: string }[];
  invite_capped: boolean;
}

type Tab = 'creators' | 'requests' | 'perf' | 'terms';
const TONE = { ACTIVE: 'good', PENDING_REVIEW: 'warn', REJECTED: 'bad', PAUSED: 'warn' } as const;

/**
 * L8 (`ListingSeller.dc.html`): one listing for its seller. Header (status,
 * terms in one line, copy deal page link, edit, pause), KPIs, tabs Creators ·
 * Requests · Performance · Deal terms, and on the side "Invite more creators"
 * and the deal page. Every number is real (B4, B5); D7: the page is reached
 * only while deals are OPEN (it sits under the Deals gate).
 */
export function ListingSeller({ id }: { id: string }) {
  const { t, locale } = useSession();
  const listing = useApi<Listing>(`/market/listings/${id}`);
  const creators = useApi<{ items: CreatorRow[] }>(`/market/listings/${id}/creators`);
  const perf = useApi<Performance>(`/market/listings/${id}/performance`, { weeks: 4 });
  const apps = useApi<{ items: Application[] }>('/market/applications', { state: 'PENDING' });
  const picks = useApi<{ items: Pick[] }>(
    listing.data?.status === 'ACTIVE' ? '/discovery/creators/recommended' : null,
    { listing_id: id },
  );
  const [tab, setTab] = useState<Tab>('creators');
  const [copied, setCopied] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const invites = useApi<{ items: InviteView[] }>('/market/invites');
  const percent = (text: string) => (locale === 'bn' ? toBnDigits(text) : text);
  const num = (n: number) => (locale === 'bn' ? toBnDigits(n.toLocaleString('en-IN')) : n.toLocaleString('en-IN'));
  const money = (paisa: number) => formatPaisa(paisa, { locale });

  async function copy(key: string, text: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(key);
    } catch {
      setCopied(null);
    }
  }

  async function act(work: () => Promise<unknown>, reload: () => void) {
    setError(null);
    try {
      await work();
      reload();
    } catch (caught) {
      setError(caught);
    }
  }

  if (listing.error) return <ErrorState error={listing.error} onRetry={listing.reload} />;
  const item = listing.data;
  if (!item) return null;
  const title = (locale === 'bn' && item.title_bn) || item.title_en;
  const terms = item.terms ?? {};
  const discount = Number(terms.customer_discount_bps ?? 0);
  const rows = creators.data?.items ?? [];
  const requests = (apps.data?.items ?? []).filter((a) => a.listing.id === id);
  const sent = (invites.data?.items ?? []).filter((i) => i.listing.id === id);
  const asked = new Set(sent.filter((i) => i.state === 'PENDING').map((i) => i.counterpart.handle));
  const clicksAll = rows.reduce((sum, row) => sum + row.clicks.human, 0);
  const totals = perf.data?.totals;
  const best = perf.data ? bestWindow(perf.data.order_hours, perf.data.orders_counted) : null;
  const pageUrl = `${NETWORK_ORIGIN}/deals/${item.slug}`;
  const previews = listingPreviews(item, NETWORK_ORIGIN, locale);
  const termsLine = [
    terms.basis === 'FIXED'
      ? t('lp.termsFixed', { amount: money(Number(terms.fixed_paisa_per_unit ?? 0)) })
      : t('lp.termsPct', { rate: percent(writeHundredths(Number(terms.rate_bps ?? 0))) }),
    discount ? t('lp.termsDiscount', { pct: percent(writeHundredths(discount)) }) : null,
    t('lp.termsOn', { dest: t(`ls.dest.${item.destination}` as StringKey) }),
  ]
    .filter(Boolean)
    .join(' · ');
  const maxWeek = Math.max(1, ...(perf.data?.weeks ?? []).map((w) => w.orders));
  const tabs: [Tab, string][] = [
    ['creators', t('lp.tabCreators', { n: num(rows.length) })],
    ['requests', t('lp.tabRequests', { n: num(requests.length) })],
    ['perf', t('lp.tabPerf')],
    ['terms', t('lp.tabTerms')],
  ];

  return (
    <div className="lp">
      <Link className="lp__back" href="/creators/work?tab=products">
        {t('lp.back')}
      </Link>
      <header className="lp__head">
        <div className="lp__title">
          <h1>{title}</h1>
          <Chip label={t(`lp.status.${item.status}` as StringKey)} tone={TONE[item.status as keyof typeof TONE] ?? 'neutral'} />
          <Chip label={t(item.deal_mode === 'APPROVAL' ? 'lp.approval' : 'lp.open')} />
          <p className="card__hint">{termsLine}</p>
          <p className="card__hint">
            {t('lp.creatorEarns', { amount: money(earnFromTerms(item.terms, item.display_price_paisa)) })}
          </p>
        </div>
        <div className="lp__actions">
          {item.status === 'ACTIVE' ? (
            <button type="button" className="btn" onClick={() => void copy('page', pageUrl)}>
              {copied === 'page' ? t('lp.copied') : t('lp.copyPage')}
            </button>
          ) : null}
          {item.status !== 'ENDED' ? (
            <Link className="btn" href={`/creators/deals/new?id=${item.id}`}>
              {t('lp.editListing')}
            </Link>
          ) : null}
          {item.status === 'ACTIVE' ? (
            <button type="button" className="btn" onClick={() => void act(() => api.post(`/market/listings/${id}/pause`), listing.reload)}>
              {t('lp.pause')}
            </button>
          ) : null}
          {item.status === 'PAUSED' ? (
            <button type="button" className="btn" onClick={() => void act(() => api.post(`/market/listings/${id}/resume`), listing.reload)}>
              {t('lp.resume')}
            </button>
          ) : null}
        </div>
      </header>
      {error ? <ErrorState error={error} /> : null}
      <div className="lp__kpis" data-testid="listing-kpis">
        {[
          ['lp.kClicks', totals ? num(totals.clicks_30d) : '…'],
          ['lp.kOrders', totals ? num(totals.orders) : '…'],
          ['lp.kDelivered', totals ? num(totals.delivered) : '…'],
          ['lp.kConv', totals ? percent(conversion(totals.orders, clicksAll) ?? '—') : '…'],
          ['lp.kEarned', totals ? money(totals.earned_paisa) : '…'],
        ].map(([label, value]) => (
          <div key={label} className="lp__kpi">
            <div className="tile__label">{t(label as StringKey)}</div>
            <div className="lp__kpiValue">{value}</div>
          </div>
        ))}
      </div>
      <div className="lp__grid">
        <section className="card lp__main">
          <div className="tabbar" role="tablist" aria-label={title}>
            {tabs.map(([key, label]) => (
              <button
                key={key}
                type="button"
                role="tab"
                className="tabbar__tab"
                aria-selected={tab === key}
                onClick={() => setTab(key)}
              >
                {label}
              </button>
            ))}
          </div>
          {tab === 'creators' ? (
            <div className="card__body">
              {creators.error ? <ErrorState error={creators.error} onRetry={creators.reload} /> : null}
              {creators.data && rows.length === 0 ? <EmptyState title={t('lp.noCreators')} /> : null}
              {rows.length ? (
                <div className="lp__tablewrap">
                  <table className="table lp__table">
                    <thead>
                      <tr>
                        <th scope="col">{t('lp.colCreator')}</th>
                        <th scope="col">{t('lp.colCode')}</th>
                        <th scope="col">{t('lp.colLink')}</th>
                        <th scope="col">{t('lp.colClicks')}</th>
                        <th scope="col">{t('lp.colOrders')}</th>
                        <th scope="col">{t('lp.colDelivered')}</th>
                        <th scope="col">{t('lp.colEarned')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {rows.map((row) => {
                        const link = row.links.find((l) => l.active) ?? row.links[0];
                        return (
                          <tr key={row.id}>
                            <th scope="row" data-label={t('lp.colCreator')}>
                              {row.counterpart.name || row.counterpart.handle || '—'}
                              <div className="table__sub">
                                {row.counterpart.handle ? `@${row.counterpart.handle} · ` : ''}
                                {t(`lp.cstatus.${row.status}` as StringKey)}
                              </div>
                            </th>
                            <td data-label={t('lp.colCode')}>
                              <b>{row.promo_code?.code ?? '—'}</b>
                            </td>
                            <td data-label={t('lp.colLink')}>
                              {link ? (
                                <button type="button" className="btn btn--sm" onClick={() => void copy(row.id, shareLink(link.code))}>
                                  {copied === row.id ? t('lp.copiedShort') : t('lp.copy')}
                                </button>
                              ) : (
                                '—'
                              )}
                            </td>
                            <td data-label={t('lp.colClicks')}>{num(row.clicks.human)}</td>
                            <td data-label={t('lp.colOrders')}>{num(row.stats.orders)}</td>
                            <td data-label={t('lp.colDelivered')}>{num(row.stats.delivered)}</td>
                            <td data-label={t('lp.colEarned')}>{money(row.stats.earned_paisa)}</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              ) : null}
              <div className="lp__addorder">
                <span>{t('lp.addOrderLine')}</span>
                <Link className="btn btn--sm" href="/creators/orders?add=1">
                  {t('lp.addOrder')}
                </Link>
              </div>
            </div>
          ) : null}
          {tab === 'requests' ? (
            <div className="card__body lp__requests">
              {apps.error ? <ErrorState error={apps.error} onRetry={apps.reload} /> : null}
              {apps.data && requests.length === 0 ? <EmptyState title={t('lp.noRequests')} /> : null}
              {requests.map((r) => (
                <div key={r.id} className="lp__request">
                  <div>
                    <b>{r.counterpart.name || r.counterpart.handle}</b>{' '}
                    {r.counterpart.handle ? <span className="table__sub">@{r.counterpart.handle}</span> : null}
                    {r.requirements ? (
                      <div className={r.requirements.ok ? 'chip chip--good' : 'chip chip--warn'}>
                        {r.requirements.ok
                          ? t('lp.match')
                          : t('lp.noMatch', { what: r.requirements.unmet.map((k) => t(`lp.req.${k}` as StringKey)).join(', ') })}
                      </div>
                    ) : null}
                    {r.note ? <p>“{r.note}”</p> : null}
                  </div>
                  <div className="lp__requestActions">
                    <button
                      type="button"
                      className="btn btn--primary btn--sm"
                      onClick={() =>
                        void act(() => api.post(`/market/applications/${r.id}/approve`), () => {
                          apps.reload();
                          creators.reload();
                        })
                      }
                    >
                      {t('lp.approve')}
                    </button>
                    <button
                      type="button"
                      className="btn btn--sm"
                      onClick={() => void act(() => api.post(`/market/applications/${r.id}/decline`, {}), apps.reload)}
                    >
                      {t('lp.decline')}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          ) : null}
          {tab === 'perf' ? (
            <div className="card__body">
              {perf.error ? <ErrorState error={perf.error} onRetry={perf.reload} /> : null}
              <div className="tile__label">{t('lp.perfTitle')}</div>
              <div className="lp__bars" role="img" aria-label={t('lp.perfTitle')}>
                {(perf.data?.weeks ?? []).map((w) => (
                  <div key={w.week_start} className="lp__bar">
                    <span className="table__sub">{t('lp.perfWeek', { o: num(w.orders), d: num(w.delivered) })}</span>
                    <span className="lp__barFill" style={{ height: `${Math.round((w.orders / maxWeek) * 100)}%` }} />
                    <span className="table__sub">
                      {t('lp.weekOf', {
                        date: new Date(`${w.week_start}T00:00:00+06:00`).toLocaleDateString(locale === 'bn' ? 'bn-BD' : 'en-GB', {
                          day: 'numeric',
                          month: 'short',
                          timeZone: 'Asia/Dhaka',
                        }),
                      })}
                    </span>
                  </div>
                ))}
              </div>
              <p className="card__hint">
                {best ? t('lp.best', { from: hourLabel(best.from, locale), to: hourLabel(best.to, locale) }) : t('lp.bestNone')}
              </p>
              {/* A1: the listing's Performance opens Analytics filtered to it. */}
              <Link className="btn btn--sm" href={`/analytics?listing=${encodeURIComponent(id)}`} data-testid="listing-analytics-link">
                {t('an.seeAll')}
              </Link>
            </div>
          ) : null}
          {tab === 'terms' ? (
            <div className="card__body lp__terms">
              {[...(item.terms_history ?? [])].reverse().map((row) => (
                <div key={row.version} className="lp__version">
                  <b>{t('lp.version', { n: num(row.version) })}</b>
                  <span>
                    {new Date(row.created_at).toLocaleDateString(locale === 'bn' ? 'bn-BD' : 'en-GB', { timeZone: 'Asia/Dhaka' })} ·{' '}
                    {t(`lp.change.${row.change}` as StringKey)}
                  </span>
                </div>
              ))}
              <p className="card__hint">{item.notice_days === 0 ? t('lp.noticeNone') : t('lp.noticeRule', { days: num(item.notice_days ?? 7) })}</p>
            </div>
          ) : null}
        </section>
        <aside className="lp__side">
          <section className="card card__body">
            <h2 className="card__title">{t('lp.invite')}</h2>
            <p className="card__hint">{t('lp.inviteBody')}</p>
            {(picks.data?.items ?? []).slice(0, 3).map((pick) => (
              <div key={pick.handle} className="lp__pick">
                <span>
                  <b>{pick.name || pick.handle}</b>
                  <br />
                  <span className="table__sub">{pick.reason_chips[0] ? (locale === 'bn' ? pick.reason_chips[0].bn : pick.reason_chips[0].en) : `@${pick.handle}`}</span>
                </span>
                <button
                  type="button"
                  className="btn btn--sm"
                  disabled={asked.has(pick.handle) || pick.invite_capped}
                  onClick={() =>
                    void act(() => api.post('/market/invites', { listing_id: id, handle: pick.handle }), () => {
                      toast(t('deal.invite.sent', { handle: pick.handle }));
                      invites.reload();
                    })
                  }
                >
                  {asked.has(pick.handle) ? t('sh.invited') : t('sh.invite')}
                </button>
              </div>
            ))}
            <Link className="btn btn--sm" href="/creators/explore?tab=recommended">
              {t('lp.inviteGo')}
            </Link>
          </section>
          {invites.error || sent.length ? (
            <section className="card card__body" data-testid="listing-invited">
              <h2 className="card__title">{t('lp.invited')}</h2>
              {invites.error ? <ErrorState error={invites.error} onRetry={invites.reload} /> : null}
              {sent.map((invite) => (
                <div key={invite.id} className="lp__pick">
                  <span>
                    <b>{invite.counterpart.name || invite.counterpart.handle}</b>
                    <br />
                    <span className="table__sub">@{invite.counterpart.handle}</span>
                  </span>
                  <Chip
                    label={t(`deal.state.${invite.state}`)}
                    tone={invite.state === 'ACCEPTED' ? 'good' : invite.state === 'PENDING' ? 'warn' : 'neutral'}
                  />
                  {invite.state === 'PENDING' ? (
                    <button
                      type="button"
                      className="btn btn--ghost btn--sm"
                      onClick={() => void act(() => api.post(`/market/invites/${invite.id}/withdraw`), invites.reload)}
                    >
                      {t('deal.withdraw')}
                    </button>
                  ) : null}
                </div>
              ))}
            </section>
          ) : null}
          <section className="card card__body">
            <h2 className="card__title">{t('lp.pageTitle')}</h2>
            {item.status === 'ACTIVE' ? (
              <>
                <div className="lp__url">{pageUrl.replace('https://', '')}</div>
                <p className="card__hint">{t('lp.pageBody')}</p>
                {previews.map(({ kind, href }) => (
                  <p key={kind} className="card__hint">
                    {href ? (
                      <a href={href} target="_blank" rel="noreferrer" data-testid={`preview-${kind.toLowerCase()}`}>
                        {t(`lp.page${kind}` as StringKey)}
                      </a>
                    ) : null}{' '}
                    {t(`lp.page${kind}.hint` as StringKey)}
                  </p>
                ))}
              </>
            ) : (
              <p className="card__hint">{t('lp.pageNotLive')}</p>
            )}
          </section>
        </aside>
      </div>
    </div>
  );
}
