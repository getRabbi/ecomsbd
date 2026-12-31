'use client';

import dynamic from 'next/dynamic';
import Link from 'next/link';
import { useSearchParams, useRouter } from 'next/navigation';
import { useState, type FormEvent } from 'react';

import { SponsoredCard, SponsoredOfferForm } from '@/components/market/SponsoredCard';
import { Card, EmptyState, ErrorState, LoadingBlock } from '@/components/ui';
import { api } from '@/lib/api';
import {
  lastLine,
  percentOffer,
  percentProblem,
  rateLabel,
  SYSTEM_MESSAGES,
  type MessagesPage,
  type MessageView,
  type ThreadView,
} from '@/lib/market-deals';
import type { StringKey } from '@/lib/i18n';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

/** The Studio's own header and short answers; a shop never loads them. */
const ChatHead = dynamic(() => import('@/components/studio/ChatHead').then((m) => m.ChatHead));
const QuickAnswers = dynamic(() => import('@/components/studio/ChatHead').then((m) => m.QuickAnswers));

/**
 * Deal chat for both personas (V5 §5.3.8, §5.4): threads on the left, the
 * chosen one on the right (`?thread=`). Before a contract the API masks contact
 * details on write and says so; offers carry terms the other side accepts,
 * declines or counters; a sponsored post (WP-M6.4, ESCROW) is its own card.
 * Realtime refreshes arrive through the MARKET topic.
 */
export function DealInbox({ base }: { base: '/studio/inbox' | '/creators/inbox' }) {
  const { t, locale } = useSession();
  const router = useRouter();
  const selected = useSearchParams().get('thread');
  const threads = useApi<{ items: ThreadView[] }>('/market/threads');
  const items = threads.data?.items ?? [];
  const seller = base === '/creators/inbox';

  // R2 F4: two panes (threads, conversation); on a phone the list, then the conversation.
  return (
    <div className="inbox" data-open={selected ? 'true' : 'false'} data-app={seller ? undefined : 'studio'} data-testid="inbox">
      <section className="inbox__list card" aria-label={t('deal.inbox.title')}>
        {threads.error ? <ErrorState error={threads.error} onRetry={threads.reload} /> : null}
        {!threads.data && !threads.error ? <LoadingBlock rows={4} columns={1} /> : null}
        {threads.data && items.length === 0 ? (
          <EmptyState
            title={t('deal.inbox.empty')}
            hint={t(seller ? 'inbox.emptySeller' : 'inbox.emptyCreator')}
            action={
              <Link className="btn btn--sm" href={seller ? '/creators/explore' : '/studio/opportunities'}>
                {t(seller ? 'pal.net.find' : 'pal.st.findDeals')}
              </Link>
            }
          />
        ) : null}
        <ul className="inbox__threads">
          {items.map((thread) => {
            const title = threadTitle(thread, locale);
            const who = thread.counterpart.handle ? `@${thread.counterpart.handle}` : thread.counterpart.name ?? '';
            const last = lastLine(thread.last_message, t, locale);
            return (
              <li key={thread.id}>
                <button
                  type="button"
                  className="inbox__thread"
                  aria-current={thread.id === selected ? 'true' : undefined}
                  data-unread={thread.unread > 0}
                  onClick={() => router.replace(`${base}?thread=${thread.id}`)}
                  data-testid="inbox-thread"
                >
                  <span className="inbox__who">
                    <strong>{who}</strong>
                    {thread.last_message_at ? <span className="inbox__time">{shortTime(thread.last_message_at, locale)}</span> : null}
                  </span>
                  <span className="inbox__subject">{title}</span>
                  {last ? <span className="inbox__preview">{last}</span> : null}
                  {thread.unread ? (
                    <span className="inbox__unread" aria-label={t('inbox.unread', { n: thread.unread })}>
                      {thread.unread}
                    </span>
                  ) : null}
                </button>
              </li>
            );
          })}
        </ul>
      </section>
      <section className="inbox__pane">
        {selected ? (
          <>
            <Link href={base} className="btn btn--ghost btn--sm inbox__back" data-testid="inbox-back">
              {t('inbox.back')}
            </Link>
            <Thread key={selected} threadId={selected} onRead={threads.reload} seller={seller} />
          </>
        ) : (
          <Card>
            <EmptyState title={t('deal.inbox.pick')} />
          </Card>
        )}
      </section>
    </div>
  );
}

function threadTitle(thread: ThreadView, locale: string): string {
  return (locale === 'bn' ? thread.listing.title_bn : null) ?? thread.listing.title_en ?? thread.subject ?? '';
}

function shortTime(iso: string, locale: string): string {
  const at = new Date(iso);
  const today = new Date().toDateString() === at.toDateString();
  return at.toLocaleString(locale === 'bn' ? 'bn-BD' : 'en-GB', today ? { hour: '2-digit', minute: '2-digit' } : { day: 'numeric', month: 'short' });
}

