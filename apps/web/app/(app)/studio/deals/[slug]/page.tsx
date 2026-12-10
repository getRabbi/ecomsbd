'use client';

import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { Suspense, use, useEffect, useState, type FormEvent } from 'react';

import { DealShare } from '@/components/market/DealShare';
import { DealCard } from '@/components/market/StudioFeed';
import { PageHeader } from '@/components/shell';
import { Card, Chip, ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import { dwellBucket, eventId, feedPositionFrom, type DiscoveryPage } from '@/lib/discovery';
import { DISTRICTS } from '@/lib/market';
import { rateLabel, type ContractView, type Standing } from '@/lib/market-deals';
import type { Terms } from '@/lib/market';
import { formatPaisa } from '@/lib/money';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';
import { useShellParam } from '@/lib/use-shell-param';

interface DealView {
  id: string;
  slug: string;
  title_en: string;
  title_bn: string | null;
  description_en: string | null;
  description_bn: string | null;
  seller_name: string;
  display_price_paisa: number;
  per_delivered_paisa: number;
  commission: Terms;
  image_urls: string[];
  deal_mode: 'OPEN' | 'APPROVAL';
}

interface Kit {
  available: boolean;
  locked?: boolean;
  kit?: { captions: { lang: 'bn' | 'en'; text: string }[]; hooks: string[]; hashtags: string[]; video_script_20s: string | null };
}

/**
 * A deal as a creator sees it (V5 §5.3.3-4): commission, the seller, the
 * content kit, and the one next step — take (OPEN), apply (APPROVAL), accept
 * an invite, or share once the contract exists. `?take=1` (from the public
 * site's "Take deal") opens the confirm step at once.
 */
export default function StudioDealPage({ params }: { params: Promise<{ slug: string }> }) {
  const slug = useShellParam(use(params).slug, '/studio/deals');
  return slug ? (
    <Suspense fallback={null}>
      <Deal key={slug} slug={slug} />
    </Suspense>
  ) : null;
}

function Deal({ slug }: { slug: string }) {
  const { t, locale } = useSession();
  const router = useRouter();
  const searchParams = useSearchParams();
  const wantsTake = searchParams.get('take') === '1';
  // Where the feed served this deal (§4.3): sent with take / apply / follow.
  const where = feedPositionFrom(searchParams);
  const deal = useApi<DealView>(`/market/deals/${encodeURIComponent(slug)}`);
  const id = deal.data?.id ?? null;
  const standing = useApi<Standing>(id ? `/market/listings/${id}/me` : null);
  const kit = useApi<Kit>(id ? `/market/listings/${id}/content-kit` : null);
  const similar = useApi<DiscoveryPage>(id ? `/discovery/similar/${id}` : null);
  const [followed, setFollowed] = useState(false);
  useDwell(id, where?.surface ?? 'other');
  const [confirming, setConfirming] = useState(wantsTake);
  const [note, setNote] = useState('');
  const [done, setDone] = useState<string | null>(null);
  const [contract, setContract] = useState<ContractView | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function run(action: () => Promise<unknown>, message?: string) {
    setBusy(true);
    setError(null);
    try {
      await action();
      if (message) setDone(message);
      standing.reload();
      kit.reload();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  async function chat() {
    if (!id) return;
    await run(async () => {
      const thread = await api.post<{ id: string }>('/market/threads', { listing_id: id });
      router.push(`/studio/inbox?thread=${thread.id}`);
    });
  }

  const d = deal.data;
  const s = standing.data;
  const current = contract ?? (s?.contract && s.contract.status !== 'ENDED' ? s.contract : null);
  const title = d ? ((locale === 'bn' ? d.title_bn : null) ?? d.title_en) : '';
  const description = d ? ((locale === 'bn' ? d.description_bn : null) ?? d.description_en) : null;
  const amount = formatPaisa(d?.per_delivered_paisa ?? 0, { locale });

  return (
    <>
      <PageHeader title={title || t('deal.open')} subtitle={d ? t('deal.by', { seller: d.seller_name }) : undefined} />
      <div className="content">
        {deal.error ? <ErrorState error={deal.error} onRetry={deal.reload} /> : null}
        {error ? <ErrorState error={error} /> : null}
        {done ? <p className="card__hint">{done}</p> : null}
        {d ? (
          <Card
            title={t('deal.perDelivered', { amount })}
            hint={`${formatPaisa(d.display_price_paisa, { locale })} · ${rateLabel(d.commission)}`}
          >
            {d.image_urls[0] ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={d.image_urls[0]} alt="" style={{ maxWidth: 320, width: '100%', borderRadius: 8 }} />
            ) : null}
            {description ? <p>{description}</p> : null}
          </Card>
        ) : null}

        {s && !s.ready ? <p className="card__hint">{t('deal.notReady')}</p> : null}
        {s?.eligibility_problem ? <p className="card__hint">{t(`deal.notEligible.${s.eligibility_problem}`)}</p> : null}

        {current ? (
          <>
            <Card title={t(`deal.status.${current.status}`)}>
              <Link className="btn" href="/studio/deals">
                {t('deal.mine.title')}
              </Link>
            </Card>
            {current.status === 'ACTIVE' ? <DealShare contract={current} /> : null}
          </>
        ) : null}

        {!current && s?.invite && id ? (
          <Card title={t('deal.invite.title')} hint={s.invite.terms ? rateLabel(s.invite.terms) : undefined}>
            {s.invite.note ? <p>{s.invite.note}</p> : null}
            <div style={{ display: 'flex', gap: 8 }}>
              <button
                type="button"
                className="btn btn--primary"
                disabled={busy}
                onClick={() =>
                  void run(async () => setContract(await api.post<ContractView>(`/market/invites/${s.invite?.id}/accept`)))
                }
              >
                {t('deal.invite.accept')}
              </button>
              <button type="button" className="btn" disabled={busy} onClick={() => void run(() => api.post(`/market/invites/${s.invite?.id}/decline`))}>
                {t('deal.invite.decline')}
              </button>
            </div>
          </Card>
        ) : null}

        {!current && !s?.invite && s?.ready && !s.eligibility_problem && id && s.deal_mode === 'OPEN' ? (
          confirming ? (
            <Card title={t('deal.confirmTitle')} hint={t('deal.confirmBody', { amount })}>
              <div style={{ display: 'flex', gap: 8 }}>
                <button
                  type="button"
                  className="btn btn--primary"
                  disabled={busy}
                  onClick={() =>
                    void run(async () => setContract(await api.post<ContractView>(`/market/listings/${id}/take`, where ?? undefined)))
                  }
                >
                  {t('deal.confirm')}
                </button>
                <button type="button" className="btn" onClick={() => setConfirming(false)}>
                  {t('deal.cancel')}
                </button>
              </div>
            </Card>
          ) : (
            <button type="button" className="btn btn--primary" onClick={() => setConfirming(true)}>
              {t('deal.take')}
            </button>
          )
        ) : null}

        {!current && !s?.invite && s?.ready && !s.eligibility_problem && id && s.deal_mode === 'APPROVAL' ? (
          s.application?.state === 'PENDING' ? (
            <Card>
              <Chip label={t('deal.state.PENDING')} tone="warn" /> {t('deal.applied')}
            </Card>
          ) : (
            <Card title={t('deal.apply')}>
              <form
                onSubmit={(event: FormEvent) => {
                  event.preventDefault();
                  void run(() => api.post(`/market/listings/${id}/apply`, { note: note.trim() || null, ...(where ?? {}) }), t('deal.applied'));
                }}
                style={{ display: 'grid', gap: 8, maxWidth: 480 }}
              >
                <textarea className="input" rows={2} maxLength={500} placeholder={t('deal.applyNote')} aria-label={t('deal.applyNote')} value={note} onChange={(event) => setNote(event.target.value)} />
                <div>
                  <button className="btn btn--primary" type="submit" disabled={busy}>
                    {t('deal.apply')}
                  </button>
                </div>
              </form>
            </Card>
          )
        ) : null}

        {id && s?.ready ? (
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button type="button" className="btn btn--ghost" disabled={busy} onClick={() => void chat()}>
              {t('deal.message')}
            </button>
            <button
              type="button"
              className="btn btn--ghost"
              disabled={busy || followed}
              onClick={() => void run(async () => {
                await api.post('/market/follows', { listing_id: id });
                setFollowed(true);
              })}
            >
              {followed ? t('disc.following') : t('disc.follow')}
            </button>
          </div>
        ) : null}

        {id && s?.samples_allowed && s.ready ? <SampleForm listingId={id} state={s.sample_request?.state ?? null} onDone={() => standing.reload()} /> : null}

        {kit.data?.available && kit.data.kit ? (
          <Card title={t('mkt.wizard.kit')} hint={kit.data.locked ? t('deal.take') : undefined}>
            <ul>
              {kit.data.kit.captions.map((caption, index) => (
                <li key={`c${index}`}>{caption.text}</li>
              ))}
              {kit.data.kit.hooks.map((hook, index) => (
                <li key={`h${index}`}>{hook}</li>
              ))}
            </ul>
            <p className="card__hint">{kit.data.kit.hashtags.join(' ')}</p>
            {kit.data.kit.video_script_20s ? <p style={{ whiteSpace: 'pre-wrap' }}>{kit.data.kit.video_script_20s}</p> : null}
          </Card>
        ) : null}

        {similar.data && similar.data.items.length ? (
          <>
            <h2 className="card__title">{t('disc.similar')}</h2>
            <div className="grid2">
              {similar.data.items.map((item) => (
                <DealCard
                  key={item.id}
                  item={item}
                  where={{ surface: similar.data?.surface ?? 'similar', request_id: similar.data?.request_id ?? '', position: item.position }}
                />
              ))}
            </div>
          </>
        ) : null}
      </div>
    </>
  );
}

/** Time on the deal page, as a dwell bucket, sent when the creator leaves it (§4.3). */
function useDwell(listingId: string | null, surface: string) {
  useEffect(() => {
    if (!listingId) return undefined;
    const started = Date.now();
    return () => {
      const event = {
        type: 'dwell',
        id: eventId(),
        listing_id: listingId,
        surface,
        dwell_bucket: dwellBucket(Date.now() - started),
        platform: 'web',
      };
      void api.post('/discovery/events', { events: [event] }).catch(() => undefined);
    };
  }, [listingId, surface]);
}

function SampleForm({ listingId, state, onDone }: { listingId: string; state: string | null; onDone: () => void }) {
  const { t } = useSession();
  const [form, setForm] = useState({ name: '', phone: '', address: '', district: 'Dhaka', note: '', consent: false });
  const [error, setError] = useState<unknown>(null);
  const [sent, setSent] = useState(false);

  if (state === 'PENDING' || state === 'APPROVED' || sent) {
    return (
      <Card>
        <p>{t('deal.sample.state', { state: t(`deal.state.${(state ?? 'PENDING') as 'PENDING' | 'APPROVED'}`) })}</p>
      </Card>
    );
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    try {
      await api.post(`/market/listings/${listingId}/sample-requests`, { ...form, note: form.note || null });
      setSent(true);
      onDone();
    } catch (caught) {
      setError(caught);
    }
  }

  const field = (key: 'name' | 'phone' | 'address', label: string, max: number) => (
    <label style={{ display: 'grid', gap: 4 }}>
      <span>{label}</span>
      <input className="input" required maxLength={max} value={form[key]} onChange={(event) => setForm({ ...form, [key]: event.target.value })} />
    </label>
  );

  return (
    <Card title={t('deal.sample.title')}>
      {error ? <ErrorState error={error} /> : null}
      <form onSubmit={(event) => void submit(event)} style={{ display: 'grid', gap: 8, maxWidth: 480 }}>
        {field('name', t('deal.sample.name'), 80)}
        {field('phone', t('deal.sample.phone'), 20)}
        {field('address', t('deal.sample.address'), 300)}
        <label style={{ display: 'grid', gap: 4 }}>
          <span>{t('deal.sample.district')}</span>
          <select className="select" value={form.district} onChange={(event) => setForm({ ...form, district: event.target.value })}>
            {DISTRICTS.map((district) => (
              <option key={district} value={district}>
                {district}
              </option>
            ))}
          </select>
        </label>
        <label style={{ display: 'flex', gap: 8, alignItems: 'flex-start' }}>
          <input type="checkbox" checked={form.consent} onChange={(event) => setForm({ ...form, consent: event.target.checked })} />
          <span>{t('deal.sample.consent')}</span>
        </label>
        <div>
          <button className="btn btn--primary" type="submit" disabled={!form.consent}>
            {t('deal.sample.send')}
          </button>
        </div>
      </form>
    </Card>
  );
}
