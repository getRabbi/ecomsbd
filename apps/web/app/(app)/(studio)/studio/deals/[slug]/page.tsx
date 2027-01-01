'use client';

import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { Suspense, use, useEffect, useState, type FormEvent } from 'react';

import { ContractCard } from '@/components/market/ContractCard';
import { DealVideo } from '@/components/market/DealVideo';
import { DealShare } from '@/components/market/DealShare';
import { DealCard } from '@/components/market/StudioFeed';
import { RatingBadge } from '@/components/market/TrustViews';
import { PageHeader } from '@/components/shell';
import { Card, Chip, EmptyState, ErrorState, LoadingBlock } from '@/components/ui';
import { api, ApiError } from '@/lib/api';
import { dwellBucket, eventId, feedPositionFrom, type DiscoveryPage } from '@/lib/discovery';
import { DISTRICTS } from '@/lib/market';
import { offAir, offerExtras, rateLabel, type ContractView, type Standing } from '@/lib/market-deals';
import type { Terms } from '@/lib/market';
import type { StringKey } from '@/lib/i18n';
import { buyerPricePaisa, earnFromTerms, followersLabel, toBnDigits } from '@/lib/listings';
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
  video_url?: string | null;
  deal_mode: 'OPEN' | 'APPROVAL';
  badges?: string[];
  creators_earning_band?: string | null;
  /** L9 (Q-1 item 6): the shop's review average, from the first review. */
  seller_rating?: { rating?: string | null; rating_avg?: string | null; reviews: number } | null;
}

