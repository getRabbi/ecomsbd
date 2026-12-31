'use client';

import Link from 'next/link';
import { useState } from 'react';

import { Face } from '@/components/market-v2/Face';
import { Panel, Pill, useSums } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import { platformName } from '@/lib/channel';
import { rateLabel, type ApplicationView, type ClaimView, type Counterpart, type InviteView, type ListingCard, type SampleView } from '@/lib/market-deals';
import { firstName, shortCount } from '@/lib/market-v2';
import { knownAbout } from '@/lib/seller-work';
import { useApi, type AsyncState } from '@/lib/useApi';

type Items<T> = AsyncState<{ items: T[] }>;

const pageOf = (who: Counterpart) => (who.handle ? `/creators/profile?handle=${encodeURIComponent(who.handle)}` : null);

function useThing() {
  const { locale } = useSums();
  return (listing: Partial<ListingCard>) => (locale === 'bn' ? listing.title_bn : null) ?? listing.title_en ?? '';
}

/** Runs an answer, says what went wrong, and reads the lists again. */
function useAnswer(done: () => void) {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  async function answer<T>(id: string, path: string, body?: unknown): Promise<T | null> {
    setBusy(id);
    setError(null);
    try {
      const result = await api.post<T>(path, body);
      done();
      return result;
    } catch (caught) {
      setError(caught);
      return null;
    } finally {
      setBusy(null);
    }
  }
  return { busy, error, answer };
}

/** Creators who want to sell a product: who they are in numbers, what they wrote, what it costs. */
export function RequestCards({ quiet = false }: { quiet?: boolean }) {
  const { t, locale, money, num } = useSums();
  const thing = useThing();
  const asked = useApi<{ items: (ApplicationView & { per_delivered_paisa?: number | null })[] }>('/market/applications', { state: 'PENDING' });
  const samples = useApi<{ items: SampleView[] }>('/market/sample-requests', { state: 'PENDING' });
  const { busy, error, answer } = useAnswer(() => {
    asked.reload();
    samples.reload();
  });
  const items = asked.data?.items ?? [];
  // A sample that somebody asked for together with the product is said on their card.
  const sampleOf = (item: ApplicationView) => samples.data?.items.find((one) => one.counterpart.handle === item.counterpart.handle && one.listing.id === item.listing.id);
  const alone = (samples.data?.items ?? []).filter((one) => !items.some((item) => sampleOf(item)?.id === one.id));
  return (
    <>
      {asked.error && !asked.data ? <ErrorState error={asked.error} onRetry={asked.reload} /> : null}
      {error ? <ErrorState error={error} /> : null}
      {!quiet && asked.data && samples.data && !items.length && !alone.length ? (
        <Panel title={t('s.req.none')}>
          <p className="sf-soft">{t('s.req.noneHint')}</p>
        </Panel>
      ) : null}
      {items.map((item) => {
        const who = item.counterpart;
        const name = who.name ?? '';
        const sample = sampleOf(item);
        const page = pageOf(who);
        const known = knownAbout(who, {
          on: (platform) => platformName(platform),
          followers: (n) => t('s.req.followers', { count: shortCount(n, locale) }),
          views: (n) => t('s.req.views', { count: shortCount(n, locale) }),
          arrive: (pct) => t('s.req.arrive', { pct: num(pct) }),
        });
        return (
          <article key={item.id} className="sf-card sl-ask" data-testid="request-card">
            <div className="sl-ask__top">
              <Face name={name} url={who.avatar_url ?? null} niche={who.niches?.[0]} size={72} />
              <div className="sl-ask__words">
                <h2>{t('s.req.wants', { name: firstName(name), thing: thing(item.listing) })}</h2>
                <p className="sl-soft">{known.length ? known.join(', ') : t('s.req.new')}</p>
                {item.note ? <p>“{item.note}”</p> : null}
                {page ? (
                  <Link className="sf-link" href={page}>
                    {t('s.req.page')}
                  </Link>
                ) : null}
              </div>
              <div className="sl-acts">
                <button type="button" className="sf-btn" disabled={busy === item.id} onClick={() => void answer(item.id, `/market/applications/${item.id}/decline`, {})} data-testid="request-no">
                  {t('s.req.no')}
                </button>
                <button type="button" className="sf-btn sf-btn--main" disabled={busy === item.id} onClick={() => void answer(item.id, `/market/applications/${item.id}/approve`)} data-testid="request-yes">
                  {t('s.req.yes')}
                </button>
              </div>
            </div>
            <p className="sl-ask__cost">
              {item.per_delivered_paisa ? t('s.req.earns', { name: firstName(name), sum: money(item.per_delivered_paisa) }) : ''}{' '}
              {sample ? t(sample.district ? 's.req.sample' : 's.req.sampleNoPlace', { place: sample.district ?? '' }) : ''}
            </p>
          </article>
        );
      })}
      {alone.map((item) => (
        <article key={item.id} className="sf-card sl-ask" data-testid="sample-card">
          <div className="sl-ask__top">
            <Face name={item.counterpart.name ?? ''} url={item.counterpart.avatar_url ?? null} niche={item.counterpart.niches?.[0]} size={72} />
            <div className="sl-ask__words">
              <h2>{t('s.req.wantsSample', { name: firstName(item.counterpart.name ?? ''), thing: thing(item.listing) })}</h2>
              <p className="sl-soft">{t(item.district ? 's.req.sampleTo' : 's.req.sampleFree', { place: item.district ?? '' })}</p>
              {item.note ? <p>“{item.note}”</p> : null}
            </div>
            <div className="sl-acts">
              <button type="button" className="sf-btn" disabled={busy === item.id} onClick={() => void answer(item.id, `/market/sample-requests/${item.id}/decline`, {})}>
                {t('s.req.no')}
              </button>
              <button type="button" className="sf-btn sf-btn--main" disabled={busy === item.id} onClick={() => void answer(item.id, `/market/sample-requests/${item.id}/approve`)}>
                {t('s.req.send')}
              </button>
            </div>
          </div>
        </article>
      ))}
    </>
  );
}

