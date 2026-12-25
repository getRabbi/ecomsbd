'use client';

import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';

import { Card, Chip, ErrorState, LoadingBlock, Row } from '@/components/ui';
import { api, ApiError } from '@/lib/api';
import { count, formatName, platformName } from '@/lib/channel';
import {
  BOARD_ALL,
  BOARD_METRICS,
  canJoin,
  CARD_SIZE,
  cardActions,
  cardHeadline,
  drawResultCard,
  type BoardView,
  type ResultCardView,
  type SlotView,
  type SwarmMoney,
  type SwarmView,
} from '@/lib/hire-growth';
import type { StringKey } from '@/lib/i18n';
import { money } from '@/lib/network';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';
import { categoryText } from '@/lib/words';

/** V6 WP-H4: swarm slots, badges, leaderboards and result cards on the web. */

export function Badges({ codes }: { codes?: readonly string[] | null }) {
  const { t } = useSession();
  if (!codes?.length) return null;
  return (
    <span className="toolbar">
      {codes.map((code) => (
        <Chip key={code} label={t(`hire.g.badge.${code}` as StringKey)} tone="good" />
      ))}
    </span>
  );
}

/** The creator's side of a swarm brief: slots left and Join (hired and paid at once). */
export function SwarmJoin({
  campaignId,
  swarm,
  accepting,
  reasons,
  platforms,
  mySlot,
  onJoined,
}: {
  campaignId: string;
  swarm: SwarmView;
  accepting: boolean;
  reasons: string[];
  platforms: string[];
  mySlot: SlotView | null | undefined;
  onJoined: () => void;
}) {
  const { t, locale } = useSession();
  const [platform, setPlatform] = useState(platforms[0] ?? '');
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const open = canJoin({ swarm, accepting, reasons }, Boolean(mySlot));

  async function join() {
    setBusy(true);
    setError(null);
    try {
      await api.post(`/opportunities/${campaignId}/join`, { platform: platform || null });
      onJoined();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title={t('hire.w.mode.SWARM')} hint={t('hire.g.joinHint')}>
      {error ? <ErrorState error={error} /> : null}
      <Row
        label={swarm.slots_left ? t('hire.g.slotsLeft', { left: swarm.slots_left, slots: swarm.slots }) : t('hire.g.full')}
        value={money(swarm.slot_price_paisa, locale)}
      />
      {mySlot ? (
        <Link className="btn" href={`/studio/hires/${mySlot.hire_id}`}>{t('hire.g.joined')}</Link>
      ) : open ? (
        <div className="toolbar">
          {platforms.length ? (
            <select aria-label={t('hire.rc.platform')} value={platform} onChange={(e) => setPlatform(e.target.value)}>
              {platforms.map((p) => <option key={p} value={p}>{platformName(p)}</option>)}
            </select>
          ) : null}
          <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void join()}>
            {t('hire.g.join', { price: money(swarm.slot_price_paisa, locale) })}
          </button>
        </div>
      ) : null}
    </Card>
  );
}

/** The seller's side: where the money is and who joined. */
export function SwarmSlots({ campaignId, swarm }: { campaignId: string; swarm: SwarmMoney }) {
  const { t, locale } = useSession();
  const slots = useApi<{ items: SlotView[] }>(`/hire/campaigns/${campaignId}/slots`);
  return (
    <Card title={t('hire.g.slotsTitle')} hint={t('hire.g.swarmHint')}>
      <Row label={t('hire.g.slotsLeft', { left: swarm.slots_left, slots: swarm.slots })} value={money(swarm.slot_price_paisa, locale)} />
      <Row label={t('hire.g.money.funded')} value={money(swarm.funded_paisa, locale)} />
      <Row label={t('hire.g.money.unassigned')} value={money(swarm.unassigned_paisa, locale)} />
      {swarm.refunded_paisa ? <Row label={t('hire.g.money.refunded')} value={money(swarm.refunded_paisa, locale)} /> : null}
      {slots.error ? <ErrorState error={slots.error} onRetry={slots.reload} /> : null}
      {slots.data?.items.map((s) => (
        <Row
          key={s.id}
          label={
            <Link href={`/creators/hires/${s.hire_id}`}>
              #{s.position} @{s.handle ?? '—'} {s.platform ? `· ${platformName(s.platform)}` : ''}
            </Link>
          }
          value={<Chip label={t(`hire.g.slotState.${s.state}` as StringKey)} tone={s.state === 'FILLED' ? 'good' : 'neutral'} />}
        />
      ))}
    </Card>
  );
}

