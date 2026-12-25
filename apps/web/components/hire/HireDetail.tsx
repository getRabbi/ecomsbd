'use client';

import Link from 'next/link';
import { useState } from 'react';

import { MadeDealFee } from '@/components/fees/FeeBreakdown';
import { AdPlacement } from '@/components/hire/AdPlacement';
import { BriefLines } from '@/components/hire/BriefLines';
import { DeliverableCard } from '@/components/hire/DeliverableCard';
import { ResultCard } from '@/components/hire/Growth';
import { HireExtras } from '@/components/hire/HireExtras';
import { HireReviewCard } from '@/components/hire/Review';
import { Card, Chip, ErrorState, LoadingBlock, Row } from '@/components/ui';
import { api } from '@/lib/api';
import { dateLine, formatName, platformName, termsLine } from '@/lib/channel';
import type { HireWithWork } from '@/lib/hire-deliver';
import {
  briefText, goLink, hireActions, hireGroup, milestoneActions, timeLeft, type HireAction, type MilestoneAction,
} from '@/lib/hire-work';
import type { StringKey } from '@/lib/i18n';
import { PAY_METHODS, paidLine, paidRef, payToLine, type PayMethod } from '@/lib/market-money';
import { money, SITE } from '@/lib/network';
import { hirePlacement } from '@/lib/placements';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

/**
 * V6 WP-H2.5: one hire for either side (spec §7 "Hire page"): what, for how
 * much and how it is paid, the next step with its countdown, the payments
 * between the two (DIRECT), the link and code, the timeline; the draft and publish
 * steps (WP-H3.1).
 */
