'use client';

import { useState, type ReactNode } from 'react';

import { toast } from '@/components/glass/toast';
import { ErrorState } from '@/components/ui';
import type { StringKey } from '@/lib/i18n';
import { agoText, cardWords, packagePrice, type TodayCard } from '@/lib/market-v2';
import { formatPaisa } from '@/lib/money';
import { useSession } from '@/lib/session';

import { useFormatLabel } from './CreatorCardV2';
import { Face, Photo } from './Face';
import { CROSS, LEFT, Line, RIGHT } from './icons';
import { Modal } from './Modal';

export const REASONS = ['ABUSE', 'PRIVATE_INFO', 'FAKE'] as const;
export type ReportReason = (typeof REASONS)[number];

/**
 * One card at a time, moved by the reader only: arrows, taps on the sides or the buttons
 * (nothing plays by itself). Past the last one it closes.
 */
export function TodayViewer({
  cards,
  at,
  onGo,
  onClose,
  renderAction,
  onReport,
  onEnd,
}: {
  cards: TodayCard[];
  at: number;
  onGo: (index: number) => void;
  onClose: () => void;
  renderAction: (card: TodayCard, close: () => void) => ReactNode;
  onReport: (card: TodayCard, reason: ReportReason) => Promise<void>;
  onEnd: (card: TodayCard) => Promise<void>;
}) {
  const { t, locale } = useSession();
  const [reporting, setReporting] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const card = cards[at];
  if (!card) return null;
  const { line, text } = cardWords(card, t as never, locale);
  const asking = reporting === card.id;

  function go(index: number) {
    setReporting(null);
    setError(null);
    if (index >= cards.length) onClose();
    else if (index >= 0) onGo(index);
  }

  async function send(work: () => Promise<void>, said: StringKey) {
    setBusy(true);
    setError(null);
    try {
      await work();
      toast(t(said));
    } catch (caught) {
      setError(caught);
      setBusy(false);
    }
  }

  const step = (index: number, label: 'mv.prev' | 'mv.next', d: string) => (
    <button type="button" className="mv-viewer__step" onClick={() => go(index)} aria-label={t(label)} disabled={index < 0}>
      <Line d={d} size={24} width={2.6} />
    </button>
  );

  return (
    <Modal
      label={t('mv.today.at', { n: at + 1, total: cards.length })}
      className="mv-viewer"
      onClose={onClose}
      onKeyDown={(event) => {
        if (event.key === 'ArrowRight') go(at + 1);
        if (event.key === 'ArrowLeft') go(at - 1);
      }}
    >
      {step(at - 1, 'mv.prev', LEFT)}
      <div className="mv-viewer__card" data-testid="today-viewer">
        <Photo name={card.by.name} url={card.image_url} niche={card.by.category} eager />
        <span className="mv-viewer__shade" />
        {/* Taps on the picture's sides; the buttons outside and the arrow keys do the same. */}
        <button type="button" className="mv-viewer__zone" onClick={() => go(at - 1)} tabIndex={-1} aria-hidden="true" />
        <button type="button" className="mv-viewer__zone mv-viewer__zone--next" onClick={() => go(at + 1)} tabIndex={-1} aria-hidden="true" />
        <div className="mv-viewer__top">
          <span className="mv-viewer__bars" aria-hidden="true">
            {cards.map((one, i) => (
              <span key={one.id} data-on={i <= at || undefined} />
            ))}
          </span>
          <span className="mv-viewer__by">
            <Face name={card.by.name} url={card.by.image_url} niche={card.by.category} size={42} />
            <span className="mv-grow">
              <b>{card.mine ? t('mv.today.yours') : card.by.name}</b>
              <span>{agoText(card.at, t as never)}</span>
            </span>
            <button type="button" className="mv-icon mv-icon--light" onClick={onClose} aria-label={t('mv.close')} data-focus="">
              <Line d={CROSS} size={22} width={2.6} />
            </button>
          </span>
        </div>
        <div className="mv-viewer__bottom" aria-live="polite">
          <b className="mv-viewer__line">{line}</b>
          {text ? <span>{text}</span> : null}
          {card.mine && card.state && card.state !== 'LIVE' ? (
            <span className="mv-viewer__state">{t(card.state === 'HELD' ? 'mv.today.held' : 'mv.today.removed')}</span>
          ) : null}
          <AttachmentBox card={card} />
          {error ? <ErrorState error={error} /> : null}
          {asking ? (
            <div className="mv-viewer__report" role="group" aria-label={t('mv.report.title')}>
              <b>{t('mv.report.title')}</b>
              {REASONS.map((reason) => (
                <button key={reason} type="button" className="mv-btn" disabled={busy} onClick={() => void send(() => onReport(card, reason), 'mv.report.done')}>
                  {t(`mv.report.${reason}`)}
                </button>
              ))}
              <button type="button" className="mv-link" onClick={() => setReporting(null)}>
                {t('mv.cancel')}
              </button>
            </div>
          ) : card.mine ? (
            <button type="button" className="mv-btn" disabled={busy} onClick={() => void send(() => onEnd(card), 'mv.today.ended')} data-testid="today-end">
              {t('mv.today.end')}
            </button>
          ) : (
            <>
              <div className="mv-viewer__actions">{renderAction(card, onClose)}</div>
              {card.source === 'POST' ? (
                <button type="button" className="mv-link" onClick={() => setReporting(card.id)} data-testid="today-report">
                  {t('mv.report')}
                </button>
              ) : null}
            </>
          )}
        </div>
      </div>
      {step(at + 1, 'mv.next', RIGHT)}
    </Modal>
  );
}

/** The package or listing the card is about, with its price as it is now. */
function AttachmentBox({ card }: { card: TodayCard }) {
  const { t, locale } = useSession();
  const formatLabel = useFormatLabel();
  const item = card.attachment;
  if (!item) return null;
  if (item.type === 'LISTING') {
    return (
      <div className="mv-viewer__offer">
        <span className="mv-grow">
          <b>{(locale === 'bn' && item.title_bn) || item.title_en}</b>
          {item.per_delivered_paisa ? <span>{t('mv.h.perDelivery')}</span> : null}
        </span>
        {item.per_delivered_paisa ? <b className="mv-viewer__price">{formatPaisa(item.per_delivered_paisa, { locale })}</b> : null}
      </div>
    );
  }
  const price = packagePrice(item.terms);
  return (
    <div className="mv-viewer__offer">
      <span className="mv-grow">
        <b>{item.title ?? formatLabel(item.format)}</b>
        <span>
          {t('mv.readyIn', { n: item.delivery_days })}, {item.revisions ? t('mv.changes', { n: item.revisions }) : t('mv.noChanges')}
        </span>
      </span>
      {price.basis === 'TOTAL' && price.paisa ? <b className="mv-viewer__price">{formatPaisa(price.paisa, { locale })}</b> : null}
    </div>
  );
}
