'use client';

import '@/lib/market-v2-register';
import '@/lib/seller-register';
import '@/components/market-v2/market-v2.css';
import '@/components/studio/studio.css';
import '../seller.css';
import Link from 'next/link';
import { useEffect, useRef, useState, type FormEvent } from 'react';

import { SponsoredCard, SponsoredOfferForm } from '@/components/market/SponsoredCard';
import { Face } from '@/components/market-v2/Face';
import { creatorHref } from '@/components/market-v2/CreatorCardV2';
import { PageHeader } from '@/components/shell';
import { Holding, Nothing, useAddress, useSums, useTitle } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import { api, upload } from '@/lib/api';
import { jobTitle } from '@/lib/channel';
import type { StringKey } from '@/lib/i18n';
import { lastLine, offerExtras, percentOffer, percentProblem, rateLabel, SYSTEM_MESSAGES, type MessagesPage, type MessageView, type ThreadView } from '@/lib/market-deals';
import { firstName } from '@/lib/market-v2';
import { errorMessage } from '@/lib/orders';
import { findChats, openChat, QUICK, quickFor } from '@/lib/seller-chat';
import { jobNow, type SellerHire } from '@/lib/seller-jobs';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

/** `GET /v1/market/threads/{id}/work`. */
interface ChatWork {
  jobs: SellerHire[];
  products: number;
  days: number;
  delivered: number;
  payment: { count: number; amount_paisa: number; due_at: string | null; days_late: number } | null;
}

/** Messages (Messages.dc.html, PhoneMessages.dc.html): the chats, the words, and the work with that creator. */
export function SellerMessages() {
  const { t, num } = useSums();
  const { params, go } = useAddress();
  const threads = useApi<{ items: ThreadView[] }>('/market/threads');
  const [text, setText] = useState('');
  const items = threads.data?.items ?? [];
  const handle = params.get('with');
  const selected = openChat(items, params.get('thread'), handle);
  const shown = findChats(items, text);
  const back = () => go({ thread: null, with: null }, 'replace');
  return (
    <>
      <PageHeader title={t('nav.messages')} />
      <div className="content">
        <div className="sf-page sl-chats" data-open={selected ? 'true' : 'false'} data-testid="inbox">
          <section className="sl-chats__list" aria-label={t('nav.messages')}>
            <input className="sf-input" type="search" value={text} placeholder={t('s.msg.search')} aria-label={t('s.msg.search')} onChange={(event) => setText(event.target.value)} />
            {threads.error && !threads.data ? <ErrorState error={threads.error} onRetry={threads.reload} /> : null}
            {!threads.data && !threads.error ? <Holding height={320} /> : null}
            {threads.data && !items.length ? (
              <Nothing title={t('s.msg.empty')} hint={t('s.msg.emptyHint')}>
                <Link className="sf-btn sf-btn--main" href="/creators/explore">
                  {t('s.msg.find')}
                </Link>
              </Nothing>
            ) : null}
            {items.length && !shown.length ? <p className="sf-soft sl-chats__none">{t('s.msg.none')}</p> : null}
            <ul>
              {shown.map((thread) => (
                <ChatRow key={thread.id} thread={thread} open={thread.id === selected} onOpen={() => go({ thread: thread.id, with: null }, selected ? 'replace' : 'push')} />
              ))}
            </ul>
          </section>
          {selected ? (
            <Chat key={selected} id={selected} onBack={back} onChanged={threads.reload} />
          ) : (
            <section className="sl-chats__pick sf-wide">
              {handle && threads.data ? (
                <Nothing title={t('s.msg.empty')} hint={`@${num(handle)}`}>
                  <Link className="sf-btn sf-btn--main" href={creatorHref(handle)}>
                    {t('s.msg.page')}
                  </Link>
                </Nothing>
              ) : (
                <Nothing title={t('s.msg.pick')} hint={t('s.msg.pickHint')} />
              )}
            </section>
          )}
        </div>
      </div>
    </>
  );
}

