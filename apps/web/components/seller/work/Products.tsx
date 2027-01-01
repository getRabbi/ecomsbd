'use client';

import Link from 'next/link';
import { useState } from 'react';

import { Face } from '@/components/market-v2/Face';
import { Holding, Nothing, Pill, Thumb, useSums, useTitle, type PillTone } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import { earnFromTerms } from '@/lib/listings';
import type { ListingView } from '@/lib/market';
import { rateLabel } from '@/lib/market-deals';
import { productState, sortProducts, type ProductState } from '@/lib/seller-work';
import { useApi } from '@/lib/useApi';

const TONE: Record<ProductState, PillTone> = { on: 'good', low: 'wait', out: 'bad', paused: 'plain', draft: 'plain', review: 'wait', rejected: 'bad', ended: 'plain' };

/** The products creators sell for the shop (WorkProducts.dc.html): what each pays, who sells it, what came of it. */
export function Products() {
  const { t, locale, money, num, count } = useSums();
  const titleOf = useTitle();
  const listings = useApi<{ items: ListingView[] }>('/market/listings', { results: true });
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState<string | null>(null);
  // Ending cannot be taken back, so it asks once more, in the row itself.
  const [ending, setEnding] = useState<string | null>(null);

  async function act(id: string, action: 'pause' | 'resume' | 'end') {
    setBusy(id);
    setError(null);
    try {
      await api.post(`/market/listings/${id}/${action}`);
      setEnding(null);
      listings.reload();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(null);
    }
  }

  if (listings.error && !listings.data) return <ErrorState error={listings.error} onRetry={listings.reload} />;
  if (!listings.data) return <Holding height={300} />;
  const items = sortProducts(listings.data.items);
  if (!items.length) {
    return (
      <Nothing title={t('s.prod.none')} hint={t('s.prod.noneHint')}>
        <Link className="sf-btn sf-btn--main" href="/creators/deals/new">
          {t('s.work.post')}
        </Link>
      </Nothing>
    );
  }
  return (
    <section className="sf-card sl-goods" data-testid="products">
      {error ? <ErrorState error={error} /> : null}
      <table className="sl-table sl-stack">
        <thead>
          <tr>
            <th scope="col">{t('s.offer.product')}</th>
            <th scope="col">{t('s.prod.earns')}</th>
            <th scope="col">{t('nav.creators')}</th>
            <th scope="col">{t('s.prod.delivered')}</th>
            <th scope="col">{t('s.prod.sales')}</th>
            <th scope="col">{t('s.prod.state')}</th>
            <th scope="col">
              <span className="sr-only">{t('s.prod.change')}</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {items.map((item) => {
            const title = titleOf(item);
            const state = productState(item);
            const made = item.results;
            return (
              <tr key={item.id} data-testid="product-row">
                <th scope="row">
                  <Link href={`/creators/deals/${item.id}`} data-testid="listing-open">
                    <Thumb url={item.image_urls[0] ?? null} name={title} size={42} />
                    <span>
                      {title}
                      <small>{t('s.prod.price', { sum: money(item.display_price_paisa) })}</small>
                    </span>
                  </Link>
                </th>
                <td data-label={t('s.prod.earns')}>
                  <span>
                    <b>{money(earnFromTerms(item.terms, item.display_price_paisa))}</b>
                    {item.terms?.basis === 'PERCENT' ? <small>{rateLabel(item.terms, locale)}</small> : null}
                  </span>
                </td>
                <td data-label={t('nav.creators')}>{made?.creators_count ? <Faces people={made.creators} all={made.creators_count} /> : num(0)}</td>
                <td data-label={t('s.prod.delivered')}>{count(made?.delivered ?? 0)}</td>
                <td data-label={t('s.prod.sales')}>{money(made?.sales_paisa ?? 0)}</td>
                <td data-label={t('s.prod.state')}>
                  <Pill tone={TONE[state]}>{t(`s.prod.is.${state}`, { n: made?.stock ?? 0 })}</Pill>
                </td>
                <td>
                  <span className="sl-goods__acts">
                    {ending === item.id ? (
                      <>
                        <small>{t('s.prod.endSure')}</small>
                        <button type="button" className="sf-btn" onClick={() => setEnding(null)}>
                          {t('mv.cancel')}
                        </button>
                        <button type="button" className="sf-btn sf-btn--main" disabled={busy === item.id} onClick={() => void act(item.id, 'end')}>
                          {t('s.prod.end')}
                        </button>
                      </>
                    ) : (
                      <>
                        {item.status === 'PAUSED' ? (
                          <button type="button" className="sf-btn sf-btn--soft" disabled={busy === item.id} onClick={() => void act(item.id, 'resume')}>
                            {t('s.prod.resume')}
                          </button>
                        ) : null}
                        {item.status === 'ENDED' ? null : (
                          <Link className="sf-btn" href={`/creators/deals/new?id=${item.id}`}>
                            {t('s.prod.edit')}
                          </Link>
                        )}
                        {item.status === 'ENDED' ? null : (
                          <details className="sl-dots">
                            <summary aria-label={t('s.prod.moreOf', { name: title })}>⋯</summary>
                            <div>
                              {item.status === 'ACTIVE' ? (
                                <button type="button" disabled={busy === item.id} onClick={() => void act(item.id, 'pause')}>
                                  {t('s.prod.pause')}
                                </button>
                              ) : null}
                              <button type="button" onClick={() => setEnding(item.id)}>
                                {t('s.prod.end')}
                              </button>
                            </div>
                          </details>
                        )}
                      </>
                    )}
                  </span>
                  {item.status === 'REJECTED' && item.moderation_reason ? <small>{item.moderation_reason}</small> : null}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </section>
  );
}

function Faces({ people, all }: { people: { name: string; handle: string | null; avatar_url: string | null }[]; all: number }) {
  const { t, num } = useSums();
  return (
    <span className="sl-faces" role="img" aria-label={t('s.prod.sellers', { n: all })}>
      {people.map((one, index) => (
        <Face key={one.handle ?? index} name={one.name} url={one.avatar_url} size={30} />
      ))}
      {all > people.length ? <small>+{num(all - people.length)}</small> : null}
    </span>
  );
}
