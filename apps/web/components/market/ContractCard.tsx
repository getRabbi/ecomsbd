'use client';

import { useState } from 'react';

import { DealReview } from '@/components/hire/Review';
import { DealShare } from '@/components/market/DealShare';
import { Card, Chip, ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import { platformName } from '@/lib/channel';
import { CHANNEL_PLATFORMS } from '@/lib/market';
import { noticeDay, offAir, rateLabel, type ContractView } from '@/lib/market-deals';
import { formatPaisa } from '@/lib/money';
import { useSession } from '@/lib/session';

const TONE = { ACTIVE: 'good', PAUSED: 'warn', ENDED: 'neutral' } as const;

/**
 * One contract, from either side (V5 §5.3.6 / §5.4.5): terms, clicks, the
 * code, pause / resume / end with a reason. The creator also accepts a pending
 * terms change, changes the code once, adds post links and opens the share sheet.
 */
export function ContractCard({
  contract,
  side,
  reviewsOpen = false,
  onChanged,
}: {
  contract: ContractView;
  side: 'SELLER' | 'CREATOR';
  /** Show the reviews at once: one is waiting to be written, or a notice led here. */
  reviewsOpen?: boolean;
  onChanged: () => void;
}) {
  const { t, locale } = useSession();
  const [reason, setReason] = useState('');
  const [promo, setPromo] = useState('');
  const [postUrl, setPostUrl] = useState('');
  const [platform, setPlatform] = useState<string>(CHANNEL_PLATFORMS[0]);
  const [sharing, setSharing] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [hint, setHint] = useState<string | null>(null);
  const [asked, setAsked] = useState(false);
  const path = `/market/contracts/${contract.id}`;
  const title = (locale === 'bn' ? contract.listing.title_bn : null) ?? contract.listing.title_en ?? '';
  const who = contract.counterpart.handle
    ? `${contract.counterpart.name ?? ''} (@${contract.counterpart.handle})`
    : contract.counterpart.name ?? '';

  async function run(action: () => Promise<unknown>) {
    setError(null);
    setHint(null);
    try {
      await action();
      onChanged();
    } catch (caught) {
      setError(caught);
    }
  }

  function withReason(action: 'pause' | 'end') {
    if (!reason.trim()) {
      setHint(t('deal.reasonNeeded'));
      return;
    }
    void run(() => api.post(`${path}/${action}`, { reason: reason.trim() }));
  }

  // The contract runs, but the shop paused the deal itself: say so, and hide "Share and earn".
  const stopped = offAir(contract);
  const shown = stopped ? 'PAUSED' : contract.status;
  const canResume = contract.status === 'PAUSED' && (!contract.paused_by || contract.paused_by === side);
  return (
    <Card
      title={title}
      hint={`${who} · ${rateLabel(contract.terms, locale)} · ${t('deal.perDelivered', {
        amount: formatPaisa(contract.per_delivered_paisa, { locale }),
      })}`}
      actions={<Chip label={t(`deal.status.${shown}`)} tone={TONE[shown]} />}
    >
      {error ? <ErrorState error={error} /> : null}
      {hint ? <p className="card__hint">{hint}</p> : null}
      {reviewsOpen || asked ? (
        <DealReview contractId={contract.id} side={side} />
      ) : (
        <button type="button" className="btn btn--ghost btn--sm" onClick={() => setAsked(true)}>
          {t('trust.deal.show')}
        </button>
      )}
      {stopped ? <p className="notice" data-testid="deal-off-air">{t(`deal.offAir.${side}`)}</p> : null}
      <p className="card__hint">
        {t('deal.clicks', { human: contract.clicks.human })}
        {contract.promo_code ? ` · ${t(side === 'SELLER' ? 'deal.sellerCode' : 'deal.share.code')}: ${contract.promo_code.code}` : ''}
        {contract.links[0] ? ` · /go/${contract.links[0].code}` : ''}
        {contract.pause_reason && contract.status === 'PAUSED' ? ` · ${contract.pause_reason}` : ''}
        {contract.end_reason && contract.status === 'ENDED' ? ` · ${contract.end_reason}` : ''}
      </p>
      {side === 'CREATOR' && contract.pending_terms && contract.pending_effective_at ? (
        <p className="card__hint">
          {t('deal.pendingTerms', {
            // The rate can stay the same while the amount falls (a new buyer discount), so say both (QA-04).
            rate:
              contract.pending_per_delivered_paisa == null
                ? rateLabel(contract.pending_terms, locale)
                : `${rateLabel(contract.pending_terms, locale)} · ${t('deal.perDelivered', { amount: formatPaisa(contract.pending_per_delivered_paisa, { locale }) })}`,
            date: noticeDay(contract.pending_effective_at, locale),
          })}{' '}
          <button type="button" className="btn btn--sm" onClick={() => void run(() => api.post(`${path}/accept-terms`))}>
            {t('deal.acceptTerms')}
          </button>
        </p>
      ) : null}
      {contract.status !== 'ENDED' ? (
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          <input
            className="input"
            placeholder={t('deal.reason')}
            aria-label={t('deal.reason')}
            value={reason}
            maxLength={200}
            onChange={(event) => setReason(event.target.value)}
            style={{ maxWidth: 240 }}
          />
          {contract.status === 'ACTIVE' ? (
            <button type="button" className="btn btn--sm" onClick={() => withReason('pause')}>
              {t('deal.pause')}
            </button>
          ) : null}
          {canResume ? (
            <button type="button" className="btn btn--sm" onClick={() => void run(() => api.post(`${path}/resume`))}>
              {t('deal.resume')}
            </button>
          ) : null}
          <button type="button" className="btn btn--ghost btn--sm" onClick={() => withReason('end')}>
            {t('deal.end')}
          </button>
          {side === 'CREATOR' && shown === 'ACTIVE' ? (
            <button type="button" className="btn btn--primary btn--sm" onClick={() => setSharing((open) => !open)}>
              {t('deal.share.title')}
            </button>
          ) : null}
        </div>
      ) : null}
      {sharing && !stopped ? <DealShare contract={contract} /> : null}
      {side === 'CREATOR' && contract.promo_code?.editable ? (
        <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
          <input
            className="input"
            placeholder={t('deal.promoEdit')}
            aria-label={t('deal.promoEdit')}
            value={promo}
            maxLength={12}
            onChange={(event) => setPromo(event.target.value.toUpperCase())}
            style={{ maxWidth: 200 }}
          />
          <button
            type="button"
            className="btn btn--sm"
            disabled={promo.length < 4}
            onClick={() => void run(() => api.patch(`${path}/promo-code`, { code: promo }))}
          >
            {t('deal.promoSave')}
          </button>
        </div>
      ) : null}
      {side === 'CREATOR' && contract.status !== 'ENDED' ? (
        <div style={{ display: 'flex', gap: 8, marginTop: 8, flexWrap: 'wrap' }}>
          <select className="select" value={platform} aria-label={t('deal.postPlatform')} onChange={(event) => setPlatform(event.target.value)}>
            {CHANNEL_PLATFORMS.map((item) => (
              <option key={item} value={item}>
                {platformName(item.toLowerCase())}
              </option>
            ))}
          </select>
          <input
            className="input"
            placeholder={t('deal.postAdd')}
            aria-label={t('deal.postAdd')}
            value={postUrl}
            maxLength={300}
            onChange={(event) => setPostUrl(event.target.value)}
            style={{ flex: 1, minWidth: 200 }}
          />
          <button
            type="button"
            className="btn btn--sm"
            disabled={!postUrl.trim()}
            onClick={() =>
              void run(async () => {
                await api.post(`${path}/posts`, { platform, url: postUrl.trim() });
                setPostUrl('');
              })
            }
          >
            {t('deal.postAdd')}
          </button>
        </div>
      ) : null}
      {contract.posts?.length ? (
        <ul className="card__hint">
          {contract.posts.map((post) => (
            <li key={post.id}>
              <a href={post.url} target="_blank" rel="noopener noreferrer nofollow">
                {post.url}
              </a>
            </li>
          ))}
        </ul>
      ) : null}
    </Card>
  );
}