function useAbout() {
  const title = useTitle();
  const { locale } = useSums();
  return (thread: ThreadView) => title({ title_en: thread.listing.title_en ?? null, title_bn: thread.listing.title_bn ?? null }) || jobTitle(thread.subject ?? '', locale);
}

/** A time today, else the day. */
function useShortTime() {
  const { locale, day } = useSums();
  const lang = locale === 'bn' ? 'bn-BD' : 'en-GB';
  const dhaka = (at: Date) => at.toLocaleDateString('en-CA', { timeZone: 'Asia/Dhaka' });
  return (iso: string) => (dhaka(new Date(iso)) === dhaka(new Date()) ? new Date(iso).toLocaleTimeString(lang, { timeZone: 'Asia/Dhaka', hour: 'numeric', minute: '2-digit' }) : day(iso));
}

function ChatRow({ thread, open, onOpen }: { thread: ThreadView; open: boolean; onOpen: () => void }) {
  const { t, locale, num } = useSums();
  const about = useAbout();
  const time = useShortTime();
  const name = thread.counterpart.name ?? (thread.counterpart.handle ? `@${thread.counterpart.handle}` : '');
  const last = lastLine(thread.last_message, t, locale);
  return (
    <li>
      <button type="button" className="sl-chatrow" aria-current={open ? 'true' : undefined} onClick={onOpen} data-testid="inbox-thread">
        <Face name={name} url={thread.counterpart.avatar_url ?? null} size={42} />
        <span className="sl-chatrow__words">
          <b>{name}</b>
          <small>{about(thread)}</small>
          {last ? <span>{last}</span> : null}
        </span>
        <span className="sl-chatrow__side">
          {thread.last_message_at ? <small>{time(thread.last_message_at)}</small> : null}
          {thread.unread ? (
            <i>
              <span aria-hidden="true">{num(thread.unread)}</span>
              <span className="sf-hidden">{t('s.msg.new', { n: thread.unread })}</span>
            </i>
          ) : null}
        </span>
      </button>
    </li>
  );
}