/** Samples the shop sent, each a zero-price order, and the ones it said no to. */
export function SentSamples() {
  const { t, dayMonth } = useSums();
  const thing = useThing();
  const samples: Items<SampleView> = useApi('/market/sample-requests');
  const items = (samples.data?.items ?? []).filter((item) => item.state !== 'PENDING');
  if (!items.length) return null;
  return (
    <Panel title={t('s.req.samples')} testId="samples">
      <ul className="sl-list">
        {items.map((item) => (
          <li key={item.id}>
            <span className="sl-list__words">
              <b>{item.counterpart.name}</b>
              <small>{[thing(item.listing), dayMonth(item.created_at)].filter(Boolean).join(', ')}</small>
            </span>
            {item.order_number ? (
              <Link className="sf-link" href={`/orders?order=${item.order_id}`}>
                {t('s.req.order', { number: item.order_number })}
              </Link>
            ) : (
              <Pill tone={item.state === 'APPROVED' ? 'good' : 'plain'}>{t(`s.inv.${item.state === 'APPROVED' ? 'ACCEPTED' : item.state}`)}</Pill>
            )}
          </li>
        ))}
      </ul>
    </Panel>
  );
}

/** "This order came from me": a creator names an order number, the shop looks and decides. */
export function Claims() {
  const { t } = useSums();
  const claims: Items<ClaimView> = useApi('/market/attribution-claims', { state: 'PENDING' });
  const { busy, error, answer } = useAnswer(claims.reload);
  const items = claims.data?.items ?? [];
  if (!items.length) return null;
  return (
    <Panel title={t('s.claim.title')} testId="claims">
      <p className="sf-soft">{t('s.claim.hint')}</p>
      {error ? <ErrorState error={error} /> : null}
      <ul className="sl-list">
        {items.map((claim) => (
          <li key={claim.id}>
            <span className="sl-list__words">
              <b>{claim.order_number}</b>
              <small>{[claim.creator_handle ? `@${claim.creator_handle}` : '', claim.note ?? ''].filter(Boolean).join(', ')}</small>
            </span>
            <button type="button" className="sf-btn" disabled={busy === claim.id} onClick={() => void answer(claim.id, `/market/attribution-claims/${claim.id}/decide`, { approve: false })}>
              {t('s.claim.no')}
            </button>
            <button type="button" className="sf-btn sf-btn--main" disabled={busy === claim.id} onClick={() => void answer(claim.id, `/market/attribution-claims/${claim.id}/decide`, { approve: true })}>
              {t('s.claim.yes')}
            </button>
          </li>
        ))}
      </ul>
    </Panel>
  );
}

const INVITE_TONE = { PENDING: 'wait', ACCEPTED: 'good', DECLINED: 'plain', WITHDRAWN: 'plain', EXPIRED: 'plain' } as const;

/** The invites the shop sent and what became of them. */
export function InvitesSent({ invites }: { invites: Items<InviteView> }) {
  const { t, locale, dayMonth } = useSums();
  const thing = useThing();
  const { busy, error, answer } = useAnswer(invites.reload);
  const items = invites.data?.items ?? [];
  if (invites.error && !invites.data) return <ErrorState error={invites.error} onRetry={invites.reload} />;
  if (!items.length) return null;
  return (
    <Panel title={t('s.inv.title')} testId="invites-sent">
      {error ? <ErrorState error={error} /> : null}
      <table className="sl-table sl-stack sl-invites">
        <thead>
          <tr>
            <th scope="col">{t('s.inv.creator')}</th>
            <th scope="col">{t('s.offer.product')}</th>
            <th scope="col">{t('s.inv.rate')}</th>
            <th scope="col">{t('s.inv.sent')}</th>
            <th scope="col">{t('s.prod.state')}</th>
          </tr>
        </thead>
        <tbody>
          {items.map((item) => {
            const who = item.counterpart;
            const page = pageOf(who);
            const words = (
              <>
                <Face name={who.name ?? ''} url={who.avatar_url ?? null} niche={who.niches?.[0]} size={42} />
                <span>
                  {who.name}
                  <small>{who.platform ? platformName(who.platform) : who.handle ? `@${who.handle}` : ''}</small>
                </span>
              </>
            );
            return (
              <tr key={item.id}>
                <th scope="row">{page ? <Link href={page}>{words}</Link> : <span className="sl-table__who">{words}</span>}</th>
                <td data-label={t('s.offer.product')}>{thing(item.listing)}</td>
                <td data-label={t('s.inv.rate')}>{item.terms ? rateLabel(item.terms, locale) : '–'}</td>
                <td data-label={t('s.inv.sent')}>{item.created_at ? dayMonth(item.created_at) : ''}</td>
                <td data-label={t('s.prod.state')}>
                  <span className="sl-goods__acts">
                    <Pill tone={INVITE_TONE[item.state]}>{t(`s.inv.${item.state}`)}</Pill>
                    {item.state === 'PENDING' ? (
                      <button type="button" className="sf-link" disabled={busy === item.id} onClick={() => void answer(item.id, `/market/invites/${item.id}/withdraw`)}>
                        {t('s.inv.takeBack')}
                      </button>
                    ) : null}
                  </span>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </Panel>
  );
}
