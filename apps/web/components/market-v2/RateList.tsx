'use client';

import '@/lib/market-v2-register';
import './market-v2.css';

import type { RatePackage } from '@/lib/channel';
import { packagePrice, platformLabel, type PackagePrice } from '@/lib/market-v2';
import { formatPaisa } from '@/lib/money';
import { useSession } from '@/lib/session';

import { useFormatLabel } from './CreatorCardV2';
import { FormatIcon } from './icons';

const iconOf = (pack: RatePackage, price: PackagePrice) =>
  price.basis === 'DELIVERY' ? 'COMMISSION_ONLY' : price.basis === 'TOTAL' ? pack.format : 'BY_VIEWS';

/** "Facebook · 5 days · 2 changes · plus commission". */
function usePackageLine(): (pack: RatePackage, price: PackagePrice) => string {
  const { t, locale } = useSession();
  return (pack, price) => {
    const money = (paisa: number) => formatPaisa(paisa, { locale });
    const base = pack.terms.base_paisa;
    return [
      platformLabel(pack.platform),
      price.basis === 'DELIVERY' ? t('mv.p.onDelivery') : '',
      price.basis === 'VIEWS' && price.capPaisa ? t('mv.p.upTo', { price: money(price.capPaisa) }) : '',
      price.basis === 'CLICKS' && price.capPaisa ? t('mv.p.upToClicks', { price: money(price.capPaisa) }) : '',
      typeof base === 'number' && base > 0 ? t('mv.p.plusBase', { price: money(base) }) : '',
      t('mv.days', { n: pack.delivery_days }),
      pack.revisions ? t('mv.changes', { n: pack.revisions }) : '',
      price.plusCommission && price.basis !== 'DELIVERY' ? t('mv.p.plusCommission') : '',
    ]
      .filter(Boolean)
      .join(' · ');
  };
}

/** The packages; picking one fills the price panel. */
export function RateList({ packages, picked, onPick }: { packages: RatePackage[]; picked: string | null; onPick: (id: string) => void }) {
  const { t, locale } = useSession();
  const formatLabel = useFormatLabel();
  const line = usePackageLine();
  return (
    <section id="rates" className="mv-panel mv-block">
      <div className="mv-head">
        <h2>{t('mv.p.rates')}</h2>
        <span className="mv-soft">{t('mv.p.pick')}</span>
      </div>
      <div className="mv-rates" data-testid="creator-rates">
        {packages.map((pack) => {
          const price = packagePrice(pack.terms);
          return (
            <button key={pack.id} type="button" className="mv-rate" aria-pressed={pack.id === picked} onClick={() => onPick(pack.id)}>
              <span className="mv-rate__icon">
                <FormatIcon format={iconOf(pack, price)} />
              </span>
              <span className="mv-grow">
                <b>{pack.title ?? formatLabel(pack.format)}</b>
                <span>{line(pack, price)}</span>
              </span>
              <span className="mv-rate__price">
                <b>{price.paisa === null ? t('mv.p.commission') : formatPaisa(price.paisa, { locale })}</b>
                {price.basis === 'TOTAL' ? null : (
                  <span>{t(price.basis === 'VIEWS' ? 'mv.p.per1000' : price.basis === 'CLICKS' ? 'mv.p.perClick' : 'mv.p.perDelivery')}</span>
                )}
              </span>
            </button>
          );
        })}
      </div>
    </section>
  );
}
