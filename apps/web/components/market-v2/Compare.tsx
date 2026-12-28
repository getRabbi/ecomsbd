'use client';

import '@/lib/market-v2-register';
import './market-v2.css';
import Link from 'next/link';
import { useState } from 'react';

import { ErrorState, LoadingBlock } from '@/components/ui';
import { percent } from '@/lib/channel';
import { inDigits } from '@/lib/digits';
import type { CompareCard } from '@/lib/hire-explore';
import type { StringKey } from '@/lib/i18n';
import { ratingText } from '@/lib/market-trust';
import {
  compareFormat,
  compareFormats,
  comparePrice,
  compareRows,
  fromExplore,
  shortCount,
  TILE_FORMATS,
  type CompareKey,
  type CompareRow,
  type CreatorModel,
} from '@/lib/market-v2';
import { formatPaisa } from '@/lib/money';
import type { NetLocale } from '@/lib/network';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

import { InviteButton, type CreatorActions } from './actions';
import { creatorHref, useFormatLabel, useWhere } from './CreatorCardV2';
import { Face } from './Face';
import { CROSS, Line } from './icons';
import { Modal } from './Modal';

/** The dark bar at the bottom while creators are picked, and the table it opens. */
export function CompareTray({ picked, format, actions, onClear }: { picked: CreatorModel[]; format: string | null; actions: CreatorActions; onClear: () => void }) {
  const { t } = useSession();
  const [open, setOpen] = useState(false);
  if (!picked.length) return null;
  return (
    <div className="mv-tray" data-testid="compare-tray">
      <span className="mv-tray__faces" aria-hidden="true">
        {picked.map((c) => (
          <Face key={c.handle} name={c.name} url={c.photo} niche={c.niches[0]} size={40} />
        ))}
      </span>
      <span className="mv-tray__count" role="status">{picked.length > 1 ? t('mv.x.picked', { n: picked.length }) : t('mv.x.onlyOne')}</span>
      <button type="button" className="mv-btn mv-btn--main" disabled={picked.length < 2} onClick={() => setOpen(true)} data-testid="compare-open">
        {t('mv.x.compare')}
      </button>
      <button type="button" className="mv-icon mv-icon--light" onClick={onClear} aria-label={t('mv.x.clear')}>
        <Line d={CROSS} />
      </button>
      {open ? <CompareDialog handles={picked.map((c) => c.handle)} format={format} actions={actions} onClose={() => setOpen(false)} /> : null}
    </div>
  );
}

function CompareDialog({ handles, format, actions, onClose }: { handles: string[]; format: string | null; actions: CreatorActions; onClose: () => void }) {
  const { t } = useSession();
  const answer = useApi<{ items: CompareCard[] }>(`/creators/compare?ids=${handles.map(encodeURIComponent).join(',')}`);
  return (
    <Modal label={t('mv.x.compareTitle')} className="mv-sheet mv-sheet--wide" onClose={onClose}>
      <div className="mv-sheet__box" data-testid="compare-dialog">
        <div className="mv-head">
          <h2>{t('mv.x.compareTitle')}</h2>
          <button type="button" className="mv-icon" onClick={onClose} aria-label={t('mv.close')}>
            <Line d={CROSS} />
          </button>
        </div>
        {answer.error ? <ErrorState error={answer.error} onRetry={answer.reload} /> : null}
        {!answer.data && !answer.error ? <LoadingBlock rows={6} columns={handles.length + 1} /> : null}
        {answer.data ? <CompareTable cards={answer.data.items} wanted={format} actions={actions} /> : null}
      </div>
    </Modal>
  );
}

function CompareTable({ cards, wanted, actions }: { cards: CompareCard[]; wanted: string | null; actions: CreatorActions }) {
  const { t, locale } = useSession();
  const formatLabel = useFormatLabel();
  const [format, setFormat] = useState(() => compareFormat(cards, wanted) ?? TILE_FORMATS[0]);
  const prices = cards.map((card) => comparePrice(card, format));
  const where = useWhere();
  const loc = locale as NetLocale;
  const text: Record<CompareKey, (value: number, card: CompareCard) => string> = {
    price: (v) => formatPaisa(v, { locale }),
    followers: (v) => shortCount(v, locale),
    views: (v) => shortCount(v, locale),
    cpm: (v) => formatPaisa(v, { locale, showDecimals: false }),
    delivered: (_v, card) => inDigits(card.delivered_band ?? '', locale),
    onTime: (v) => percent(v, loc),
    rating: (_v, card) => ratingText(card.rating_avg ?? '', locale),
    engagement: (v) => percent(v, loc),
  };
  const cell = (row: CompareRow, i: number) => {
    const value = row.values[i];
    const card = cards[i];
    if (row.key === 'price') {
      const price = prices[i];
      if (price?.kind === 'RATE') {
        const { basis, paisa } = price.price;
        return (
          <>
            {paisa === null ? t('mv.p.commission') : formatPaisa(paisa, { locale })}
            <span className="mv-soft">{t(basis === 'VIEWS' ? 'mv.p.per1000' : basis === 'CLICKS' ? 'mv.p.perClick' : 'mv.p.perDelivery')}</span>
          </>
        );
      }
      if (value == null) return <span className="mv-soft">{t('mv.notOffered')}</span>;
    }
    if (value == null || !card) return t('mv.x.unknown');
    return <span className={row.best[i] ? 'mv-best' : undefined}>{text[row.key](value, card)}</span>;
  };
  return (
    <>
      <label className="mv-sort mv-compare__format">
        {t('mv.x.make')}
        <select value={format} onChange={(event) => setFormat(event.target.value)} data-testid="compare-format">
          {compareFormats(cards, wanted).map((code) => (
            <option key={code} value={code}>
              {formatLabel(code)}
            </option>
          ))}
        </select>
      </label>
      {prices.every((price) => price.kind === 'NONE') ? (
        <p className="mv-note" role="status" data-testid="compare-nobody">
          {t('mv.x.nobodyMakes', { format: formatLabel(format) })}
        </p>
      ) : null}
      <div className="mv-scroll" tabIndex={0} role="region" aria-label={t('mv.x.compareTitle')}>
        <table className="mv-compare">
          <thead>
            <tr>
              <th scope="col">{formatLabel(format)}</th>
              {cards.map((card) => (
                <th key={card.handle} scope="col">
                  <Face name={card.display_name} url={card.avatar_urls[0] ?? null} niche={card.niches[0]} size={52} />
                  <b>{card.display_name}</b>
                  <span>{where(fromExplore(card))}</span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {compareRows(cards, format).map((row) => (
              <tr key={row.key} data-row={row.key}>
                <th scope="row">{t(`mv.x.row.${row.key}` as StringKey)}</th>
                {cards.map((card, i) => (
                  <td key={card.handle}>{cell(row, i)}</td>
                ))}
              </tr>
            ))}
            <tr>
              <td />
              {cards.map((card, i) => {
                const price = prices[i];
                return (
                  <td key={card.handle}>
                    <InviteButton subject={{ creator: fromExplore(card) }} actions={actions} />
                    {price && price.kind !== 'NONE' ? (
                      <Link className="mv-more" href={creatorHref(card.handle, price.packageId ?? undefined)}>
                        {t('mv.x.seePackage')}
                      </Link>
                    ) : null}
                  </td>
                );
              })}
            </tr>
          </tbody>
        </table>
      </div>
      <p className="mv-soft">
        {t('mv.x.green')} {t('mv.x.inviteIs')}
      </p>
    </>
  );
}