function Chat({ id, onBack, onChanged }: { id: string; onBack: () => void; onChanged: () => void }) {
  const { t, locale, whenDay } = useSums();
  const { can } = useShop();
  const about = useAbout();
  const page = useApi<MessagesPage>(`/market/threads/${id}/messages`);
  const work = useApi<ChatWork>(`/market/threads/${id}/work`);
  const [body, setBody] = useState('');
  const [rate, setRate] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [ideas, setIdeas] = useState<string[] | null>(null);
  const [thinking, setThinking] = useState(false);
  const [now] = useState(() => Date.now());
  const talk = useRef<HTMLDivElement | null>(null);
  const box = useRef<HTMLTextAreaElement | null>(null);
  const data = page.data;
  const newest = data?.items.at(-1)?.id;
  // The last words first, and again when a new one comes.
  useEffect(() => {
    const node = talk.current;
    if (node && newest) node.scrollTop = node.scrollHeight;
  }, [newest]);

  const handle = data?.thread.counterpart.handle;
  const name = data?.thread.counterpart.name ?? (handle ? `@${handle}` : '');
  const jobs = work.data?.jobs ?? [];
  const mine = jobs.find((job) => job.id === data?.thread.hire_id) ?? jobs[0];
  const draft = jobs.find((job) => jobNow(job, now).line === 'review');
  const quick = work.data ? quickFor(draft ? jobNow(draft, now) : mine ? jobNow(mine, now) : null, work.data.products > 0) : null;
  const terms = percentOffer(rate, data?.offer_bounds);
  const rateWrong = percentProblem(rate, t, locale, data?.offer_bounds);
  const writes = can('market.manage');

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      page.reload();
      onChanged();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  function send(event?: FormEvent) {
    event?.preventDefault();
    if (busy || !body.trim()) return;
    void run(async () => {
      await api.post(`/market/threads/${id}/messages`, { body: body.trim() });
      setBody('');
      setIdeas(null);
    });
  }

  async function picture(file: File | undefined) {
    if (!file) return;
    const form = new FormData();
    form.append('image', file);
    setBusy(true);
    setError(null);
    try {
      await upload(`/market/threads/${id}/attachments`, form);
      page.reload();
      onChanged();
    } catch {
      setError(t('s.msg.attachBad'));
    } finally {
      setBusy(false);
    }
  }

  // Suggestions only fill the box; nothing is sent until Send.
  async function suggest() {
    setThinking(true);
    setError(null);
    try {
      setIdeas((await api.post<{ replies: string[] }>(`/market/threads/${id}/smart-replies`, {})).replies);
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setThinking(false);
    }
  }

  function fill(text: string) {
    setBody(text);
    box.current?.focus();
  }

  function offer(replyTo?: string) {
    if (!terms) return;
    void run(async () => {
      await api.post(replyTo ? `/market/messages/${replyTo}/offer/counter` : `/market/threads/${id}/offers`, { terms });
      setRate('');
    });
  }

  return (
    <>
      <section className="sl-chat" aria-label={name} data-testid="chat">
        <header className="sl-chat__head">
          <button type="button" className="sf-panel__back" onClick={onBack} aria-label={t('s.msg.back')} data-testid="inbox-back">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M19 12H5M11 6l-6 6 6 6" />
            </svg>
          </button>
          <span className="sl-chat__who">
            <h2>{name}</h2>
            {data ? <small>{about(data.thread)}</small> : null}
          </span>
          {handle ? (
            <Link className="sf-btn" href={creatorHref(handle)}>
              {t('s.msg.page')}
            </Link>
          ) : null}
        </header>
        {work.data ? (
          <details className="sl-chat__work">
            <summary>{t('s.msg.work', { name: firstName(name) })}</summary>
            <WorkWith work={work.data} name={firstName(name)} now={now} />
          </details>
        ) : null}
        <div className="sl-chat__talk" ref={talk} tabIndex={0} role="log" aria-label={name}>
          {page.error && !data ? <ErrorState error={page.error} onRetry={page.reload} /> : null}
          {!data && !page.error ? <Holding height={260} /> : null}
          {data?.masking ? <p className="sl-chat__note">{locale === 'bn' ? data.mask_notice.bn : data.mask_notice.en}</p> : null}
          <ol>
            {(data?.items ?? []).map((message) => (
              <Message key={message.id} message={message} busy={busy} onAct={run} onCounter={() => offer(message.id)} canCounter={terms !== null} />
            ))}
          </ol>
          {draft ? (
            <Link className="sl-chat__draft" href={`/creators/hires/${draft.id}`} data-testid="chat-draft">
              <Face name={name} url={data?.thread.counterpart.avatar_url ?? null} size={56} />
              <span>
                <b>{t('s.msg.draft', { title: jobTitle(draft.title, locale) })}</b>
                {draft.review_due_at ? <small>{t('s.msg.draftBy', { when: whenDay(draft.review_due_at) })}</small> : null}
                <em>{t('s.msg.draftGo')}</em>
              </span>
            </Link>
          ) : null}
        </div>
        {writes ? (
          <div className="sl-chat__foot">
            <p className="sl-chat__safe sf-narrow">{t('s.msg.safe')}</p>
            <div className="sf-quick" role="group" aria-label={t('s.msg.quick')} data-testid="quick-answers">
              {quick
                ? Array.from({ length: QUICK[quick] }, (_, index) => {
                    const words = t(`s.msg.q.${quick}${index + 1}` as 's.msg.q.new1');
                    return (
                      <button key={words} type="button" className="sf-chip" onClick={() => fill(words)}>
                        {words}
                      </button>
                    );
                  })
                : null}
              {data?.smart_replies ? (
                <button type="button" className="sf-chip" disabled={thinking} onClick={() => void suggest()}>
                  {t(thinking ? 's.msg.suggesting' : 's.msg.suggest')}
                </button>
              ) : null}
            </div>
            {ideas ? (
              <div className="sf-quick" role="status">
                {ideas.map((idea) => (
                  <button key={idea} type="button" className="sf-chip sl-idea" onClick={() => fill(idea)}>
                    {idea}
                  </button>
                ))}
                <small className="sf-soft">{t(ideas.length ? 's.msg.suggestHint' : 's.msg.suggestNone')}</small>
              </div>
            ) : null}
            {error ? (
              <p className="sf-bad" role="alert">
                {error}
              </p>
            ) : null}
            <form className="sl-write" onSubmit={send}>
              <label className="sf-btn sl-write__clip" title={t('s.msg.attach')}>
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <path d="m21 11.5-8.6 8.6a5.5 5.5 0 0 1-7.8-7.8l8.6-8.6a3.7 3.7 0 0 1 5.2 5.2l-8.6 8.6a1.8 1.8 0 0 1-2.6-2.6l7.9-7.9" />
                </svg>
                <span className="sf-hidden">{t('s.msg.attach')}</span>
                <input
                  className="sf-hidden"
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  disabled={busy}
                  onChange={(event) => {
                    const file = event.target.files?.[0];
                    event.target.value = '';
                    void picture(file);
                  }}
                />
              </label>
              <textarea
                ref={box}
                className="sf-input"
                rows={1}
                value={body}
                maxLength={2000}
                placeholder={t('s.msg.write')}
                aria-label={t('s.msg.write')}
                onChange={(event) => setBody(event.target.value)}
                onKeyDown={(event) => {
                  // Enter sends with a keyboard; on a phone it makes a new line.
                  if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing && window.matchMedia('(pointer: fine)').matches) {
                    event.preventDefault();
                    send();
                  }
                }}
              />
              <button type="submit" className="sf-btn sf-btn--main" disabled={busy || !body.trim()}>
                {t('s.msg.send')}
              </button>
            </form>
            {/* A job is paid work at an agreed price: commission offers belong to products only. */}
            {data && !data.thread.hire_id ? (
              <details className="sf-more">
                <summary>{t('s.msg.offer')}</summary>
                <div className="sl-offerline">
                  <input className="sf-input" inputMode="decimal" value={rate} aria-label={t('s.msg.offerRate')} placeholder={t('s.msg.offerRate')} aria-invalid={rateWrong ? true : undefined} aria-describedby={rateWrong ? 'offer-rate-problem' : undefined} onChange={(event) => setRate(event.target.value)} />
                  <button type="button" className="sf-btn" disabled={busy || !terms} onClick={() => offer()}>
                    {t('s.msg.offerGo')}
                  </button>
                </div>
                <small className="sf-soft">{t('deal.inbox.offerHint')}</small>
                {rateWrong ? (
                  <p className="sf-bad" role="alert" id="offer-rate-problem">
                    {rateWrong}
                  </p>
                ) : null}
              </details>
            ) : null}
            {data?.sponsored_offers ? <SponsoredOfferForm threadId={id} busy={busy} onAct={run} /> : null}
          </div>
        ) : null}
      </section>
      <aside className="sl-chats__work" aria-label={t('s.msg.work', { name: firstName(name) })}>
        <h3>{t('s.msg.work', { name: firstName(name) })}</h3>
        {work.data ? <WorkWith work={work.data} name={firstName(name)} now={now} /> : work.error ? null : <Holding height={160} />}
        <p className="sl-chat__safebox">{t('s.msg.safe')}</p>
      </aside>
    </>
  );
}

