'use client';

import '@/lib/network-screen-register';
import '@/lib/market-v2-register';
import '@/lib/seller-register';
import '@/components/market-v2/market-v2.css';
import '../seller.css';
import Link from 'next/link';
import { useState } from 'react';

import { MadeDealFee } from '@/components/fees/FeeBreakdown';
import { AdPlacement } from '@/components/hire/AdPlacement';
import { BriefLines } from '@/components/hire/BriefLines';
import { DeliverableCard } from '@/components/hire/DeliverableCard';
import { ResultCard } from '@/components/hire/Growth';
import { HireExtras } from '@/components/hire/HireExtras';
import { HireReviewCard } from '@/components/hire/Review';
import { Face } from '@/components/market-v2/Face';
import { JobSteps } from '@/components/seller/parts';
import { PageHeader } from '@/components/shell';
import { Holding, Panel, Pill, useSums } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import { formatName, platformName, termsLine } from '@/lib/channel';
import type { DeliverableView, HireWithWork } from '@/lib/hire-deliver';
import { briefText, goLink, hireActions, type MilestoneView } from '@/lib/hire-work';
import type { StringKey } from '@/lib/i18n';
import { PAY_METHODS, paidLine, paidRef, payToLine, type PayMethod } from '@/lib/market-money';
import { firstName } from '@/lib/market-v2';
import { SITE, type NetLocale } from '@/lib/network';
import { hirePlacement } from '@/lib/placements';
import { JOB_STEPS, jobNow, type DraftNote, type SellerHire } from '@/lib/seller-jobs';
import { useApi } from '@/lib/useApi';

import { messageHref, nameOf, useJobLine, useJobSum } from './Jobs';
import { ReviewDraft, type Answered } from './ReviewDraft';

type Job = HireWithWork & SellerHire & { deliverable?: (DeliverableView & { notes?: DraftNote[] }) | null };

/**
 * One paid job as the shop sees it (seller app final, S5): its step, the one thing to do now
 * (watch the draft, pay, check the post), then the money, the brief and what happened.
 */
