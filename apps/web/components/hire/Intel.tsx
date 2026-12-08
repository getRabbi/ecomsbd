'use client';

import { useState } from 'react';

import { Card, Chip, ErrorState, Row } from '@/components/ui';
import { api } from '@/lib/api';
import { count } from '@/lib/channel';
import {
  budgetAdviceBody,
  budgetPaisa,
  exposurePercent,
  percentOf,
  predictionBar,
  teamTotals,
  type BidAdvice,
  type BudgetAdvice,
  type CpmBand,
  type PredictionView,
  type Span,
  type TeamView,
  type ValueView,
} from '@/lib/hire-intel';
import type { StringKey } from '@/lib/i18n';
import { money } from '@/lib/network';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

/** V6 Phase H5 on the web: predictions, advice, Value Score, team and recommendations. */

export function PredictionLine({ prediction }: { prediction: PredictionView }) {
  const { t, locale } = useSession();
  const bar = predictionBar(prediction);
  const share = exposurePercent(prediction);
  return (
    <div>
      <Row
        label={t('hire.i.views')}
        value={`${count(prediction.median, locale)} · ${t('hire.i.range', {
          low: count(prediction.p10, locale),
          high: count(prediction.p90, locale),
        })}`}
      />
      <div className="range" role="img" aria-label={t('hire.i.range', {
        low: count(prediction.p10, locale),
        high: count(prediction.p90, locale),
      })}>
        <span className="range__core" style={{ left: `${bar.p25}%`, width: `${Math.max(1, bar.median - bar.p25)}%` }} />
        <span className="range__mid" style={{ left: `calc(${bar.median}% - 1px)` }} />
      </div>
      <p className="muted">
        {t('hire.i.basis', { n: prediction.videos })}
        {share !== null ? ` · ${t('hire.i.exposure', { pct: share })}` : ''}
        {prediction.learned ? ` · ${t('hire.i.learned')}` : ''}
      </p>
    </div>
  );
}

function CpmLine({ cpm }: { cpm: CpmBand }) {
  const { t, locale } = useSession();
  return (
    <p className="muted">
      {t('hire.i.cpm', {
        mid: money(cpm.median_paisa, locale),
        low: money(cpm.p25_paisa, locale),
        high: money(cpm.p75_paisa, locale),
      })}
      {' · '}
      {t(`hire.i.source.${cpm.source}` as StringKey, { n: cpm.settled_hires })}
    </p>
  );
}

/** H5.2: "Fair range for you" on the creator's bid sheet (advice only). */
export function FairRange({ campaignId, itemId, platform }: { campaignId: string; itemId?: string; platform: string }) {
  const { t, locale } = useSession();
  const advice = useApi<BidAdvice>(platform ? `/opportunities/${campaignId}/advice` : null, {
    platform,
    item_id: itemId,
  });
  const a = advice.data;
  if (!a) return null;
  return (
    <div className="notice">
      {a.fair ? (
        <strong>
          {t('hire.i.fair', { low: money(a.fair.low_paisa, locale), high: money(a.fair.high_paisa, locale) })}
        </strong>
      ) : (
        <p>{t('hire.i.fairNone')}</p>
      )}
      {a.prediction ? <PredictionLine prediction={a.prediction} /> : null}
      {a.cpm ? <CpmLine cpm={a.cpm} /> : null}
      {a.acceptance?.inside ? (
        <p className="muted">
          {t('hire.i.acceptInside', { pct: percentOf(a.acceptance.inside.rate_bps), n: a.acceptance.inside.decided })}
          {a.acceptance.above
            ? ` ${t('hire.i.acceptAbove', { pct: percentOf(a.acceptance.above.rate_bps), n: a.acceptance.above.decided })}`
            : ''}
        </p>
      ) : null}
      <p className="muted">{t('hire.i.adviceOnly')}</p>
    </div>
  );
}

function SpanRow({ label, span }: { label: StringKey; span: Span }) {
  const { t, locale } = useSession();
  return (
    <Row
      label={t(label)}
      value={t('hire.i.span', {
        low: count(span.p10, locale),
        high: count(span.p90, locale),
        mid: count(span.median, locale),
      })}
    />
  );
}