/** Who pressed "Take this deal" elsewhere lands on the step that is left, not on the photo. */
function bringUp(node: HTMLElement | null) {
  node?.scrollIntoView({ block: 'center' });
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
  const [perWeek, setPerWeek] = useState(5);
  const [photo, setPhoto] = useState(0);
  const [askingSample, setAskingSample] = useState(false);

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
  // L9: what the creator earns per delivered order, from the terms (rate of the discounted price).
  const terms = s?.terms ?? (d?.commission as Terms | undefined) ?? null;
  const earnPaisa = d ? (terms && terms.basis ? earnFromTerms(terms, d.display_price_paisa) : d.per_delivered_paisa) : 0;
  const amount = formatPaisa(earnPaisa, { locale });
  const discountPct = Number(terms?.customer_discount_bps ?? 0) / 100;
  const buyerPrice = d ? buyerPricePaisa(d.display_price_paisa, discountPct) : 0;
  const ratePct = Number(terms?.rate_bps ?? 0) / 100;
  const n = (value: number | string) => (locale === 'bn' ? toBnDigits(String(value)) : String(value));
  const monthly = formatPaisa(earnPaisa * perWeek * 4, { locale });
  const canAct = Boolean(id && s?.ready && !s.eligibility_problem && !current && !s.invite);
  const qualify = s?.qualify ?? [];
  const brief = s?.brief ?? null;
  const orderLine = s?.destination === 'WEBSITE' ? 'ld.orderWebsite' : s?.destination === 'FORM' || !s?.destination ? 'ld.orderForm' : 'ld.orderChat';

  function needText(check: (typeof qualify)[number]): string {
    const list = (v: unknown) => (Array.isArray(v) ? v.map((x) => String(x).replace(/-/g, ' ').toLowerCase()).join(', ') : String(v));
    if (check.key === 'min_followers') {
      return t('ld.q.min_followers', { need: n(followersLabel(Number(check.need))), have: n(followersLabel(Number(check.have))) });
    }
    if (check.key === 'min_level') return t('ld.q.min_level', { need: n(Number(check.need)), have: n(Number(check.have)) });
    return t(`ld.q.${check.key}` as StringKey, { need: list(check.need) });
  }

  return (
    <>
      <PageHeader title={title || t('deal.open')} subtitle={d ? t('deal.by', { seller: d.seller_name }) : undefined} />
      <div className="content dc">
        {deal.error instanceof ApiError && deal.error.status === 404 ? (
          <Card>
            <EmptyState
              title={t('ld.gone')}
              hint={t('ld.goneBody')}
              action={
                <Link className="btn btn--primary" href="/studio/opportunities">
                  {t('ld.goneCta')}
                </Link>
              }
            />
          </Card>
        ) : deal.error ? (
          <ErrorState error={deal.error} onRetry={deal.reload} />
        ) : null}
        {deal.loading ? (
          <Card>
            <LoadingBlock rows={6} columns={2} />
          </Card>
        ) : null}
        {error ? <ErrorState error={error} /> : null}
        {done ? <p className="notice notice--good">{done}</p> : null}
        {d ? (
          <div className="dc__grid">
            <div className="dc__main">
              {d.image_urls.length || d.video_url ? (
                <div className="dc__gallery">
                  {d.video_url ? (
                    <DealVideo src={d.video_url} poster={d.image_urls[0]} className="dc__video" label={title} />
                  ) : null}
                  {/* Presigned storage links; no image optimiser on this plan. */}
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  {d.image_urls.length ? <img className="dc__photo" src={d.image_urls[photo] ?? d.image_urls[0]} alt="" /> : null}
                  {d.image_urls.length > 1 ? (
                    <div className="dc__thumbs">
                      {d.image_urls.map((url, index) => (
                        <button key={url} type="button" className="dc__thumb" aria-pressed={index === photo} aria-label={`${index + 1}`} onClick={() => setPhoto(index)}>
                          {/* eslint-disable-next-line @next/next/no-img-element */}
                          <img src={url} alt="" loading="lazy" />
                        </button>
                      ))}
                    </div>
                  ) : null}
                </div>
              ) : null}
              <Card>
                <p className="dc__trust" data-testid="deal-trust">
                  <span>{t('ld.verifiedShop')}</span>
                  {d.seller_rating ? (
                    <span data-testid="deal-rating">
                      · <RatingBadge rating_avg={d.seller_rating.rating_avg ?? d.seller_rating.rating} reviews={d.seller_rating.reviews} />
                    </span>
                  ) : null}
                  {(d.badges ?? []).map((badge) => (
                    <span key={badge}>· {t(`trust.badge.${badge}` as StringKey)}</span>
                  ))}
                  {d.creators_earning_band ? <span>· {t('ld.cardCreators', { band: d.creators_earning_band })}</span> : null}
                </p>
                <p className="card__hint">
                  {formatPaisa(d.display_price_paisa, { locale })} · {t(orderLine as StringKey)}
                </p>
                {description ? <p>{description}</p> : null}
              </Card>
              {brief && (brief.points?.length || brief.do || brief.dont || brief.hashtags?.length) ? (
                <Card title={t('ld.briefTitle')}>
                  {brief.points?.length ? (
                    <ol className="dc__points">
                      {brief.points.map((point, index) => (
                        <li key={index}>{point}</li>
                      ))}
                    </ol>
                  ) : null}
                  {brief.do ? (
                    <p>
                      <b>✓ {t('ld.do')}:</b> {brief.do}
                    </p>
                  ) : null}
                  {brief.dont ? (
                    <p>
                      <b>✗ {t('ld.dont')}:</b> {brief.dont}
                    </p>
                  ) : null}
                  {brief.hashtags?.length ? <p className="card__hint">{t('ld.tags', { tags: brief.hashtags.join(' ') })}</p> : null}
                </Card>
              ) : null}
            </div>

            <aside className="dc__side">
              <Card>
                <div className="dc__earn" data-testid="deal-earn">
                  <span className="card__hint">{t('ld.youEarn')}</span>
                  <b>~{amount}</b>
                  <span className="card__hint">{t('ld.perDelivered')}</span>
                </div>
                <ul className="dc__terms">
                  <li>
                    {terms?.basis === 'FIXED'
                      ? t('ld.lineFixed', { amount })
                      : discountPct > 0
                        ? t('ld.linePct', { rate: n(ratePct), price: formatPaisa(buyerPrice, { locale }), pct: n(discountPct) })
                        : t('ld.linePctFull', { rate: n(ratePct), price: formatPaisa(d.display_price_paisa, { locale }) })}
                  </li>
                  <li>{t('ld.lineDelivered')}</li>
                  <li>{t('ld.lineHold', { days: n(s?.hold_days ?? 10) })}</li>
                </ul>
                <div className="dc__calc">
                  <label className="lw__label">
                    <span>
                      {t('ld.calcIf')} {t('ld.calcWeek', { n: n(perWeek) })}
                    </span>
                    <input type="range" min={1} max={30} value={perWeek} onChange={(event) => setPerWeek(Number(event.target.value))} />
                  </label>
                  <p>
                    → {t('ld.calcMonth', { amount: monthly })} <Chip label={t('ld.estimateMark')} />
                  </p>
                </div>
              </Card>

              {s ? (
                <Card title={qualify.every((check) => check.ok) && !s.eligibility_problem ? `${t('ld.qualify')} ✓` : t('ld.qualifyNot')}>
                  <ul className="dc__qualify" data-testid="deal-qualify">
                    {qualify.length === 0 && !s.eligibility_problem ? <li>✓ {t('ld.q.none')}</li> : null}
                    {qualify.map((check) => (
                      <li key={check.key} className={check.ok ? 'dc__ok' : 'dc__no'}>
                        {check.ok ? '✓' : '✗'} {needText(check)}
                      </li>
                    ))}
                    {s.eligibility_problem ? <li className="dc__no">✗ {t(`deal.notEligible.${s.eligibility_problem}`)}</li> : null}
                  </ul>
                  {!s.ready ? <p className="card__hint">{t('deal.notReady')}</p> : null}
                </Card>
              ) : null}

              {current ? (
                <>
                  {offAir(current) ? null : <p className="notice notice--good">{t('ld.in')}</p>}
                  {current.status === 'ACTIVE' && !offAir(current) ? <DealShare contract={current} /> : null}
                  {/* Change the code once, add your post (ContractCard, creator side). */}
                  <ContractCard contract={current} side="CREATOR" onChanged={() => standing.reload()} />
                </>
              ) : null}

              {!current && s?.invite && id ? (
                <Card title={t('deal.invite.title')} hint={s.invite.terms ? rateLabel(s.invite.terms, locale) : undefined}>
                  {offerExtras(s.invite.terms, t, locale).length ? <p className="card__hint">{offerExtras(s.invite.terms, t, locale).join(' · ')}</p> : null}
                  {s.invite.note ? <p>{s.invite.note}</p> : null}
                  {s.invite.deal_full ? <p className="notice" data-testid="invite-full">{t('deal.invite.full')}</p> : null}
                  <div className="toolbar">
                    {s.invite.deal_full ? null : (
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
                    )}
                    <button type="button" className="btn" disabled={busy} onClick={() => void run(() => api.post(`/market/invites/${s.invite?.id}/decline`))}>
                      {t(s.invite.deal_full ? 'deal.invite.dismiss' : 'deal.invite.decline')}
                    </button>
                  </div>
                </Card>
              ) : null}

              {canAct && s?.deal_mode === 'OPEN' ? (
                <Card>
                  {confirming ? (
                    <>
                      <p>{t('deal.confirmBody', { amount })}</p>
                      <div className="toolbar">
                        <button
                          type="button"
                          className="btn btn--primary"
                          data-testid="deal-take"
                          disabled={busy || qualify.some((check) => !check.ok)}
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
                    </>
                  ) : (
                    <button
                      type="button"
                      className="btn btn--primary dc__cta"
                      disabled={qualify.some((check) => !check.ok)}
                      onClick={() => setConfirming(true)}
                    >
                      {t('ld.take')}
                    </button>
                  )}
                  <p className="card__hint" ref={wantsTake ? bringUp : undefined}>{t('ld.openNote')}</p>
                </Card>
              ) : null}

              {canAct && s?.deal_mode === 'APPROVAL' ? (
                s.application?.state === 'PENDING' ? (
                  <Card>
                    <Chip label={t('deal.state.PENDING')} tone="warn" /> {t('deal.applied')}
                  </Card>
                ) : (
                  <Card title={t('ld.apply')}>
                    <form
                      onSubmit={(event: FormEvent) => {
                        event.preventDefault();
                        void run(() => api.post(`/market/listings/${id}/apply`, { note: note.trim() || null, ...(where ?? {}) }), t('deal.applied'));
                      }}
                      className="stack"
                    >
                      <textarea className="input" rows={3} maxLength={500} placeholder={t('ld.pitch')} aria-label={t('ld.pitch')} value={note} onChange={(event) => setNote(event.target.value)} />
                      <button className="btn btn--primary dc__cta" type="submit" disabled={busy || qualify.some((check) => !check.ok)}>
                        {t('deal.apply')}
                      </button>
                    </form>
                    <p className="card__hint" ref={wantsTake ? bringUp : undefined}>{t('ld.approvalNote')}</p>
                  </Card>
                )
              ) : null}

              {id && s?.samples_allowed && s.ready ? (
                askingSample || s.sample_request ? (
                  <SampleForm listingId={id} state={s.sample_request?.state ?? null} onDone={() => standing.reload()} />
                ) : (
                  <button type="button" className="btn dc__cta" onClick={() => setAskingSample(true)}>
                    {t('ld.sample')}
                  </button>
                )
              ) : null}

              {id && s?.ready ? (
                <div className="toolbar">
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
            </aside>
          </div>
        ) : null}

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
