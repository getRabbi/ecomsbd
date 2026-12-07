'use client';

import { useSearchParams, useRouter } from 'next/navigation';
import { useState, type FormEvent } from 'react';

import { SponsoredCard, SponsoredOfferForm } from '@/components/market/SponsoredCard';
import { Card, EmptyState, ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import {
  percentOffer,
  rateLabel,
  SYSTEM_MESSAGES,
  type MessagesPage,
  type MessageView,
  type ThreadView,
} from '@/lib/market-deals';
import type { StringKey } from '@/lib/i18n';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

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

  return (
    <div className="grid2">
      <Card title={t('deal.inbox.title')} padded={false}>
        {threads.error ? <ErrorState error={threads.error} onRetry={threads.reload} /> : null}
        {threads.data && items.length === 0 ? <EmptyState title={t('deal.inbox.empty')} /> : null}
        <ul style={{ listStyle: 'none', margin: 0, padding: 0 }}>
          {items.map((thread) => {
            const title = (locale === 'bn' ? thread.listing.title_bn : null) ?? thread.listing.title_en ?? thread.subject ?? '';
            const who = thread.counterpart.handle ? `@${thread.counterpart.handle}` : thread.counterpart.name ?? '';
            return (
              <li key={thread.id}>
                <button
                  type="button"
                  className={`btn btn--ghost${thread.id === selected ? ' btn--active' : ''}`}
                  style={{ width: '100%', justifyContent: 'space-between', textAlign: 'left' }}
                  onClick={() => router.replace(`${base}?thread=${thread.id}`)}
                >
                  <span>
                    <strong>{who}</strong> · {title}
                  </span>
                  {thread.unread ? <span className="chip chip--warn">{thread.unread}</span> : null}
                </button>
              </li>
            );
          })}
        </ul>
      </Card>
      {selected ? (
        <Thread key={selected} threadId={selected} onRead={threads.reload} />
      ) : (
        <Card>
          <EmptyState title={t('deal.inbox.pick')} />
        </Card>
      )}
    </div>
  );
}

function Thread({ threadId, onRead }: { threadId: string; onRead: () => void }) {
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

  function offer(replyTo?: string) {
    const terms = percentOffer(rate);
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
  return (
    <Card title={title} hint={data?.thread.counterpart.name ?? undefined}>
      {page.error ? <ErrorState error={page.error} onRetry={page.reload} /> : null}
      {error ? <ErrorState error={error} /> : null}
      {data?.masking ? <p className="card__hint">{locale === 'bn' ? data.mask_notice.bn : data.mask_notice.en}</p> : null}
      {data && !data.masking ? <p className="card__hint">{t('deal.inbox.protection')}</p> : null}
      <ol style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 8 }}>
        {(data?.items ?? []).map((message) => (
          <Message key={message.id} message={message} busy={busy} onAct={run} onCounter={() => offer(message.id)} canCounter={!!percentOffer(rate)} />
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
      <form onSubmit={send} style={{ display: 'flex', gap: 8, marginTop: 12 }}>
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
      <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
        <input
          className="input"
          inputMode="decimal"
          value={rate}
          placeholder={t('deal.inbox.offer')}
          aria-label={t('deal.inbox.offer')}
          onChange={(event) => setRate(event.target.value)}
          style={{ maxWidth: 120 }}
        />
        <button type="button" className="btn" disabled={busy || !percentOffer(rate)} onClick={() => offer()}>
          {t('deal.inbox.makeOffer')}
        </button>
      </div>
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
  const { t } = useSession();
  const align = message.from === 'SYSTEM' ? 'center' : message.mine ? 'end' : 'start';
  let text: string | null = message.body;
  if (message.kind === 'SYSTEM' && (SYSTEM_MESSAGES as readonly string[]).includes(message.body ?? '')) {
    text = t(`deal.inbox.system.${message.body}` as StringKey);
  }
  if (message.kind === 'OFFER') {
    text = t('deal.inbox.offerLabel', { rate: rateLabel(message.offer_terms) });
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
    <li style={{ justifySelf: align, maxWidth: '85%' }}>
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
