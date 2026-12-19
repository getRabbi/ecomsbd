'use client';

import { useState, type FormEvent } from 'react';

import { DealFee, MadeDealFee } from '@/components/fees/FeeBreakdown';
import { AdPlacement, PositionField } from '@/components/hire/AdPlacement';
import { api } from '@/lib/api';
import { formatName } from '@/lib/channel';
import { formatTaka } from '@/lib/manual-payment';
import { CHANNEL_PLATFORMS } from '@/lib/market';
import {
  postHref,
  sponsorActions,
  sponsorPath,
  type SponsorAction,
  type SponsorshipView,
} from '@/lib/market-deals';
import { takaToPaisa } from '@/lib/market-money';
import { formatDate } from '@/lib/money';
import type { StringKey } from '@/lib/i18n';
import {
  placementCopy,
  PLACEMENT_FORMATS,
  placementLine,
  readPlacement,
  withPlacement,
  type PlacementPosition,
} from '@/lib/placements';
import { useSession } from '@/lib/session';

type Act = (action: () => Promise<unknown>) => Promise<void>;

/**
 * V5 WP-M6.4: the seller's sponsored-post offer (ESCROW only). The API reserves
 * the fee and the platform fee from the wallet when the offer is sent and
 * answers 409 MARKET_INSUFFICIENT_BALANCE when the wallet is short. The chosen
 * format and position go out as the brief's first line (fees P1).
 */
export function SponsoredOfferForm({ threadId, busy, onAct }: { threadId: string; busy: boolean; onAct: Act }) {
  const { t, locale } = useSession();
  const c = placementCopy[locale];
  const [open, setOpen] = useState(false);
  const [fee, setFee] = useState('');
  const [days, setDays] = useState('7');
  const [brief, setBrief] = useState('');
  const [format, setFormat] = useState('');
  const [position, setPosition] = useState('');
  // The API takes 500 characters, the placement line included.
  const line = placementLine(format, position, locale);
  const room = 500 - (line ? line.length + 1 : 0);
  const feePaisa = takaToPaisa(fee);
  const dueDays = Number.parseInt(days, 10);
  const ready = feePaisa !== null && dueDays >= 1 && dueDays <= 30 && brief.trim().length > 0 && brief.trim().length <= room;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!ready) return;
    void onAct(async () => {
      await api.post(`/market/threads/${threadId}/sponsored-offers`, {
        fee_paisa: feePaisa,
        post_due_days: dueDays,
        brief: withPlacement(brief, format, position, locale),
      });
      setFee('');
      setBrief('');
      setFormat('');
      setPosition('');
      setOpen(false);
    });
  }

  if (!open) {
    return (
      <div style={{ marginTop: 8 }}>
        <button type="button" className="btn btn--sm" onClick={() => setOpen(true)}>
          {t('deal.sponsor.make')}
        </button>
      </div>
    );
  }
  return (
    <form onSubmit={submit} style={{ display: 'grid', gap: 6, marginTop: 8 }}>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        <input
          className="input"
          inputMode="decimal"
          value={fee}
          placeholder={t('deal.sponsor.fee')}
          aria-label={t('deal.sponsor.fee')}
          onChange={(event) => setFee(event.target.value)}
          style={{ maxWidth: 140 }}
        />
        <input
          className="input"
          inputMode="numeric"
          value={days}
          placeholder={t('deal.sponsor.days')}
          aria-label={t('deal.sponsor.days')}
          onChange={(event) => setDays(event.target.value)}
          style={{ maxWidth: 110 }}
        />
      </div>
      <label className="field">
        <span className="field__label">{c.sponsorFormat}</span>
        <select
          className="select"
          value={format}
          data-testid="sponsor-format"
          onChange={(event) => {
            setFormat(event.target.value);
            setPosition('');
          }}
        >
          <option value="">{c.noFormat}</option>
          {PLACEMENT_FORMATS.map((code) => (
            <option key={code} value={code}>
              {formatName(code, locale)}
            </option>
          ))}
        </select>
      </label>
      <PositionField format={format} value={position} onChange={setPosition} />
      <AdPlacement format={format} position={(position || null) as PlacementPosition | null} facts />
      <textarea
        className="input"
        value={brief}
        maxLength={room}
        rows={2}
        placeholder={t('deal.sponsor.brief')}
        aria-label={t('deal.sponsor.brief')}
        onChange={(event) => setBrief(event.target.value)}
      />
      <DealFee type="SPONSOR" amountPaisa={feePaisa} />
      <p className="card__hint">{t('deal.sponsor.hint')}</p>
      <div style={{ display: 'flex', gap: 8 }}>
        <button type="submit" className="btn btn--primary btn--sm" disabled={busy || !ready}>
          {t('deal.sponsor.send')}
        </button>
        <button type="button" className="btn btn--ghost btn--sm" onClick={() => setOpen(false)}>
          ✕
        </button>
      </div>
    </form>
  );
}