export function HireDetail({ id }: { id: string }) {
  const { t, locale } = useSession();
  const hire = useApi<HireWithWork>(`/hires/${id}`);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [consent, setConsent] = useState(false);
  const [reason, setReason] = useState('');
  const [trx, setTrx] = useState('');
  const [method, setMethod] = useState<PayMethod | ''>('');

  if (hire.error) return <ErrorState error={hire.error} onRetry={hire.reload} />;
  if (!hire.data) return <LoadingBlock rows={4} columns={2} />;
  const h = hire.data;
  const seller = h.side === 'SELLER';
  const left = (iso: string) => {
    const { key, n } = timeLeft(iso);
    return t(key, { n });
  };

  /** Whether it was saved. */
  async function run(path: string, body: unknown = {}): Promise<boolean> {
    setBusy(true);
    setError(null);
    try {
      await api.post(path, body);
      hire.reload();
      return true;
    } catch (caught) {
      setError(caught);
      return false;
    } finally {
      setBusy(false);
    }
  }

  const doHire = (action: HireAction) => {
    const path = `/hires/${h.id}`;
    if (action === 'accept') return run(`${path}/accept`, { accept_unprotected: consent });
    if (action === 'decline') return run(`${path}/decline`, { reason: reason || null });
    if (action === 'fund') return run(`${path}/fund`);
    return run(`${path}/cancel`, { reason: reason || null });
  };
  const doMilestone = async (milestone: string, action: MilestoneAction) => {
    const path = `/hires/${h.id}/milestones/${milestone}`;
    if (action !== 'paid') return void (await run(`${path}/received`, { received: action === 'received' }));
    if (await run(`${path}/paid`, { trx_ref: paidRef(method, trx) })) {
      setTrx('');
      setMethod('');
    }
  };

  const actions = hireActions(h);
  const link = goLink(SITE, h.link_code);
  const placement = hirePlacement(h.format, h.brief);
  const brief = briefText(h.brief, placement !== null);
  const name = h.counterpart.display_name ?? h.counterpart.name ?? '';
  const canReview = Boolean(h.review?.enabled && h.review.can_write);
  return (
    <div className="content">
      {error ? <ErrorState error={error} /> : null}
      {canReview ? <HireReviewCard hire={h} onChanged={hire.reload} /> : null}
      <Card
        title={h.title}
        hint={t('hire.w.with', { name })}
        actions={<Chip label={t(`hire.w.hireState.${h.state}` as StringKey)} tone={actions.length ? 'warn' : 'neutral'} />}
      >
        <Row label={t('hire.rc.format')} value={`${formatName(h.format, locale)}${h.platform ? ` · ${platformName(h.platform)}` : ''}`} />
        <Row label={t('hire.rc.model')} value={termsLine(h.terms, locale)} />
        {seller ? (
          <MadeDealFee
            dealId={h.id}
            creatorPaisa={h.funding_paisa}
            feePaisa={h.seller_fee_paisa ?? 0}
            discountPaisa={h.fee_discount_paisa}
            promotionId={h.promotion_id}
          />
        ) : (
          <Row label={t('hire.w.youGet')} value={money(h.net_max_paisa ?? 0, locale)} />
        )}
        {h.respond_by ? (
          <Row label={t('hire.w.respondBy', { date: dateLine(h.respond_by, locale) })} value={left(h.respond_by)} />
        ) : null}
        {h.fund_by ? (
          <Row label={t('hire.w.fundBy', { date: dateLine(h.fund_by, locale) })} value={left(h.fund_by)} />
        ) : null}
        <Row label={t('hire.w.draftDueAt', { date: dateLine(h.draft_due_at, locale) })} value={['live', 'ended'].includes(hireGroup(h.state)) ? '' : left(h.draft_due_at)} />
        {h.publish_from && h.publish_by ? (
          <Row label={t('hire.w.publishWindow', { from: dateLine(h.publish_from, locale), to: dateLine(h.publish_by, locale) })} value="" />
        ) : null}
        <p className={h.unprotected ? 'notice notice--warn' : 'muted'}>{t(`hire.w.protection.${h.protection}` as StringKey)}</p>
        {h.end_reason ? <p className="muted">{h.end_reason}</p> : null}
        {placement ? <AdPlacement {...placement} /> : null}
      </Card>

      {brief ? (
        <Card title={t('hire.w.brief')}>
          <BriefLines brief={brief} />
        </Card>
      ) : null}

      {actions.length ? (
        <Card>
          {h.unprotected && actions.includes('accept') ? (
            <label className="choice">
              <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />{' '}
              {t('hire.w.unprotectedOk')}
            </label>
          ) : null}
          {actions.some((a) => a === 'decline' || a === 'cancel' || a === 'withdraw') ? (
            <label className="field">
              <span className="field__label">{t('hire.w.reason')}</span>
              <input value={reason} maxLength={300} onChange={(e) => setReason(e.target.value)} />
            </label>
          ) : null}
          <div className="toolbar">
            {actions.map((action) => (
              <button
                key={action}
                type="button"
                className={action === 'accept' || action === 'fund' ? 'btn btn--primary' : 'btn'}
                disabled={busy || (action === 'accept' && h.unprotected && !consent)}
                onClick={() => void doHire(action)}
              >
                {t(`hire.w.action.${action}` as StringKey)}
              </button>
            ))}
          </div>
        </Card>
      ) : null}

      <DeliverableCard hire={h} busy={busy} run={run} onError={setError} />
      <HireExtras hire={h} busy={busy} run={run} onError={setError} />
      <ResultCard hire={h} onChanged={hire.reload} />
      {canReview ? null : <HireReviewCard hire={h} onChanged={hire.reload} />}

      {h.milestones?.length ? (
        <Card title={t('hire.w.milestones')}>
          {h.milestones.map((m) => (
            <div key={m.id} className="stack">
              <Row
                label={`${t(`hire.w.milestone.${m.kind}` as StringKey)} · ${money(m.amount_paisa, locale)}`}
                value={t(`hire.w.mState.${m.state}` as StringKey)}
              />
              {m.trx_ref ? <p className="muted">{paidLine(m.trx_ref)}</p> : null}
              {milestoneActions(m).includes('paid') ? (
                <>
                  {m.refused_at ? <p className="notice notice--warn">{t('hire.w.notArrived')}</p> : null}
                  {seller && h.pay_to !== undefined ? (
                    <p data-testid="hire-pay-to">
                      {t('money.payTo')}: <strong className="breakall">{h.pay_to ? payToLine(h.pay_to) : t('money.payToMissing')}</strong>
                    </p>
                  ) : null}
                  {seller ? null : <p className="muted">{t('hire.w.returnTo')}</p>}
                  <div className="grid2">
                    <label className="field">
                      <span className="field__label">{t('money.payMethod')}</span>
                      <select value={method} onChange={(e) => setMethod(e.target.value as PayMethod | '')}>
                        <option value="" />
                        {PAY_METHODS.map((value) => (
                          <option key={value} value={value}>{t(`money.payMethod.${value}` as StringKey)}</option>
                        ))}
                      </select>
                    </label>
                    <label className="field">
                      <span className="field__label">{t('money.trxRef')}</span>
                      <input value={trx} maxLength={30} onChange={(e) => setTrx(e.target.value)} />
                    </label>
                  </div>
                </>
              ) : null}
              <div className="toolbar">
                {milestoneActions(m).map((action) => (
                  <button key={action} type="button" className="btn" disabled={busy || (action === 'paid' && !method)} onClick={() => void doMilestone(m.id, action)}>
                    {t(`hire.w.action.${action}` as StringKey)}
                  </button>
                ))}
              </div>
            </div>
          ))}
        </Card>
      ) : null}

      {link || h.promo_code || h.thread_id ? (
        <Card>
          {link ? <Row label={t('hire.w.link')} value={<span className="breakall">{link}</span>} /> : null}
          {h.promo_code ? <Row label={t('hire.w.code')} value={h.promo_code} /> : null}
          {h.thread_id ? (
            <Link className="btn" href={`${seller ? '/creators/inbox' : '/studio/inbox'}?thread=${h.thread_id}`}>
              {t('hire.w.chat')}
            </Link>
          ) : null}
          {h.link_code ? (
            <Link className="btn" href={`${seller ? '/creators/overlays' : '/studio/overlays'}?hire=${h.id}&format=${h.format}`}>
              {t('ov.open')}
            </Link>
          ) : null}
        </Card>
      ) : null}

      {h.timeline?.length ? (
        <Card title={t('hire.w.timeline')}>
          {h.timeline.map((event, index) => (
            <Row
              key={`${event.at}-${index}`}
              label={dateLine(event.at, locale)}
              value={t(`hire.w.hireState.${event.to}` as StringKey)}
            />
          ))}
        </Card>
      ) : null}
    </div>
  );
}
