'use client';

import Link from 'next/link';
import { useState } from 'react';

import { InviteButton, type CreatorActions, type Subject } from '@/components/market-v2/actions';
import { useSums } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import { featureOpen } from '@/lib/features';
import { earnFromTerms } from '@/lib/listings';
import type { ListingView } from '@/lib/market';
import { firstName } from '@/lib/market-v2';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

/** Sell on commission with one creator: which product, what they earn, and the invite. */
export function SellOffer({ subject, actions, onHire, closed }: { subject: Subject; actions: CreatorActions; /** Only where a paid job may be ordered (D9). */ onHire?: () => void; /** A paid goal, but this creator takes no jobs. */ closed: boolean }) {
  const { t, locale, money } = useSums();
  const { me, can } = useShop();
  const open = featureOpen(me, 'deals') && can('market.view');
  const products = useApi<{ items: ListingView[] }>(open ? '/market/listings' : null, { status: 'ACTIVE' });
  const [picked, setPicked] = useState('');
  const items = products.data?.items ?? [];
  const item = items.find((one) => one.id === picked) ?? items[0];
  const { creator } = subject;
  const name = firstName(creator.name);
  const problem = actions.problem(creator.handle);
  const pays = item ? money(earnFromTerms(item.terms, item.display_price_paisa)) : null;
  const own: Subject = { ...subject, listingId: item?.id };
  const nothing = actions.gate === 'open' && products.data !== null && !items.length;
  const main = nothing ? (
    <Link className="sf-btn sf-btn--main sf-btn--big" href="/creators/deals/new">
      {t('s.work.post')}
    </Link>
  ) : (
    <InviteButton subject={own} actions={actions} className="mv-btn--big" testId="profile-invite" />
  );
  return (
    <section className="sf-card sl-offer" aria-label={t('s.offer.sellTitle', { name })} data-testid="hire-panel">
      <h2>{t('s.offer.sellTitle', { name })}</h2>
      {closed ? <p className="sf-soft">{t('s.offer.closed', { name })}</p> : null}
      <p>{t('s.offer.sellBody', { name })}</p>
      {items.length ? (
        <label className="sf-field">
          <span>{t('s.offer.product')}</span>
          <select className="sf-input" value={item?.id} onChange={(event) => setPicked(event.target.value)}>
            {items.map((one) => (
              <option key={one.id} value={one.id}>
                {(locale === 'bn' && one.title_bn) || one.title_en}
              </option>
            ))}
          </select>
        </label>
      ) : nothing ? (
        <p className="sf-soft">{t('mv.i.none', { name })}</p>
      ) : null}
      {pays ? (
        <dl className="sl-sumbox">
          <div className="sl-sumbox__all">
            <dt>{t('s.offer.earns', { name })}</dt>
            <dd data-testid="sell-pays">{pays}</dd>
          </div>
        </dl>
      ) : null}
      {pays ? <p className="sf-soft">{t('s.offer.sellFee')}</p> : null}
      {problem ? <ErrorState error={problem} /> : null}
      {main}
      {onHire ? (
        <button type="button" className="sf-link" onClick={onHire} data-testid="to-hire">
          {t('s.offer.orHire', { name })}
        </button>
      ) : null}
      {pays ? (
        <div className="mv-bar sl-paybar" data-testid="price-bar">
          <span className="mv-grow">
            <span>{t('s.find.each')}</span>
            <b>{pays}</b>
          </span>
          <InviteButton subject={own} actions={actions} />
        </div>
      ) : null}
    </section>
  );
}
