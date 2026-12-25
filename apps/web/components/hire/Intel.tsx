'use client';

import { useState } from 'react';

import { RatingBadge } from '@/components/market/TrustViews';
import { useDiscoveryEvents } from '@/components/market/useDiscoveryEvents';
import { Card, Chip, EmptyState, ErrorState, Row } from '@/components/ui';
import { api } from '@/lib/api';
import { count } from '@/lib/channel';
import {
  budgetAdviceBody,
  budgetPaisa,
  exposurePercent,
  INVITE_TOP,
  memberKey,
  NOT_ENOUGH_DATA,
  percentOf,
  predictionBar,
  teamTotals,
  type BidAdvice,
  type BudgetAdvice,
  type CpmBand,
  type InviteResult,
  type PredictionView,
  type RecommendedCreator,
  type Span,
  type TeamView,
  type ValueView,
} from '@/lib/hire-intel';
import { CREATOR_EVENTS, type Served } from '@/lib/hire-signals';
import type { StringKey } from '@/lib/i18n';
import { withLoader } from '@/lib/logo-loader';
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
      {t('hire.i.dataPoints', { n: cpm.data_points })}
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
      ) : a.status === NOT_ENOUGH_DATA ? (
        <p>{t('hire.i.notEnoughData')}</p>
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

function SpanRow({ label, span }: { label: StringKey; span: Span | null }) {
  const { t, locale } = useSession();
  return (
    <Row
      label={t(label)}
      value={
        span
          ? t('hire.i.span', {
              low: count(span.p10, locale),
              high: count(span.p90, locale),
              mid: count(span.median, locale),
            })
          : t('hire.i.notEnoughData')
      }
    />
  );
}

/** H5.2: the seller's budget advisor on the wizard's budget step. */
export function BudgetAdviceCard({
  state,
  onAdvice,
}: {
  state: { budget: string; format: string; platforms: string[]; category: string };
  onAdvice?: (advice: BudgetAdvice) => void;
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
      const got = await api.post<BudgetAdvice>('/hire/campaigns/advice', body);
      setAdvice(got);
      onAdvice?.(got);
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
      {advice?.status === NOT_ENOUGH_DATA ? <p>{t('hire.i.notEnoughData')}</p> : null}
      {advice?.status === 'NO_VIEWS' ? <p className="muted">{t('hire.i.noViews')}</p> : null}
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
          <SpanRow label="hire.i.budgetClicks" span={advice.clicks} />
          <SpanRow label="hire.i.budgetOrders" span={advice.orders} />
          <SpanRow label="hire.i.budgetDelivered" span={advice.delivered_orders} />
          {advice.basis ? <p className="muted">{t(`hire.i.basis.${advice.basis}` as StringKey)}</p> : null}
          {advice.cpm ? <CpmLine cpm={advice.cpm} /> : null}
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

function Invited({ result }: { result: InviteResult }) {
  const { t } = useSession();
  return (
    <p className="muted">
      {t('hire.w.invited', { n: result.sent.length })}
      {result.skipped.length
        ? ` · ${t('hire.w.skipped', { list: result.skipped.map((s) => `@${s.handle}`).join(', ') })}`
        : ''}
    </p>
  );
}

/** H5.3: the suggested team (§4.5). The seller edits it; nothing is hired from here. */
export function TeamSuggestion({ campaignId, canInvite }: { campaignId: string; canInvite: boolean }) {
  const { t, locale } = useSession();
  const [budget, setBudget] = useState('');
  const [team, setTeam] = useState<TeamView | null>(null);
  const [dropped, setDropped] = useState<string[]>([]);
  const [invited, setInvited] = useState<InviteResult | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const typed = budgetPaisa(budget);

  async function ask() {
    setBusy(true);
    setError(null);
    try {
      const query = typed === null ? undefined : { budget: typed };
      setTeam(await withLoader(api.get<TeamView>(`/hire/campaigns/${campaignId}/team-suggestion`, query)));
      setDropped([]);
      setInvited(null);
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  async function inviteTeam() {
    if (!team) return;
    const kept = team.members.filter((m) => !dropped.includes(memberKey(m)) && m.handle);
    setBusy(true);
    setError(null);
    try {
      // The invite route takes 20 handles at a time.
      const all: InviteResult = { sent: [], skipped: [] };
      for (let i = 0; i < kept.length; i += 20) {
        const answer = await api.post<InviteResult>(`/hire/campaigns/${campaignId}/invites`, {
          handles: kept.slice(i, i + 20).map((m) => m.handle),
        });
        all.sent.push(...answer.sent);
        all.skipped.push(...answer.skipped);
      }
      setInvited(all);
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  const totals = team ? teamTotals(team, dropped) : null;
  const swarm = team?.source === 'CREATORS';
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
            <label key={memberKey(m)} className="choice">
              <input
                type="checkbox"
                checked={!dropped.includes(memberKey(m))}
                onChange={() =>
                  setDropped((d) => {
                    const key = memberKey(m);
                    return d.includes(key) ? d.filter((x) => x !== key) : [...d, key];
                  })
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
          <p className="muted">{t(swarm ? 'hire.i.teamSwarm' : 'hire.i.teamEdit')}</p>
          {swarm && canInvite ? (
            <button
              type="button"
              className="btn btn--primary"
              disabled={busy || totals.count === 0 || invited !== null}
              onClick={() => void inviteTeam()}
            >
              {t('hire.i.teamInvite')}
            </button>
          ) : null}
          {invited ? <Invited result={invited} /> : null}
        </>
      ) : null}
    </Card>
  );
}

/** H5.4: who suits this brief (§4.4), to invite one by one or the best ten. */
export function RecommendedCreators({ campaignId }: { campaignId: string }) {
  const { t, locale } = useSession();
  const found = useApi<Served & { items: RecommendedCreator[]; can_invite: boolean }>(
    `/hire/campaigns/${campaignId}/recommended-creators`,
  );
  const events = useDiscoveryEvents(CREATOR_EVENTS);
  const [result, setResult] = useState<InviteResult | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function send(path: string, body: unknown) {
    setBusy(true);
    setError(null);
    try {
      setResult(await api.post<InviteResult>(`/hire/campaigns/${campaignId}/${path}`, body));
      found.reload();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  const people = found.data?.items ?? [];
  const open = found.data?.can_invite ?? false;
  const free = people.filter((p) => !p.invite_capped).length;
  return (
    <Card title={t('hire.i.rec')} hint={t('hire.i.recHint')}>
      {found.error ? <ErrorState error={found.error} onRetry={found.reload} /> : null}
      {error ? <ErrorState error={error} /> : null}
      {result ? <Invited result={result} /> : null}
      {found.data && people.length === 0 ? <EmptyState title={t('hire.i.recNone')} /> : null}
      {open && free > 1 ? (
        <button
          type="button"
          className="btn btn--primary"
          disabled={busy}
          onClick={() => void send('invite-top', { count: INVITE_TOP })}
        >
          {t('hire.i.recInviteTop', { n: Math.min(INVITE_TOP, free) })}
        </button>
      ) : null}
      {people.map((p, index) => (
        <div
          key={p.handle}
          className="stack"
          ref={events.watch(p.handle, {
            surface: 'brief_creators', request_id: found.data?.request_id ?? '', position: index + 1,
          })}
        >
          <Row
            label={`${p.display_name} · @${p.handle}`}
            value={
              p.price_paisa !== null && p.price_source
                ? t(`hire.i.price.${p.price_source}` as StringKey, { price: money(p.price_paisa, locale) })
                : ''
            }
          />
          {p.prediction ? <PredictionLine prediction={p.prediction} /> : null}
          <span className="toolbar">
            <RatingBadge rating_avg={p.rating_avg} reviews={p.reviews} />
            {p.why.map((w) => <Chip key={w} label={t(`hire.i.why.${w}` as StringKey)} />)}
            {open ? (
              <button
                type="button"
                className="btn"
                disabled={busy || p.invite_capped}
                onClick={() => void send('invites', { handles: [p.handle] })}
              >
                {t(p.invite_capped ? 'hire.i.recCapped' : 'hire.i.recInvite')}
              </button>
            ) : null}
          </span>
        </div>
      ))}
    </Card>
  );
}