/** H5.2: the seller's budget advisor on the wizard's budget step. */
export function BudgetAdviceCard({
  state,
}: {
  state: { budget: string; format: string; platforms: string[]; category: string };
}) {
  const { t, locale } = useSession();
  const [advice, setAdvice] = useState<BudgetAdvice | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const body = budgetAdviceBody(state);

  async function ask() {
    if (!body) return;
    setBusy(true);
    setError(null);
    try {
      setAdvice(await api.post<BudgetAdvice>('/hire/campaigns/advice', body));
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title={t('hire.i.budgetTitle')}>
      <button type="button" className="btn" disabled={!body || busy} onClick={() => void ask()}>
        {t('hire.i.advise')}
      </button>
      {error ? <ErrorState error={error} /> : null}
      {advice && !advice.views ? <p className="muted">{t('hire.i.noViews')}</p> : null}
      {advice?.views ? (
        <>
          {advice.creators !== null && advice.typical_price_paisa !== null ? (
            <p>
              <strong>
                {advice.creators > 0
                  ? t('hire.i.creators', { n: advice.creators, price: money(advice.typical_price_paisa, locale) })
                  : t('hire.i.noCreator', { price: money(advice.typical_price_paisa, locale) })}
              </strong>
            </p>
          ) : null}
          <SpanRow label="hire.i.budgetViews" span={advice.views} />
          {advice.clicks ? <SpanRow label="hire.i.budgetClicks" span={advice.clicks} /> : null}
          {advice.orders ? <SpanRow label="hire.i.budgetOrders" span={advice.orders} /> : null}
          {advice.delivered_orders ? <SpanRow label="hire.i.budgetDelivered" span={advice.delivered_orders} /> : null}
          {advice.basis ? <p className="muted">{t(`hire.i.basis.${advice.basis}` as StringKey)}</p> : null}
          {advice.cpm?.source === 'SEED' ? <p className="muted">{t('hire.i.source.SEED')}</p> : null}
          <p className="muted">{t('hire.i.adviceOnly')}</p>
        </>
      ) : null}
    </Card>
  );
}

/** H5.3: a bid's Value Score, its badges and the creator's record. */
export function ValueLine({ value }: { value: ValueView | null | undefined }) {
  const { t, locale } = useSession();
  if (!value) return <Row label={t('hire.i.value')} value={t('hire.i.noScore')} />;
  return (
    <>
      <Row
        label={t('hire.i.value')}
        value={t('hire.i.valueLine', { rank: value.rank, views: count(value.views_per_taka, locale) })}
      />
      <p className="muted">
        {value.new ? t('hire.i.newCreator') : t('hire.i.onTime', { done: value.on_time.done, of: value.on_time.of })}
      </p>
      {value.badges.length ? (
        <span className="toolbar">
          {value.badges.map((b) => <Chip key={b} label={t(`hire.i.badge.${b}` as StringKey)} tone="good" />)}
        </span>
      ) : null}
    </>
  );
}

/** H5.3: the suggested team (§4.5). The seller edits it; nothing is hired from here. */
export function TeamSuggestion({ campaignId }: { campaignId: string }) {
  const { t, locale } = useSession();
  const [budget, setBudget] = useState('');
  const [team, setTeam] = useState<TeamView | null>(null);
  const [dropped, setDropped] = useState<string[]>([]);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const typed = budgetPaisa(budget);

  async function ask() {
    setBusy(true);
    setError(null);
    try {
      const query = typed === null ? undefined : { budget: typed };
      setTeam(await api.get<TeamView>(`/hire/campaigns/${campaignId}/team-suggestion`, query));
      setDropped([]);
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  const totals = team ? teamTotals(team, dropped) : null;
  return (
    <Card title={t('hire.i.team')} hint={t('hire.i.teamHint')}>
      <label className="field">
        <span className="field__label">{t('hire.i.teamBudget')}</span>
        <input inputMode="numeric" value={budget} onChange={(e) => setBudget(e.target.value)} />
      </label>
      <button
        type="button"
        className="btn"
        disabled={busy || (budget.trim() !== '' && typed === null)}
        onClick={() => void ask()}
      >
        {t('hire.i.teamAsk')}
      </button>
      {error ? <ErrorState error={error} /> : null}
      {team && team.members.length === 0 ? <p className="muted">{t('hire.i.teamNone')}</p> : null}
      {team && totals && team.members.length > 0 ? (
        <>
          {team.members.map((m) => (
            <label key={m.bid_id} className="choice">
              <input
                type="checkbox"
                checked={!dropped.includes(m.bid_id)}
                onChange={() =>
                  setDropped((d) => (d.includes(m.bid_id) ? d.filter((x) => x !== m.bid_id) : [...d, m.bid_id]))
                }
              />{' '}
              {m.display_name ?? `@${m.handle ?? ''}`} · {money(m.funding_paisa, locale)} ·{' '}
              {t('hire.i.range', { low: count(m.views.p10, locale), high: count(m.views.p90, locale) })}
            </label>
          ))}
          <p>
            <strong>
              {t(totals.left_paisa < 0 ? 'hire.i.teamOver' : 'hire.i.teamTotal', {
                n: totals.count,
                total: money(totals.total_paisa, locale),
                left: money(Math.max(0, totals.left_paisa), locale),
              })}
            </strong>
          </p>
          {dropped.length === 0 && team.overlap_bps >= 100 ? (
            <p className="muted">{t('hire.i.teamOverlap', { pct: percentOf(team.overlap_bps) })}</p>
          ) : null}
          <p className="muted">{t('hire.i.teamEdit')}</p>
        </>
      ) : null}
    </Card>
  );
}