/** Beside the words: the jobs, the products and the next payment with this creator. */
function WorkWith({ work, now }: { work: ChatWork; name: string; now: number }) {
  const { t, locale, money, dayMonth } = useSums();
  const { payment } = work;
  if (!work.jobs.length && !work.products && !payment) return <p className="sf-soft">{t('s.msg.noWork')}</p>;
  return (
    <ul className="sl-with" data-testid="chat-work">
      {work.jobs.map((job) => {
        const stand = jobNow(job, now);
        return (
          <li key={job.id}>
            <Link className="sf-link" href={`/creators/hires/${job.id}`}>
              {jobTitle(job.title, locale)}
            </Link>
            <small>{[stand.mine ? t('s.job.yours') : null, job.protection === 'COMMISSION_ONLY' ? null : money(job.funding_paisa)].filter(Boolean).join(', ')}</small>
          </li>
        );
      })}
      {work.products ? (
        <li>
          <Link className="sf-link" href="/creators/work?tab=products">
            {t('s.msg.products', { n: work.products })}
          </Link>
          <small>{t('s.msg.delivered', { n: work.delivered, days: work.days })}</small>
        </li>
      ) : null}
      {payment ? (
        <li data-late={payment.days_late > 0 || undefined}>
          <Link className="sf-link" href="/creators/money">
            {payment.days_late > 0 ? t('s.msg.latePay', { sum: money(payment.amount_paisa), n: payment.days_late }) : t('s.msg.next', { sum: money(payment.amount_paisa) })}
          </Link>
          {payment.due_at && payment.days_late <= 0 ? <small>{t('s.pay.dueOn', { day: dayMonth(payment.due_at) })}</small> : null}
        </li>
      ) : null}
    </ul>
  );
}