/** This month's niche board, for sellers (Explore) and creators (their standing). */
export function Leaderboard({ niches: offered }: { niches?: string[] }) {
  const { t, locale } = useSession();
  const [metric, setMetric] = useState<(typeof BOARD_METRICS)[number]>('VIEWS');
  const [niche, setNiche] = useState(BOARD_ALL);
  const board = useApi<BoardView>('/creators/leaderboards', { metric, niche });
  const niches = [BOARD_ALL, ...new Set([...(board.data?.niches ?? []), ...(offered ?? [])].filter((n) => n !== BOARD_ALL))];
  // S6: boards turned off (403 HIRE_DISABLED) hide the card instead of an error under a skeleton.
  if (board.error instanceof ApiError && board.error.code === 'HIRE_DISABLED') return null;
  return (
    <Card title={t('hire.g.boards')} hint={t('hire.g.boardsHint')}>
      <div className="toolbar">
        {BOARD_METRICS.map((m) => (
          <button key={m} type="button" className={m === metric ? 'btn btn--primary' : 'btn'} onClick={() => setMetric(m)}>
            {t(`hire.g.metric.${m}` as StringKey)}
          </button>
        ))}
        <select aria-label={t('hire.g.niche')} value={niche} onChange={(e) => setNiche(e.target.value)}>
          {niches.map((n) => <option key={n} value={n}>{n === BOARD_ALL ? t('hire.g.nicheAll') : categoryText(n, locale)}</option>)}
        </select>
      </div>
      {board.error ? <ErrorState error={board.error} onRetry={board.reload} /> : null}
      {!board.data && !board.error ? <LoadingBlock rows={3} columns={2} /> : null}
      {board.data && !board.data.entries.length ? <p className="muted">{t('hire.g.boardEmpty')}</p> : null}
      {board.data?.entries.map((e) => (
        <Row
          key={e.handle}
          label={`${e.rank}. ${e.display_name ?? e.handle} @${e.handle}`}
          value={metric === 'VIEWS' ? t('hire.g.views', { n: count(e.views ?? 0, locale) }) : e.orders_band ?? '—'}
        />
      ))}
    </Card>
  );
}

/** The result card on a hire: the creator asks, the seller agrees, the creator downloads. */
export function ResultCard({
  hire,
  onChanged,
}: {
  hire: { id: string; side: 'SELLER' | 'CREATOR'; state: string; result_card?: string | null; format: string };
  onChanged: () => void;
}) {
  const { t, locale } = useSession();
  const card = useApi<ResultCardView>(`/hires/${hire.id}/result-card`);
  const canvas = useRef<HTMLCanvasElement | null>(null);
  const [error, setError] = useState<unknown>(null);
  const actions = cardActions({ side: hire.side, state: hire.state, result_card: hire.result_card ?? null });
  const headline = card.data ? cardHeadline(card.data) : null;

  useEffect(() => {
    const ctx = canvas.current?.getContext('2d');
    if (!ctx || !card.data || !headline) return;
    drawResultCard(ctx, {
      brand: 'ecomsbd',
      headline: t(headline.key as StringKey, { n: count(headline.n, locale), format: formatName(hire.format, locale) }),
      sub: t('hire.g.cardSub', { shop: card.data.shop ?? '' }),
      who: card.data.creator ?? '',
    });
  }, [card.data, headline, hire.format, locale, t]);

  if (!actions.length && !hire.result_card) return null;

  async function act(action: 'ask' | 'allow' | 'refuse') {
    setError(null);
    try {
      await (action === 'ask'
        ? api.post(`/hires/${hire.id}/result-card`)
        : api.post(`/hires/${hire.id}/result-card/consent`, { allow: action === 'allow' }));
      card.reload();
      onChanged();
    } catch (caught) {
      setError(caught);
    }
  }

  function download() {
    const url = canvas.current?.toDataURL('image/png');
    if (!url) return;
    const link = document.createElement('a');
    link.href = url;
    link.download = `ecomsbd-result-${hire.id.slice(0, 8)}.png`;
    link.click();
  }

  return (
    <Card
      title={t('hire.g.card')}
      hint={t('hire.g.cardHint')}
      actions={hire.result_card ? <Chip label={t(`hire.g.cardState.${hire.result_card}` as StringKey)} /> : null}
    >
      {error ? <ErrorState error={error} /> : null}
      <div className="toolbar">
        {actions.map((a) => (
          <button key={a} type="button" className={a === 'refuse' ? 'btn' : 'btn btn--primary'} onClick={() => void act(a)}>
            {t(a === 'ask' ? 'hire.g.cardAsk' : a === 'allow' ? 'hire.g.cardAllow' : 'hire.g.cardRefuse')}
          </button>
        ))}
      </div>
      {card.data?.state === 'ALLOWED' && !headline ? <p className="muted">{t('hire.g.cardNothing')}</p> : null}
      {headline && hire.side === 'CREATOR' ? (
        <div className="stack">
          <canvas ref={canvas} width={CARD_SIZE.width} height={CARD_SIZE.height} style={{ width: 270, height: 338 }} />
          <button type="button" className="btn btn--primary" onClick={download}>{t('hire.g.cardDownload')}</button>
        </div>
      ) : null}
    </Card>
  );
}