/** The offer in the chat, its state, the money each side sees and the next step. */
export function SponsoredCard({ view, busy, onAct }: { view: SponsorshipView; busy: boolean; onAct: Act }) {
  const { t, locale } = useSession();
  const [platform, setPlatform] = useState<string>(CHANNEL_PLATFORMS[0]);
  const [url, setUrl] = useState('');
  const [note, setNote] = useState('');
  const actions = sponsorActions(view);
  const placement = readPlacement([view.brief]);
  const date = (iso: string | null) => formatDate(iso, { locale });

  function act(action: SponsorAction) {
    const body = action === 'post' ? { platform, url: url.trim() } : action === 'changes' ? { note: note.trim() } : undefined;
    void onAct(async () => {
      await api.post(sponsorPath(view.id, action), body);
      setUrl('');
      setNote('');
    });
  }

  const disabled = (action: SponsorAction) =>
    busy || (action === 'post' && url.trim().length < 8) || (action === 'changes' && !note.trim());
  return (
    <div className="card" style={{ padding: 12, display: 'grid', gap: 6 }}>
      <strong>{t('deal.sponsor.label', { fee: formatTaka(view.fee_paisa) })}</strong>
      <span className="chip">{t(`deal.sponsor.state.${view.state}` as StringKey)}</span>
      <p style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{view.brief}</p>
      {placement ? <AdPlacement {...placement} /> : null}
      {view.side === 'SELLER' && view.seller_cost_paisa !== null ? (
        <MadeDealFee
          dealId={view.id}
          creatorPaisa={view.fee_paisa}
          feePaisa={view.platform_fee_paisa ?? 0}
          discountPaisa={view.fee_discount_paisa}
          promotionId={view.promotion_id}
        />
      ) : (
        <span className="card__hint">{t('deal.sponsor.creatorNet', { net: formatTaka(view.creator_net_paisa) })}</span>
      )}
      {view.state === 'OFFERED' ? <span className="card__hint">{t('deal.sponsor.expires', { date: date(view.offer_expires_at) })}</span> : null}
      {view.state === 'FUNDED' && view.post_due_at ? <span className="card__hint">{t('deal.sponsor.due', { date: date(view.post_due_at) })}</span> : null}
      {view.state === 'POST_SUBMITTED' && view.review_due_at ? (
        <span className="card__hint">{t('deal.sponsor.reviewDue', { date: date(view.review_due_at) })}</span>
      ) : null}
      {view.change_note && view.state === 'FUNDED' ? <span className="card__hint">{t('deal.sponsor.changeNote', { note: view.change_note })}</span> : null}
      {view.post ? (
        <a href={postHref(view.post.url)} target="_blank" rel="noopener noreferrer nofollow">
          {t('deal.sponsor.viewPost')}
        </a>
      ) : null}
      {actions.includes('post') ? (
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          <select className="input" value={platform} aria-label="platform" onChange={(event) => setPlatform(event.target.value)} style={{ maxWidth: 180 }}>
            {CHANNEL_PLATFORMS.map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
          <input
            className="input"
            value={url}
            maxLength={300}
            placeholder={t('deal.sponsor.postUrl')}
            aria-label={t('deal.sponsor.postUrl')}
            onChange={(event) => setUrl(event.target.value)}
            style={{ flex: 1, minWidth: 160 }}
          />
        </div>
      ) : null}
      {actions.includes('changes') ? (
        <input
          className="input"
          value={note}
          maxLength={300}
          placeholder={t('deal.sponsor.note')}
          aria-label={t('deal.sponsor.note')}
          onChange={(event) => setNote(event.target.value)}
        />
      ) : null}
      {actions.length ? (
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          {actions.map((action) => (
            <button
              key={action}
              type="button"
              className={`btn btn--sm${action === 'accept' || action === 'approve' || action === 'post' ? ' btn--primary' : ''}`}
              disabled={disabled(action)}
              onClick={() => act(action)}
            >
              {t(`deal.sponsor.action.${action}` as StringKey)}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