function Message({ message, busy, onAct, onCounter, canCounter }: { message: MessageView; busy: boolean; onAct: (action: () => Promise<unknown>) => Promise<void>; onCounter: () => void; canCounter: boolean }) {
  const { t, locale, when } = useSums();
  const side = message.from === 'SYSTEM' ? 'middle' : message.mine ? 'mine' : 'theirs';
  if (message.kind === 'SPONSORED' && message.sponsorship) {
    return (
      <li data-side={side}>
        <SponsoredCard view={message.sponsorship} busy={busy} onAct={onAct} />
      </li>
    );
  }
  const known = message.kind === 'SYSTEM' && (SYSTEM_MESSAGES as readonly string[]).includes(message.body ?? '');
  const text = known ? t(`deal.inbox.system.${message.body}` as StringKey) : message.kind === 'OFFER' ? t('deal.inbox.offerLabel', { rate: rateLabel(message.offer_terms, locale) }) : message.body;
  const extras = message.kind === 'OFFER' ? offerExtras(message.offer_terms, t, locale) : [];
  const act = (what: 'accept' | 'decline') => void onAct(() => api.post(`/market/messages/${message.id}/offer/${what}`));
  return (
    <li data-side={side}>
      {text ? <p>{text}</p> : null}
      {extras.length ? <small>{extras.join(' · ')}</small> : null}
      {message.attachment_urls.map((url) => (
        <a key={url} href={url} target="_blank" rel="noreferrer noopener" aria-label={t('s.msg.picture')}>
          {/* eslint-disable-next-line @next/next/no-img-element -- signed links to what the two sent each other */}
          <img src={url} alt="" loading="lazy" />
        </a>
      ))}
      <small>
        {message.kind === 'OFFER' && message.offer_state && message.offer_state !== 'OPEN' ? `${t(`deal.inbox.offerState.${message.offer_state}`)}, ` : ''}
        {when(message.created_at)}
      </small>
      {message.kind === 'OFFER' && message.offer_state === 'OPEN' && !message.mine ? (
        <span className="sl-chat__offer">
          <button type="button" className="sf-btn sf-btn--main" disabled={busy} onClick={() => act('accept')}>
            {t('deal.inbox.acceptOffer')}
          </button>
          <button type="button" className="sf-btn" disabled={busy} onClick={() => act('decline')}>
            {t('deal.inbox.declineOffer')}
          </button>
          <button type="button" className="sf-btn" disabled={busy || !canCounter} onClick={onCounter}>
            {t('deal.inbox.counter')}
          </button>
        </span>
      ) : null}
    </li>
  );
}