export function JobPage({ id }: { id: string }) {
  const { t, money, dayMonth, when } = useSums();
  const { locale } = useSums();
  const job = useApi<Job>(`/hires/${id}`);
  const line = useJobLine();
  const sum = useJobSum();
  const [now] = useState(() => Date.now());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [answered, setAnswered] = useState<Answered | null>(null);
  const [reason, setReason] = useState('');
  const h = job.data;

  async function run(path: string, body: unknown = {}): Promise<boolean> {
    setBusy(true);
    setError(null);
    try {
      await api.post(path, body);
      job.reload();
      return true;
    } catch (caught) {
      setError(caught);
      return false;
    } finally {
      setBusy(false);
    }
  }

  if (!h) {
    return (
      <>
        <PageHeader title={t('nav.work')} />
        <div className="content">{job.error ? <ErrorState error={job.error} onRetry={job.reload} /> : <Holding height={420} />}</div>
      </>
    );
  }
  // One job read on its own says what is owed in its payments.
  const due = h.milestones?.find((one) => one.i_pay && (one.state === 'DUE' || one.state === 'MARKED'));
  const stand = jobNow({ ...h, owed: h.owed ?? (due && due.kind !== 'RETURN' ? { kind: due.kind, amount_paisa: due.amount_paisa, state: due.state as 'DUE' | 'MARKED', due_at: due.due_at } : null) }, now);
  const name = firstName(nameOf(h));
  const work = h.deliverable ?? null;
  const reviewing = work?.state === 'IN_REVIEW' && h.state === 'DRAFT_SUBMITTED' && !answered;
  const words = answered === 'asked' ? 'askedDone' : (answered ?? 'approved');
  const actions = hireActions(h);
  const placement = hirePlacement(h.format, h.brief);
  const brief = briefText(h.brief, placement !== null);
  const link = goLink(SITE, h.link_code);
  const canReview = Boolean(h.review?.enabled && h.review.can_write);
  const keep = typeof h.terms.keep_live_days === 'number' ? h.terms.keep_live_days : null;
  const toPay = (h.milestones ?? []).filter((one) => one.i_pay && one.state === 'DUE');

  return (
    <>
      <PageHeader title={h.title} subtitle={`${nameOf(h)}, ${sum(h)}`} />
      <div className="content">
        <div className="sf-page" data-testid="job-page" data-bar={reviewing || undefined}>
          {error ? <ErrorState error={error} /> : null}
          {answered ? (
            <section className="sf-card sl-answered" role="status" data-testid={`draft-${answered}`}>
              {answered === 'approved' ? (
                <span className="sl-sent" aria-hidden="true">
                  <svg width="27" height="27" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round">
                    <path d="m5 12.5 4.5 4.5L19 7.5" />
                  </svg>
                </span>
              ) : null}
              <h2>{t(`s.rev.${words}`, { name })}</h2>
              <p>
                {t(`s.rev.${words}Body`, { name })} {answered === 'approved' && keep ? t('s.rev.keep', { n: keep }) : ''} {answered === 'approved' && h.protection === 'DIRECT_UNPROTECTED' ? t('s.rev.payAfter', { name, sum: money(h.funding_paisa - h.advance_paisa) }) : ''}
                {answered === 'asked' ? t('s.rev.left', { n: work?.revisions_left ?? 0 }) : ''}
              </p>
              <Link className="sf-btn" href="/creators/work?tab=jobs">
                {t('s.rev.back')}
              </Link>
            </section>
          ) : null}
          {reviewing && work ? (
            <ReviewDraft
              key={`${work.id}:${work.revision_count}`}
              hire={h}
              work={work}
              onChanged={job.reload}
              onAnswered={(how) => {
                setAnswered(how);
                job.reload();
              }}
            />
          ) : (
            <section className="sf-card sl-job" data-mine={stand.mine || undefined}>
              <div className="sl-job__top">
                <Face name={nameOf(h)} url={h.counterpart.avatar_url ?? null} size={54} />
                <p className="sl-job__who sl-job__line" data-testid="job-line">
                  {line({ ...h, owed: h.owed ?? null }, stand)}
                </p>
                <Pill tone={stand.mine ? 'brand' : 'plain'}>{stand.at === 5 ? t('s.job.done') : stand.mine ? t('s.job.yours') : t('s.job.theirs', { name })}</Pill>
                {h.thread_id ? (
                  <Link className="sf-btn" href={messageHref(h)}>
                    {t('s.job.do.message', { name })}
                  </Link>
                ) : null}
                {actions.includes('fund') ? (
                  <button type="button" className="sf-btn sf-btn--main" disabled={busy} onClick={() => void run(`/hires/${h.id}/fund`)}>
                    {t('s.job.do.fund')}
                  </button>
                ) : null}
              </div>
              {stand.at === null ? null : <JobSteps names={JOB_STEPS.map((step) => t(`s.job.step.${step}`))} at={stand.at} />}
            </section>
          )}
          {toPay.map((one) => (
            <PayPart key={one.id} hire={h} part={one} busy={busy} run={run} />
          ))}
          {canReview ? <HireReviewCard hire={h} onChanged={job.reload} /> : null}
          {reviewing ? null : <DeliverableCard hire={h} busy={busy} run={run} onError={setError} />}
          <div id="result">
            <ResultCard hire={h} onChanged={job.reload} />
          </div>
          {canReview ? null : <HireReviewCard hire={h} onChanged={job.reload} />}
          <div className="sl-two sl-jobfacts">
            <div className="sf-block">
              <Panel title={t('s.job.money')}>
                <MadeDealFee dealId={h.id} creatorPaisa={h.funding_paisa} feePaisa={h.seller_fee_paisa ?? 0} discountPaisa={h.fee_discount_paisa} promotionId={h.promotion_id} />
                {h.milestones?.length ? (
                  <ul className="sl-list">
                    {h.milestones.map((one) => (
                      <li key={one.id}>
                        <span className="sl-list__words">
                          <b>{t(`hire.w.milestone.${one.kind}` as StringKey)}</b>
                          <small>{[t(`hire.w.mState.${one.state}` as StringKey), one.trx_ref ? paidLine(one.trx_ref) : ''].filter(Boolean).join(', ')}</small>
                        </span>
                        <b>{money(one.amount_paisa)}</b>
                        {!one.i_pay && one.state === 'MARKED' ? (
                          <span className="sl-acts">
                            <button type="button" className="sf-btn sf-btn--main" disabled={busy} onClick={() => void run(`/hires/${h.id}/milestones/${one.id}/received`, { received: true })}>
                              {t('hire.w.action.received')}
                            </button>
                            <button type="button" className="sf-btn" disabled={busy} onClick={() => void run(`/hires/${h.id}/milestones/${one.id}/received`, { received: false })}>
                              {t('hire.w.action.notReceived')}
                            </button>
                          </span>
                        ) : null}
                      </li>
                    ))}
                  </ul>
                ) : null}
                <p className="sf-soft">{t(h.unprotected ? 's.offer.direct' : (`hire.w.protection.${h.protection}` as StringKey), { name })}</p>
              </Panel>
              <HireExtras hire={h} busy={busy} run={run} onError={setError} />
            </div>
            <div className="sf-block">
              <Panel title={t('s.job.about')}>
                <dl className="sl-facts2">
                  <div>
                    <dt>{t('hire.rc.format')}</dt>
                    <dd>{[formatName(h.format, locale as NetLocale), h.platform ? platformName(h.platform) : ''].filter(Boolean).join(', ')}</dd>
                  </div>
                  <div>
                    <dt>{t('hire.rc.model')}</dt>
                    <dd>{termsLine(h.terms, locale as NetLocale)}</dd>
                  </div>
                  <div>
                    <dt>{t('hire.w.draftDue')}</dt>
                    <dd>{dayMonth(h.draft_due_at)}</dd>
                  </div>
                  {h.publish_from && h.publish_by ? (
                    <div>
                      <dt>{t('s.job.window')}</dt>
                      <dd>
                        {dayMonth(h.publish_from)} – {dayMonth(h.publish_by)}
                      </dd>
                    </div>
                  ) : null}
                  {link ? (
                    <div>
                      <dt>{t('hire.w.link')}</dt>
                      <dd className="breakall">{link}</dd>
                    </div>
                  ) : null}
                  {h.promo_code ? (
                    <div>
                      <dt>{t('hire.w.code')}</dt>
                      <dd>{h.promo_code}</dd>
                    </div>
                  ) : null}
                </dl>
                {h.end_reason ? <p className="sf-soft">{h.end_reason}</p> : null}
                {placement ? <AdPlacement {...placement} /> : null}
                {brief ? <BriefLines brief={brief} /> : null}
                {h.link_code ? (
                  <Link className="sf-link" href={`/creators/overlays?hire=${h.id}&format=${h.format}`}>
                    {t('ov.open')}
                  </Link>
                ) : null}
              </Panel>
              {h.timeline?.length ? (
                <Panel title={t('hire.w.timeline')}>
                  <ul className="sl-list">
                    {h.timeline.map((event, index) => (
                      <li key={`${event.at}-${index}`}>
                        <span className="sl-list__words">{t(`hire.w.hireState.${event.to}` as StringKey)}</span>
                        <small className="sf-soft">{when(event.at)}</small>
                      </li>
                    ))}
                  </ul>
                </Panel>
              ) : null}
              {actions.some((one) => one === 'cancel' || one === 'withdraw') ? (
                <details className="sl-door sf-card">
                  <summary>
                    <span>
                      <b>{t(actions.includes('withdraw') ? 's.job.takeBack' : 's.job.stop')}</b>
                      <small>{t(actions.includes('withdraw') ? 's.job.takeBackHint' : 's.job.stopHint')}</small>
                    </span>
                  </summary>
                  <div className="sf-block">
                    <label className="sf-field">
                      <span>{t('hire.w.reason')}</span>
                      <input className="sf-input" value={reason} maxLength={300} onChange={(event) => setReason(event.target.value)} />
                    </label>
                    <button type="button" className="sf-btn" disabled={busy} onClick={() => void run(`/hires/${h.id}/cancel`, { reason: reason || null })}>
                      {t(actions.includes('withdraw') ? 's.job.takeBack' : 's.job.stop')}
                    </button>
                  </div>
                </details>
              ) : null}
            </div>
          </div>
        </div>
      </div>
    </>
  );
}

