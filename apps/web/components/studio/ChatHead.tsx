'use client';

import '@/lib/studio-final-register';
import '@/lib/studio-work-register';
import './studio.css';
import Link from 'next/link';
import { useState } from 'react';

import type { ThreadView } from '@/lib/market-deals';
import { ANSWERS, answersFor, WORK_STEPS, workAt, workNow, type WorkHire } from '@/lib/studio-work';
import { useApi } from '@/lib/useApi';

import { Pill, Thumb, useSums, useTitle } from './parts';
import { useDue } from './WorkPage';

const SAID = { draft: 'draft', draftLate: 'draftLate', change: 'draft', watching: 'watching', post: 'post', postLate: 'postLate', files: 'files', offer: 'offer', fund: 'fund' } as const;

/** The hire a chat is about (the header and the answers share one request). */
function useHire(thread: ThreadView) {
  return useApi<WorkHire>(thread.hire_id ? `/hires/${thread.hire_id}` : null).data;
}

/** What a chat is about and where that stands. */
export function ChatHead({ thread }: { thread: ThreadView }) {
  const hire = useHire(thread);
  const { t, money } = useSums();
  const title = useTitle();
  const due = useDue();
  const [now] = useState(() => Date.now());
  const deal = title({ title_en: thread.listing.title_en ?? null, title_bn: thread.listing.title_bn ?? null });
  const name = hire?.title ?? (deal || thread.subject || thread.counterpart.name || '');
  const next = hire ? workNow(hire, now) : null;
  const at = hire ? workAt(hire.state) : null;
  const line = next && next.line in SAID ? SAID[next.line as keyof typeof SAID] : null;
  const under = hire
    ? line && (next?.due || line === 'watching') ? t(`ms.d.${line}`, { date: due(next?.due ?? null, now) }) : ''
    : thread.hire_id ? '' : t(thread.contract_id ? 'ms.dealOn' : 'ms.dealNone');
  const href = thread.hire_id ? `/studio/hires/${thread.hire_id}` : thread.contract_id ? '/studio/work?tab=links' : thread.listing.slug ? `/studio/deals/${encodeURIComponent(thread.listing.slug)}` : null;
  return (
    <div className="sf-chat__head" data-testid="inbox-context">
      <Thumb url={thread.listing.image_urls?.[0] ?? null} name={name} size={44} />
      <span className="sf-grow">
        <b>
          {name}
          {hire && hire.protection !== 'COMMISSION_ONLY' ? `, ${money(hire.net_max_paisa ?? hire.funding_paisa)}` : ''}
        </b>
        <span className="sf-soft">{[thread.counterpart.name, under].filter(Boolean).join(' · ')}</span>
      </span>
      {hire ? (
        <Pill tone={at === null ? (hire.state === 'OFFERED' ? 'wait' : 'plain') : at === 5 ? 'good' : 'brand'}>
          {at === null ? t(hire.state === 'OFFERED' ? 'ms.p.offer' : 'ms.p.ended') : t(`wk.step.${WORK_STEPS[Math.min(at, 4)] ?? 'paid'}`)}
        </Pill>
      ) : null}
      {href ? (
        <Link className="sf-link" href={href}>
          {t(thread.hire_id ? 'wk.do.open' : 'ms.openDeal')}
        </Link>
      ) : null}
    </div>
  );
}

/** Short answers that fit. One only fills the box; the last button leads to the thing to do. */
export function QuickAnswers({ thread, onPick }: { thread: ThreadView; onPick: (text: string) => void }) {
  const { t } = useSums();
  const [now] = useState(() => Date.now());
  const hire = useHire(thread);
  const next = hire ? workNow(hire, now) : null;
  const set = thread.hire_id && !hire ? null : answersFor(hire?.state ?? null, Boolean(thread.contract_id));
  if (!set) return null;
  return (
    <div className="sf-quick" role="group" aria-label={t('ms.quick')} data-testid="quick-answers">
      {Array.from({ length: ANSWERS[set] }, (_, index) => {
        const text = t(`ms.q.${set}${index + 1}` as 'ms.q.ask1');
        return (
          <button key={index} type="button" className="sf-chip" onClick={() => onPick(text)}>
            {text}
          </button>
        );
      })}
      {hire && next?.mine ? (
        <Link className="sf-chip sf-chip--do" href={`/studio/hires/${hire.id}`}>
          {t(`wk.do.${next.act}`)}
        </Link>
      ) : null}
    </div>
  );
}