/** The deal or hire a conversation is about, linked to its page in this app. */
function ContextCard({ thread, seller }: { thread: ThreadView; seller: boolean }) {
  const { t, locale } = useSession();
  const title = threadTitle(thread, locale);
  let href: string | null = null;
  let kind: StringKey = 'inbox.aboutDeal';
  if (thread.hire_id) {
    kind = 'inbox.aboutHire';
    href = `${seller ? '/creators/hires' : '/studio/hires'}/${thread.hire_id}`;
  } else if (seller) {
    href = thread.contract_id ? '/creators/work?tab=products&show=creators' : '/creators/work?tab=products';
  } else if (thread.listing.slug) {
    href = `/studio/deals/${thread.listing.slug}`;
  }
  return (
    <div className="inbox__context" data-testid="inbox-context">
      <span className="menu__caption">{t(kind)}</span>
      <strong>{title}</strong>
      {thread.counterpart.name ? <span className="card__hint">{t('hire.w.with', { name: thread.counterpart.name })}</span> : null}
      {href ? (
        <Link href={href} className="btn btn--ghost btn--sm">
          {t('inbox.openContext')}
        </Link>
      ) : null}
    </div>
  );
}

function Thread({ threadId, onRead, seller }: { threadId: string; onRead: () => void; seller: boolean }) {
  const { t, locale } = useSession();
  const page = useApi<MessagesPage>(`/market/threads/${threadId}/messages`);
  const [body, setBody] = useState('');
  const [rate, setRate] = useState('');
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  // WP-M6.3: suggestions only fill the box; nothing is sent until Send.
  const [replies, setReplies] = useState<string[] | null>(null);
  const [suggesting, setSuggesting] = useState(false);

  async function suggest() {
    setSuggesting(true);
    setError(null);
    try {
      const answer = await api.post<{ replies: string[] }>(`/market/threads/${threadId}/smart-replies`, {});
      setReplies(answer.replies);
    } catch (caught) {
      setError(caught);
    } finally {
      setSuggesting(false);
    }
  }

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      page.reload();
      onRead();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  function send(event: FormEvent) {
    event.preventDefault();
    if (!body.trim()) return;
    void run(async () => {
      await api.post(`/market/threads/${threadId}/messages`, { body: body.trim() });
      setBody('');
      setReplies(null);
    });
  }

  // QA-06: one reading of the box decides the message, both buttons and the request.
  const bounds = page.data?.offer_bounds;
  const terms = percentOffer(rate, bounds);
  const rateWrong = percentProblem(rate, t, locale, bounds);

  function offer(replyTo?: string) {
    if (!terms) return;
    void run(async () => {
      if (replyTo) {
        await api.post(`/market/messages/${replyTo}/offer/counter`, { terms });
      } else {
        await api.post(`/market/threads/${threadId}/offers`, { terms });
      }
      setRate('');
    });
  }

  const data = page.data;
  const title = data
    ? ((locale === 'bn' ? data.thread.listing.title_bn : null) ?? data.thread.listing.title_en ?? data.thread.subject ?? '')
    : '';
  // A hire is paid work at an agreed price: commission offers belong to deals only.
  const deal = !data?.thread.hire_id;
  const offerForm = deal ? (
    <>
      <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
        <input
          className="input"
          inputMode="decimal"
          value={rate}
          placeholder={t('deal.inbox.offer')}
          aria-label={t('deal.inbox.offer')}
          aria-invalid={rateWrong ? true : undefined}
          aria-describedby={rateWrong ? 'offer-rate-problem' : undefined}
          onChange={(event) => setRate(event.target.value)}
          style={{ maxWidth: 120 }}
        />
        <button type="button" className="btn" disabled={busy || !terms} onClick={() => offer()}>
          {t('deal.inbox.makeOffer')}
        </button>
      </div>
      {rateWrong ? (
        <p className="notice notice--warn" role="alert" id="offer-rate-problem" style={{ marginTop: 8 }}>
          {rateWrong}
        </p>
      ) : null}
    </>
  ) : null;
  return (
    <Card title={seller ? title : undefined} hint={seller ? (data?.thread.counterpart.name ?? undefined) : undefined}>
      {data ? seller ? <ContextCard thread={data.thread} seller={seller} /> : <ChatHead thread={data.thread} /> : null}
      {page.error ? <ErrorState error={page.error} onRetry={page.reload} /> : null}
      {error ? <ErrorState error={error} /> : null}
      {data?.masking ? <p className="card__hint">{locale === 'bn' ? data.mask_notice.bn : data.mask_notice.en}</p> : null}
      {data && !data.masking && seller ? <p className="card__hint">{t('deal.inbox.protection')}</p> : null}
      <ol className="inbox__talk" style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 8 }}>
        {(data?.items ?? []).map((message) => (
          <Message key={message.id} message={message} busy={busy} onAct={run} onCounter={() => offer(message.id)} canCounter={terms !== null} />
        ))}
      </ol>
      {data?.smart_replies ? (
        <div style={{ display: 'grid', gap: 6, marginTop: 12 }}>
          <div>
            <button type="button" className="btn btn--sm" disabled={suggesting} onClick={() => void suggest()}>
              {suggesting ? t('growth.reply.loading') : t('growth.reply.suggest')}
            </button>
          </div>
          {replies && replies.length === 0 ? <p className="card__hint">{t('growth.reply.none')}</p> : null}
          {replies?.length ? (
            <>
              <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                {replies.map((reply) => (
                  <button key={reply} type="button" className="btn btn--sm btn--ghost" onClick={() => setBody(reply)} style={{ textAlign: 'start', whiteSpace: 'normal' }}>
                    {reply}
                  </button>
                ))}
              </div>
              <p className="card__hint">{t('growth.reply.hint')}</p>
            </>
          ) : null}
        </div>
      ) : null}
      {!seller && data ? <QuickAnswers thread={data.thread} onPick={setBody} /> : null}
      <form className="inbox__write" onSubmit={send} style={{ display: 'flex', gap: 8, marginTop: 12 }}>
        <input
          className="input"
          value={body}
          maxLength={2000}
          placeholder={t('deal.inbox.write')}
          aria-label={t('deal.inbox.write')}
          onChange={(event) => setBody(event.target.value)}
          style={{ flex: 1 }}
        />
        <button className="btn btn--primary" type="submit" disabled={busy || !body.trim()}>
          {t('deal.inbox.send')}
        </button>
      </form>
      {seller ? null : <p className="sf-soft inbox__safe">{t('ms.safe')}</p>}
      {seller || !offerForm ? offerForm : (
        <details className="sf-more">
          <summary>{t('ms.offer')}</summary>
          {offerForm}
        </details>
      )}
      {data?.sponsored_offers ? <SponsoredOfferForm threadId={threadId} busy={busy} onAct={run} /> : null}
    </Card>
  );
}

