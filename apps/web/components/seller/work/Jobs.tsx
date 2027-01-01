'use client';

import Link from 'next/link';
import { useState } from 'react';

import { Face } from '@/components/market-v2/Face';
import { JobSteps } from '@/components/seller/parts';
import { Holding, Nothing, Pill, useSums } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import { formatName, jobTitle } from '@/lib/channel';
import { EARLY_ACCESS_KEY } from '@/lib/features';
import type { NetLocale } from '@/lib/network';
import { firstName } from '@/lib/market-v2';
import { JOB_STEPS, jobNow, type JobNow, type SellerHire } from '@/lib/seller-jobs';
import { payHint } from '@/lib/studio-work';
import { useApi, type AsyncState } from '@/lib/useApi';

export const nameOf = (hire: Pick<SellerHire, 'counterpart'>) => hire.counterpart.display_name ?? hire.counterpart.name ?? '';

/** The sentence under a job's steps, with its day. */
export function useJobLine() {
  const { t, money, whenDay } = useSums();
  return (hire: SellerHire, stand: JobNow) =>
    t(`s.job.line.${stand.line}`, {
      name: firstName(nameOf(hire)),
      when: stand.due ? whenDay(stand.due) : '',
      sum: hire.owed ? money(hire.owed.amount_paisa) : '',
    });
}

/** What the job costs, as the creator gets it: agreed, at most, or per order. */
export function useJobSum() {
  const { t, money } = useSums();
  return (hire: Pick<SellerHire, 'pricing_model' | 'protection' | 'funding_paisa'>) => {
    const hint = payHint(hire);
    return hint === 'order' ? t('mv.p.commission') : hint === 'most' ? t('mv.p.upTo', { price: money(hire.funding_paisa) }) : money(hire.funding_paisa);
  };
}

export const messageHref = (hire: Pick<SellerHire, 'thread_id'>) => (hire.thread_id ? `/creators/inbox?thread=${hire.thread_id}` : '/creators/inbox');

/** One running job: who, for how much, its step of the five, what happens next, one button (D12). */
function JobCard({ hire, now }: { hire: SellerHire; now: number }) {
  const { t, locale } = useSums();
  const line = useJobLine();
  const sum = useJobSum();
  const stand = jobNow(hire, now);
  const name = nameOf(hire);
  const page = `/creators/hires/${hire.id}`;
  const href = stand.act === 'message' && hire.thread_id ? messageHref(hire) : page;
  const act = stand.act === 'message' && !hire.thread_id ? 'open' : stand.act;
  return (
    <article className="sf-card sl-job" data-mine={stand.mine || undefined} data-testid="job-card" data-state={hire.state}>
      <div className="sl-job__top">
        <Face name={name} url={hire.counterpart.avatar_url ?? null} size={54} />
        <div className="sl-job__who">
          <h2>
            <Link href={page}>{jobTitle(hire.title, locale)}</Link>
          </h2>
          <p className="sl-soft">
            {name}, {sum(hire)}
          </p>
        </div>
        <Pill tone={stand.mine ? 'brand' : 'plain'}>{stand.mine ? t('s.job.yours') : t('s.job.theirs', { name: firstName(name) })}</Pill>
        <Link className={`sf-btn ${stand.mine ? 'sf-btn--main' : ''}`} href={href} data-testid="job-act">
          {t(`s.job.do.${act}`, { name: firstName(name) })}
        </Link>
      </div>
      {stand.at === null ? null : <JobSteps names={JOB_STEPS.map((step) => t(`s.job.step.${step}`))} at={stand.at} />}
      <p className="sl-job__line">{line(hire, stand)}</p>
    </article>
  );
}