/** One payment to the creator: where to send it, then how it was sent. */
function PayPart({ hire, part, busy, run }: { hire: Job; part: MilestoneView; busy: boolean; run: (path: string, body?: unknown) => Promise<boolean> }) {
  const { t, money, num, dayMonth } = useSums();
  const [method, setMethod] = useState<PayMethod | ''>('');
  const [trx, setTrx] = useState('');
  return (
    <Panel title={t('s.job.payTitle', { name: firstName(nameOf(hire)), sum: money(part.amount_paisa) })} testId="job-pay">
      {part.refused_at ? <p className="notice notice--warn">{t('hire.w.notArrived')}</p> : null}
      <p data-testid="hire-pay-to">
        {t('money.payTo')}: <strong className="breakall">{hire.pay_to ? num(payToLine(hire.pay_to)) : t('money.payToMissing')}</strong>, {t('s.job.payBy', { when: dayMonth(part.due_at) })}
      </p>
      <div className="sf-fields">
        <label className="sf-field">
          <span>{t('money.payMethod')}</span>
          <select className="sf-input" value={method} onChange={(event) => setMethod(event.target.value as PayMethod | '')}>
            <option value="" />
            {PAY_METHODS.map((value) => (
              <option key={value} value={value}>
                {t(`money.payMethod.${value}` as StringKey)}
              </option>
            ))}
          </select>
        </label>
        <label className="sf-field">
          <span>{t('money.trxRef')}</span>
          <input className="sf-input" value={trx} maxLength={30} autoCapitalize="characters" onChange={(event) => setTrx(event.target.value)} />
        </label>
      </div>
      <button type="button" className="sf-btn sf-btn--main" disabled={busy || !method} onClick={() => void run(`/hires/${hire.id}/milestones/${part.id}/paid`, { trx_ref: paidRef(method, trx) })}>
        {t('s.job.paid')}
      </button>
    </Panel>
  );
}