function Message({
  message,
  busy,
  onAct,
  onCounter,
  canCounter,
}: {
  message: MessageView;
  busy: boolean;
  onAct: (action: () => Promise<unknown>) => Promise<void>;
  onCounter: () => void;
  canCounter: boolean;
}) {
  const { t, locale } = useSession();
  const align = message.from === 'SYSTEM' ? 'center' : message.mine ? 'end' : 'start';
  let text: string | null = message.body;
  if (message.kind === 'SYSTEM' && (SYSTEM_MESSAGES as readonly string[]).includes(message.body ?? '')) {
    text = t(`deal.inbox.system.${message.body}` as StringKey);
  }
  if (message.kind === 'OFFER') {
    text = t('deal.inbox.offerLabel', { rate: rateLabel(message.offer_terms, locale) });
  }
  const open = message.kind === 'OFFER' && message.offer_state === 'OPEN';
  if (message.kind === 'SPONSORED' && message.sponsorship) {
    return (
      <li style={{ justifySelf: align, maxWidth: '85%' }}>
        <SponsoredCard view={message.sponsorship} busy={busy} onAct={onAct} />
      </li>
    );
  }
  return (
    <li data-side={align} style={{ justifySelf: align, maxWidth: '85%' }}>
      <div className={message.from === 'SYSTEM' ? 'card__hint' : 'chip'} style={{ whiteSpace: 'pre-wrap' }}>
        {text}
      </div>
      {message.attachment_urls.map((url) => (
        // Presigned links to images the parties sent each other.
        // eslint-disable-next-line @next/next/no-img-element
        <img key={url} src={url} alt="" style={{ maxWidth: 240, borderRadius: 8 }} />
      ))}
      {message.kind === 'OFFER' && message.offer_state && message.offer_state !== 'OPEN' ? (
        <span className="card__hint"> · {t(`deal.inbox.offerState.${message.offer_state}`)}</span>
      ) : null}
      {open && !message.mine ? (
        <div style={{ display: 'flex', gap: 6, marginTop: 4 }}>
          <button
            type="button"
            className="btn btn--primary btn--sm"
            disabled={busy}
            onClick={() => void onAct(() => api.post(`/market/messages/${message.id}/offer/accept`))}
          >
            {t('deal.inbox.acceptOffer')}
          </button>
          <button
            type="button"
            className="btn btn--sm"
            disabled={busy}
            onClick={() => void onAct(() => api.post(`/market/messages/${message.id}/offer/decline`))}
          >
            {t('deal.inbox.declineOffer')}
          </button>
          <button type="button" className="btn btn--ghost btn--sm" disabled={busy || !canCounter} onClick={onCounter}>
            {t('deal.inbox.counter')}
          </button>
        </div>
      ) : null}
    </li>
  );
}