export function Jobs({ jobs, items, hiring }: { jobs: AsyncState<{ items: SellerHire[] }>; items: SellerHire[]; hiring: boolean }) {
  const { t } = useSums();
  const [now] = useState(() => Date.now());
  if (jobs.error && !jobs.data) return <ErrorState error={jobs.error} onRetry={jobs.reload} />;
  if (!jobs.data) return <Holding height={420} />;
  if (!items.length) {
    return (
      <Nothing title={t('s.job.none')} hint={t(hiring ? 's.job.noneHint' : 's.job.noneOff')}>
        {hiring ? (
          <Link className="sf-btn sf-btn--main" href="/creators/explore?goal=SHORT_VIDEO">
            {t('s.work.hire')}
          </Link>
        ) : null}
      </Nothing>
    );
  }
  return (
    <>
      {items.map((hire) => (
        <JobCard key={hire.id} hire={hire} now={now} />
      ))}
    </>
  );
}

/** Jobs that are over: what came of them, the result card where there is one, and hire again. */
export function FinishedJobs({ jobs, items, hiring }: { jobs: AsyncState<{ items: SellerHire[] }>; items: SellerHire[]; hiring: boolean }) {
  const { t, locale } = useSums();
  const line = useJobLine();
  const sum = useJobSum();
  const [now] = useState(() => Date.now());
  if (jobs.error && !jobs.data) return <ErrorState error={jobs.error} onRetry={jobs.reload} />;
  if (!jobs.data) return <Holding height={300} />;
  if (!items.length) return <Nothing title={t('s.job.noneDone')} hint={t('s.job.noneDoneHint')} />;
  return (
    <section className="sf-card">
      <ul className="sl-list">
        {items.map((hire) => {
          const stand = jobNow(hire, now);
          return (
            <li key={hire.id} data-testid="finished-job">
              <Face name={nameOf(hire)} url={hire.counterpart.avatar_url ?? null} size={46} />
              <span className="sl-list__words">
                <Link href={`/creators/hires/${hire.id}`}>
                  <b>{jobTitle(hire.title, locale)}</b>
                </Link>
                <small>{[nameOf(hire), formatName(hire.format, locale as NetLocale), stand.at === 5 ? sum(hire) : ''].filter(Boolean).join(', ')}</small>
                <small>{line(hire, stand)}</small>
              </span>
              {hire.result_card === 'ALLOWED' ? (
                <Link className="sf-btn" href={`/creators/hires/${hire.id}#result`}>
                  {t('s.job.result')}
                </Link>
              ) : null}
              {hiring && stand.at === 5 && hire.counterpart.handle ? (
                <Link className="sf-btn" href={`/creators/profile?${new URLSearchParams({ handle: hire.counterpart.handle, goal: hire.format })}`}>
                  {t('s.job.again')}
                </Link>
              ) : null}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

const LIST = EARLY_ACCESS_KEY.campaigns ?? 'campaigns';

/** The one line about a brief for many (D9): a place on the waiting list while it is not open. */
export function ManyAtOnce({ open }: { open: boolean }) {
  const { t } = useSums();
  const asked = useApi<{ items: { feature: string }[] }>(open ? null : '/early-access');
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const listed = sent || (asked.data?.items ?? []).some((item) => item.feature === LIST);
  async function join() {
    setBusy(true);
    setError(null);
    try {
      await api.post('/early-access', { feature: LIST });
      setSent(true);
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="sf-card sl-many" data-testid="many-at-once">
      <span className="sl-list__words">
        <b>{t('s.find.way.brief')}</b>
        <small>{t(open ? 's.job.manyOpen' : 's.job.many')}</small>
      </span>
      {error ? <ErrorState error={error} /> : null}
      {open ? (
        <Link className="sf-btn" href="/creators/campaigns/new">
          {t('s.job.write')}
        </Link>
      ) : listed ? (
        <Pill tone="good">{t('s.job.listed')}</Pill>
      ) : (
        <button type="button" className="sf-btn" disabled={busy} onClick={() => void join()} data-testid="early-access-ask">
          {t('s.job.join')}
        </button>
      )}
    </section>
  );
}
