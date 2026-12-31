'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { Fragment, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';

import { DealFee } from '@/components/fees/FeeBreakdown';
import { DealVideo } from '@/components/market/DealVideo';
import { JoinTerms } from '@/components/market/JoinTerms';
import { EarlyAccess } from '@/components/network/EarlyAccess';
import { VerificationCard } from '@/components/network/Verification';
import { ErrorState } from '@/components/ui';
import { api, upload, type Page } from '@/lib/api';
import { inDigits } from '@/lib/digits';
import { featureOpen, featureState } from '@/lib/features';
import { feesCopy } from '@/lib/fees';
import type { StringKey } from '@/lib/i18n';
import { shrinkPhoto } from '@/lib/photo';
import { LISTING_VIDEO, sendVideo, videoProblem, VideoUploadError, type VideoProblem } from '@/lib/video';
import {
  DESTINATIONS,
  EXAMPLE_MONTHLY_SALES,
  PLATFORMS,
  STEP_COUNT,
  buyerPricePaisa,
  draftFromListing,
  draftKey,
  earnPerOrderPaisa,
  effectLines,
  emptyDraft,
  firstProblem,
  httpsUrlOk,
  keptParts,
  listingPatch,
  pctText,
  readDraft,
  resumeEdit,
  stepProblem,
  takaToPaisa,
  termsChanged,
  termsFields,
  termsPayload,
  type DraftProblem,
  type ListingDraft,
  type TermsEffect,
} from '@/lib/listings';
import type { ListingView, MarketSettings } from '@/lib/market';
import { formatPaisa } from '@/lib/money';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import { useApi, useDebounced } from '@/lib/useApi';

interface ProductHit {
  id: string;
  name: string;
  default_selling_price_paisa: number;
}

interface Category {
  slug: string;
  name_en: string;
  name_bn: string;
}

type SavedListing = ListingView & Record<string, unknown>;

/** The field each problem is about, by its `data-field` (QA-07). */
const PROBLEM_FIELD: Partial<Record<StringKey, string>> = {
  'ls.err.goal': 'goal',
  'ls.err.product': 'product',
  'ls.err.noPrice': 'product',
  'ls.err.name': 'name',
  'ls.err.price': 'price',
  'ls.err.category': 'category',
  'ls.err.rate': 'rate',
  'ls.err.fixed': 'rate',
  'ls.err.tiers': 'tiers',
  'ls.err.url': 'url',
  'ls.video.err.upload': 'video',
};
const PROBLEM_ID = 'listing-problem';

const STEP_KEYS: StringKey[] = ['ls.step1', 'ls.step2', 'ls.step3', 'ls.step4', 'ls.step5', 'ls.step6', 'ls.step7'];
/**
 * L1–L7, L11 (`ListingNew.dc.html`): "Post a listing" in seven steps, one
 * screen each, with "What creators see" and "Your cost, clearly" beside it.
 * The draft autosaves on this device. Publishing: the product (new: B1, one
 * transaction with its photos), then the creators/destination/brief PATCH,
 * the terms and publish. An unverified shop (deals not OPEN, D7) never calls
 * the market API: its draft stays saved here and the verification card shows.
 * `editId` edits a saved listing (terms stay versioned, L11).
 */
export function ListingWizard({ editId }: { editId: string | null }) {
  const { t, locale } = useSession();
  const { me } = useShop();
  const router = useRouter();
  const verified = featureOpen(me, 'deals');
  const key = draftKey(me?.tenant_id, editId);
  const [d, setD] = useState<ListingDraft>(emptyDraft);
  const [loaded, setLoaded] = useState(false);
  const [photos, setPhotos] = useState<File[]>([]);
  const [video, setVideo] = useState<File | null>(null);
  /** The listing's saved video, when it has one. */
  const [savedVideo, setSavedVideo] = useState<string | null>(null);
  const [dropVideo, setDropVideo] = useState(false);
  const [sending, setSending] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [problem, setProblem] = useState<DraftProblem | null>(null);
  const main = useRef<HTMLElement>(null);
  const [done, setDone] = useState<'published' | 'held' | 'draft' | 'updated' | null>(null);
  const [joining, setJoining] = useState(false);
  const original = useRef<SavedListing | null>(null);
  // Q-1: a brand-new draft starts from the shop's Deal defaults once they load.
  const fresh = useRef(false);
  const market = useApi<MarketSettings>(verified ? '/market/settings' : null);
  const edit = useApi<SavedListing>(editId && verified ? `/market/listings/${editId}` : null);

  // Restore: a saved listing being edited, else this device's draft.
  useEffect(() => {
    if (!me || loaded) return;
    if (editId && verified) {
      if (!edit.data) return;
      original.current = edit.data;
      // eslint-disable-next-line react-hooks/set-state-in-effect -- the saved draft lives in this browser's storage
      setD(settled(resumeEdit(window.localStorage.getItem(key), edit.data)));
      setSavedVideo(edit.data.video_url ?? null);
    } else {
      const saved = readDraft(window.localStorage.getItem(key));
      fresh.current = saved === null;
      setD(settled(saved ?? emptyDraft()));
    }
    setLoaded(true);
  }, [me, edit.data, editId, key, loaded, verified]);

  useEffect(() => {
    const defaults = market.data;
    if (!loaded || !fresh.current || !defaults) return;
    fresh.current = false;
    const terms = defaults.default_terms;
    setD((prev) => ({
      ...prev,
      join: defaults.default_deal_mode === 'APPROVAL' ? 'APPROVAL' : 'OPEN',
      ...(terms?.basis ? termsFields(terms) : {}),
    }));
  }, [loaded, market.data]);

  // Autosave (L-2): every change, on this device.
  useEffect(() => {
    if (!loaded) return;
    window.localStorage.setItem(key, JSON.stringify(d));
  }, [d, key, loaded]);

  const set = (patch: Partial<ListingDraft>) => {
    setProblem(null);
    setD((prev) => ({ ...prev, ...patch }));
  };
  /** Show a step, and what is missing on it. The two change together, so neither clears the other. */
  const show = (step: number, issue: DraftProblem | null = null) => {
    setProblem(issue);
    setD((prev) => ({ ...prev, step: Math.min(STEP_COUNT, Math.max(1, step)) }));
  };
  /** Back is always free. Forward, from Next or the step list, stops at the first gap (QA-07). */
  const go = (step: number) => {
    const issue = step > d.step ? firstProblem(d, step - 1) : null;
    show(issue ? issue.step : step, issue);
  };

  // The first wrong field takes the focus; the message under the step says why.
  useEffect(() => {
    const field = problem ? PROBLEM_FIELD[problem.key] : undefined;
    if (field) main.current?.querySelector<HTMLElement>(`[data-field="${field}"]`)?.focus();
  }, [problem]);
  const wrong = problem ? PROBLEM_FIELD[problem.key] : undefined;

  const pricePaisa = d.productMode === 'new' && !d.listingId ? takaToPaisa(d.newPrice) : d.productPricePaisa;
  const earn = earnPerOrderPaisa(d, pricePaisa);
  const buyer = buyerPricePaisa(pricePaisa, d.discountPct);
  const money = (paisa: number) => formatPaisa(paisa, { locale });
  const pct = (value: number) => inDigits(pctText(value), locale);
  const live = original.current && original.current.status !== 'DRAFT' && original.current.status !== 'REJECTED';
  // QA-04: what this edit does to creators is the server's answer, by the rule that saving applies.
  const effect = useTermsEffect(live && !stepProblem(d, 3) ? d.listingId : null, termsPayload(d));
  const effectNote = live ? <EffectNote effect={effect} /> : null;
  const kept = keptParts(d.baseTerms);

  async function finish() {
    const issue = firstProblem(d);
    if (issue) {
      show(issue.step, issue);
      return;
    }
    if (!verified) {
      // R3 + D7: no market call before verification; the draft is kept here.
      setDone('draft');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      let draft = d;
      let id = d.listingId;
      if (!id) {
        let created: SavedListing;
        if (d.productMode === 'new') {
          const form = new FormData();
          form.set(
            'data',
            JSON.stringify({
              name: d.newName.trim(),
              price_paisa: takaToPaisa(d.newPrice),
              category: d.newCategory,
              description_en: d.newDescEn.trim() || null,
              description_bn: d.newDescBn.trim() || null,
              stock_tracking_enabled: d.newStock,
            }),
          );
          for (const photo of photos) form.append('images', photo);
          created = await upload<SavedListing>('/market/listings/with-product', form);
        } else {
          created = await api.post<SavedListing>('/market/listings/from-product', { product_id: d.productId });
        }
        id = created.id;
        // The terms it was made with keep what this wizard does not show (QA-03).
        const known = {
          listingId: id,
          productPricePaisa: created.display_price_paisa,
          productName: created.title_en,
          baseTerms: created.terms,
        };
        draft = { ...d, ...known };
        set(known);
      }
      /** What the server saved is what the next edit starts from (QA-03). */
      const saved = (view: SavedListing) => {
        const { origin, baseTerms } = draftFromListing(view);
        draft = { ...draft, baseTerms, origin: draft.origin && origin };
        set({ baseTerms: draft.baseTerms, origin: draft.origin });
      };
      const patch = listingPatch(draft);
      if (Object.keys(patch).length) saved(await api.patch<SavedListing>(`/market/listings/${id}`, patch));
      if (termsChanged(draft)) saved(await api.put<SavedListing>(`/market/listings/${id}/terms`, termsPayload(draft)));
      if (video) {
        setSending(0);
        const out = await sendVideo<SavedListing>(`/market/listings/${id}/video`, video, setSending);
        setSavedVideo(out.video_url ?? null);
        setVideo(null);
      } else if (dropVideo) {
        await api.delete(`/market/listings/${id}/video`);
        setSavedVideo(null);
      }
      setDropVideo(false);
      if (live) {
        window.localStorage.removeItem(key);
        setDone('updated');
        return;
      }
      if (market.data && !market.data.joined) {
        setJoining(true);
        return;
      }
      await publish(id);
    } catch (caught) {
      if (caught instanceof VideoUploadError) {
        show(2, { step: 2, key: 'ls.video.err.upload' });
      } else setError(caught);
    } finally {
      setBusy(false);
      setSending(null);
    }
  }

  async function publish(id: string) {
    const out = await api.post<SavedListing>(`/market/listings/${id}/publish`);
    window.localStorage.removeItem(key);
    setDone(out.status === 'ACTIVE' ? 'published' : 'held');
    router.replace(`/creators/deals/${id}`);
  }

  if (!me || (editId && verified && !loaded && !edit.error)) return null;
  const goal = featureState(me, 'campaigns');

  return (
    <div className="lw">
      <div className="lw__bar">
        <span className="lw__saved" aria-live="polite">
          {loaded ? t(verified ? 'ls.saved' : 'ls.savedLocal') : null}
        </span>
        <Link className="btn btn--sm" href="/creators/work?tab=products">
          {t('ls.saveExit')}
        </Link>
      </div>
      <div className="lw__grid">
        <nav className="lw__steps" aria-label={t('ls.title')}>
          {STEP_KEYS.map((label, i) => {
            const n = i + 1;
            return (
              <button
                key={label}
                type="button"
                className="lw__step"
                aria-current={n === d.step ? 'step' : undefined}
                onClick={() => go(n)}
              >
                <span className={`lw__dot${n === d.step ? ' lw__dot--on' : isDone(d, n) ? ' lw__dot--done' : ''}`}>
                  {isDone(d, n) ? '✓' : inDigits(n, locale)}
                </span>
                {t(label)}
              </button>
            );
          })}
        </nav>
        <main className="lw__main card" ref={main}>
          {edit.error ? <ErrorState error={edit.error} onRetry={edit.reload} /> : null}
          {d.step === 1 ? (
            <Step title="ls.s1.title" sub="ls.s1.sub">
              <Option field="goal" on={d.goal === 'sell'} onClick={() => set({ goal: 'sell' })} title="ls.s1.sell" tag="ls.live" body="ls.s1.sellBody" />
              <Option on={d.goal === 'content'} onClick={() => set({ goal: 'content' })} title="ls.s1.content" tag={goal === 'OPEN' ? 'ls.live' : 'ls.early'} body="ls.s1.contentBody" />
              {d.goal === 'content' ? (
                goal === 'OPEN' ? (
                  <div className="notice notice--good" role="status">
                    {t('ls.s1.contentOpen')}{' '}
                    <Link href="/creators/campaigns/new">{t('ls.s1.contentGo')}</Link>
                  </div>
                ) : (
                  <EarlyAccess feature="campaigns" title="ls.s1.content" />
                )
              ) : null}
            </Step>
          ) : null}
          {d.step === 2 ? (
            <>
              <ProductStep d={d} set={set} photos={photos} setPhotos={setPhotos} verified={verified} locked={Boolean(d.listingId)} wrong={wrong} />
              {verified ? (
                <VideoField
                  file={video}
                  saved={dropVideo ? null : savedVideo}
                  onPick={(file) => {
                    set({});
                    setVideo(file);
                  }}
                  onRemove={() => {
                    set({});
                    if (video) setVideo(null);
                    else setDropVideo(true);
                  }}
                />
              ) : null}
            </>
          ) : null}
          {d.step === 3 ? (
            <Step title="ls.s3.title" sub="ls.s3.sub">
              <div className="seg" role="group" aria-label={t('ls.s3.title')}>
                <button type="button" aria-pressed={d.basis === 'PERCENT'} onClick={() => set({ basis: 'PERCENT' })}>
                  {t('ls.s3.pct')}
                </button>
                <button type="button" aria-pressed={d.basis === 'FIXED'} onClick={() => set({ basis: 'FIXED' })}>
                  {t('ls.s3.fixed')}
                </button>
              </div>
              <div className="lw__pair">
                <Stepper
                  label={d.basis === 'PERCENT' ? 'ls.s3.rate' : 'ls.s3.taka'}
                  value={d.basis === 'PERCENT' ? `${pct(d.ratePct)}%` : money(Math.round(d.fixedTaka * 100))}
                  field="rate"
                  wrong={wrong === 'rate'}
                  down={() => (d.basis === 'PERCENT' ? set({ ratePct: Math.max(5, d.ratePct - 1) }) : set({ fixedTaka: Math.max(30, d.fixedTaka - 10) }))}
                  up={() => (d.basis === 'PERCENT' ? set({ ratePct: Math.min(50, d.ratePct + 1) }) : set({ fixedTaka: d.fixedTaka + 10 }))}
                />
                <Stepper
                  label="ls.s3.discount"
                  hint="ls.s3.discountHint"
                  value={`${pct(d.discountPct)}%`}
                  down={() => set({ discountPct: Math.max(0, d.discountPct - 5) })}
                  up={() => set({ discountPct: Math.min(30, d.discountPct + 5) })}
                />
              </div>
              <Option on={d.samples} onClick={() => set({ samples: !d.samples })} title="ls.s3.samples" body="ls.s3.samplesBody" toggle />
              <details className="lw__more" open={wrong === 'tiers' || undefined}>
                <summary>{t('ls.s3.more')}</summary>
                <p className="card__hint">{t('ls.s3.moreBody')}</p>
                <div className="lw__fields">
                  <Num label="ls.s3.bonus" decimals value={d.bonusTaka} onChange={(v) => set({ bonusTaka: v })} />
                  {d.basis === 'PERCENT' ? (
                    <>
                      <Num label="ls.s3.tierAfter" field="tiers" wrong={wrong === 'tiers'} value={d.tierAfter} onChange={(v) => set({ tierAfter: v })} />
                      <Num label="ls.s3.tierPct" decimals value={d.tierPct} onChange={(v) => set({ tierPct: v })} />
                      {d.moreTiers.map((tier, i) => {
                        const change = (patch: Partial<typeof tier>) =>
                          set({ moreTiers: d.moreTiers.map((row, j) => (j === i ? { ...row, ...patch } : row)) });
                        return (
                          <Fragment key={i}>
                            <Num label="ls.s3.nextTier" value={tier.after} onChange={(v) => change({ after: v })} />
                            <Num label="ls.s3.tierPct" decimals value={tier.pct} onChange={(v) => change({ pct: v })} />
                          </Fragment>
                        );
                      })}
                    </>
                  ) : null}
                  <Num label="ls.s3.cap" decimals value={d.capTaka} onChange={(v) => set({ capTaka: v })} />
                </div>
              </details>
              {kept.length ? (
                <p className="card__hint" data-testid="listing-kept">
                  {t('ls.s3.kept', { what: kept.map((part) => t(`ls.part.${part}`)).join(', ') })}
                </p>
              ) : null}
              {effectNote}
            </Step>
          ) : null}
          {d.step === 4 ? <CreatorsStep d={d} set={set} /> : null}
          {d.step === 5 ? (
            <Step title="ls.s5.title" sub="ls.s5.sub">
              {DESTINATIONS.map((dest) => (
                <Option
                  key={dest}
                  on={d.destination === dest}
                  onClick={() => set({ destination: dest })}
                  title={`ls.dest.${dest}` as StringKey}
                  tag={dest === 'FORM' ? 'ls.recommended' : undefined}
                  body={`ls.dest.${dest}.body` as StringKey}
                />
              ))}
              {d.destination === 'WEBSITE' ? (
                <label className="lw__label">
                  <span>{t('ls.s5.url')}</span>
                  <input
                    className="input"
                    type="url"
                    inputMode="url"
                    value={d.destinationUrl}
                    placeholder="https://"
                    data-field="url"
                    aria-invalid={d.destinationUrl || wrong === 'url' ? !httpsUrlOk(d.destinationUrl) : undefined}
                    aria-describedby={wrong === 'url' ? PROBLEM_ID : undefined}
                    onChange={(e) => set({ destinationUrl: e.target.value })}
                  />
                  <small className="card__hint">{t('ls.s5.urlHint')}</small>
                </label>
              ) : null}
            </Step>
          ) : null}
          {d.step === 6 ? (
            <Step title="ls.s6.title" sub="ls.s6.sub">
              <fieldset className="lw__fieldset">
                <legend>{t('ls.s6.points')}</legend>
                {d.points.map((point, i) => (
                  <input
                    key={i}
                    className="input"
                    value={point}
                    maxLength={200}
                    aria-label={t('ls.s6.point', { n: i + 1 })}
                    placeholder={t('ls.s6.point', { n: i + 1 })}
                    onChange={(e) => {
                      const next = [...d.points] as ListingDraft['points'];
                      next[i] = e.target.value;
                      set({ points: next });
                    }}
                  />
                ))}
              </fieldset>
              <div className="lw__pair">
                <label className="lw__label">
                  <span>{t('ls.s6.do')}</span>
                  <textarea rows={3} maxLength={500} value={d.doText} onChange={(e) => set({ doText: e.target.value })} />
                </label>
                <label className="lw__label">
                  <span>{t('ls.s6.dont')}</span>
                  <textarea rows={3} maxLength={500} value={d.dontText} onChange={(e) => set({ dontText: e.target.value })} />
                </label>
              </div>
              <label className="lw__label">
                <span>{t('ls.s6.tags')}</span>
                <input className="input" value={d.hashtags} placeholder="#EidKurti" onChange={(e) => set({ hashtags: e.target.value })} />
              </label>
              <p className="card__hint">{t('ls.s6.langHint')}</p>
            </Step>
          ) : null}
          {d.step === 7 ? (
            <Step title="ls.s7.title" sub="ls.s7.sub">
              <dl className="lw__summary">
                {[
                  ['ls.s7.listing', t('ls.s7.sellThrough'), 1],
                  ['ls.s7.product', `${d.productMode === 'new' && !d.listingId ? d.newName : d.productName} · ${money(pricePaisa)}`, 2],
                  [
                    'ls.s7.earn',
                    (d.basis === 'PERCENT' ? t('ls.s7.pctOf', { rate: pct(d.ratePct) }) : t('ls.s7.perOrder', { amount: money(Math.round(d.fixedTaka * 100)) })) +
                      t('ls.s7.about', { amount: money(earn) }),
                    3,
                  ],
                  ['ls.s7.discount', d.discountPct ? t('ls.s7.discountLine', { pct: pct(d.discountPct) }) : t('ls.s7.none'), 3],
                  ['ls.s7.join', t(d.join === 'OPEN' ? 'ls.s4.open' : 'ls.s4.approve'), 4],
                  ['ls.s7.order', t(`ls.dest.${d.destination}` as StringKey), 5],
                  [
                    'ls.s7.brief',
                    d.points.some((p) => p.trim()) ? t('ls.s7.briefSome', { n: d.points.filter((p) => p.trim()).length }) : t('ls.s7.briefNone'),
                    6,
                  ],
                ].map(([label, value, step]) => (
                  <div key={label as string} className="lw__row">
                    <dt>{t(label as StringKey)}</dt>
                    <dd>{value as string}</dd>
                    <button type="button" className="btn btn--ghost btn--sm" onClick={() => go(step as number)}>
                      {t('ls.edit')}
                    </button>
                  </div>
                ))}
              </dl>
              {effectNote}
              {verified ? (
                <div className="notice notice--good" role="status">
                  {t('ls.s7.verified')}
                </div>
              ) : (
                <>
                  <div className="notice notice--warn" role="status">
                    <b>{t('ls.s7.draftOnly')}</b>
                  </div>
                  <VerificationCard />
                </>
              )}
            </Step>
          ) : null}
          {sending !== null ? (
            <p className="notice" role="status" data-testid="video-progress">
              {sending < 100 ? t('ls.video.sending', { n: sending }) : t('ls.video.checking')}{' '}
              <progress max={100} value={sending} />
            </p>
          ) : null}
          {problem ? (
            <div className="notice notice--warn" role="alert" id={PROBLEM_ID} data-testid="listing-problem">
              {t(problem.key)}
            </div>
          ) : null}
          {error ? <ErrorState error={error} /> : null}
          {done === 'draft' ? (
            <div className="notice notice--good" role="status">
              {t('ls.savedLocal')}
            </div>
          ) : null}
          {done === 'updated' ? <div className="notice notice--good">{t('ls.updated')}</div> : null}
          {done === 'held' ? <div className="notice">{t('ls.held')}</div> : null}
          {done === 'published' ? <div className="notice notice--good">{t('ls.published')}</div> : null}
          <div className="lw__nav">
            {d.step > 1 ? (
              <button type="button" className="btn" onClick={() => go(d.step - 1)}>
                {t('ls.back')}
              </button>
            ) : null}
            <button
              type="button"
              className="btn btn--primary"
              disabled={busy || (d.step === 1 && d.goal !== 'sell')}
              data-testid="listing-next"
              onClick={() => (d.step < STEP_COUNT ? go(d.step + 1) : void finish())}
            >
              {d.step < STEP_COUNT ? t('ls.next') : live ? t('ls.saveChanges') : verified ? t('ls.publish') : t('ls.saveDraft')}
            </button>
          </div>
          {joining && market.data && d.listingId ? (
            <JoinTerms
              settings={market.data}
              onClose={() => setJoining(false)}
              onJoined={() => {
                setJoining(false);
                market.reload();
                void publish(d.listingId as string).catch(setError);
              }}
            />
          ) : null}
        </main>
        <aside className="lw__side">
          <div className="lw__sideLabel">{t('ls.side.title')}</div>
          <article className="card lw__preview">
            <span className="chip chip--neutral">{t(d.join === 'OPEN' ? 'ls.side.openChip' : 'ls.side.applyChip')}</span>
            <b className="lw__pname">{(d.productMode === 'new' && !d.listingId ? d.newName : d.productName) || '—'}</b>
            <div className="card__hint">{t(verified ? 'ls.side.verifiedShop' : 'ls.side.yourShop')}</div>
            {pricePaisa > 0 ? (
              <>
                <div className="lw__earn">
                  <b>{t('ls.side.earn', { amount: money(earn) })}</b>
                  <div className="card__hint">
                    {d.basis === 'PERCENT' ? t('ls.side.earnPct', { rate: pct(d.ratePct), price: money(buyer) }) : t('ls.side.earnFixed')}
                  </div>
                </div>
                <div>{d.discountPct ? t('ls.side.buyer', { price: money(buyer), pct: pct(d.discountPct) }) : t('ls.side.buyerFull')}</div>
                {d.samples ? <div className="chip chip--good">{t('ls.side.sample')}</div> : null}
              </>
            ) : (
              <div className="card__hint">{t('ls.side.noPrice')}</div>
            )}
          </article>
          {pricePaisa > 0 ? (
            <div className="lw__cost">
              <b>{t('ls.side.cost')}</b>
              <p>
                {t('ls.side.costBody', {
                  n: EXAMPLE_MONTHLY_SALES,
                  cost: money(earn * EXAMPLE_MONTHLY_SALES),
                  sales: money(buyer * EXAMPLE_MONTHLY_SALES),
                })}
              </p>
              <DealFee type="COMMISSION" amountPaisa={earn} note={feesCopy[locale].perOrder} />
            </div>
          ) : null}
        </aside>
      </div>
    </div>
  );
}

/** A kept draft opens on its first gap, never on a summary it cannot publish (QA-07). */
function settled(draft: ListingDraft): ListingDraft {
  const issue = firstProblem(draft, draft.step - 1);
  return issue ? { ...draft, step: issue.step } : draft;
}

/** A step has its tick when it was passed and nothing is missing on it. */
function isDone(d: ListingDraft, step: number): boolean {
  return step < d.step && stepProblem(d, step) === null;
}

/** The server's answer for these terms: `null` while it is on its way, `'failed'` without one. */
function useTermsEffect(listingId: string | null, terms: Record<string, unknown>): TermsEffect | 'failed' | null {
  const body = useDebounced(JSON.stringify(terms));
  const [answer, setAnswer] = useState<{ body: string; effect: TermsEffect | 'failed' } | null>(null);
  useEffect(() => {
    if (!listingId) return;
    let current = true;
    api
      .post<TermsEffect>(`/market/listings/${listingId}/terms/preview`, JSON.parse(body))
      .then((effect) => current && setAnswer({ body, effect }))
      .catch(() => current && setAnswer({ body, effect: 'failed' }));
    return () => {
      current = false;
    };
  }, [listingId, body]);
  // An answer for other terms than the ones on screen is not shown.
  return answer?.body === JSON.stringify(terms) ? answer.effect : null;
}

function EffectNote({ effect }: { effect: TermsEffect | 'failed' | null }) {
  const { t, locale } = useSession();
  if (effect === null || effect === 'failed') {
    return (
      <div className="notice" role="status" data-testid="terms-effect">
        {t(effect === null ? 'ls.effect.checking' : 'ls.effect.failed')}
      </div>
    );
  }
  const warn = effect.change === 'REDUCTION' || Boolean(effect.problems?.length);
  return (
    <div className={warn ? 'notice notice--warn' : 'notice'} role="status" data-testid="terms-effect">
      {effect.problems?.length ? <p>{t('ls.effect.bounds')}</p> : null}
      {effectLines(effect, locale, t).map((line) => (
        <p key={line}>{line}</p>
      ))}
    </div>
  );
}

function Step({ title, sub, children }: { title: StringKey; sub: StringKey; children: ReactNode }) {
  const { t } = useSession();
  return (
    <section className="lw__stepbody">
      <div>
        <h2 className="lw__h">{t(title)}</h2>
        <p className="card__hint">{t(sub)}</p>
      </div>
      {children}
    </section>
  );
}

function Option({
  on,
  onClick,
  title,
  body,
  tag,
  toggle = false,
  field,
}: {
  on: boolean;
  onClick: () => void;
  title: StringKey;
  body: StringKey;
  tag?: StringKey;
  toggle?: boolean;
  field?: string;
}) {
  const { t } = useSession();
  return (
    <button type="button" className={`lw__opt${on ? ' lw__opt--on' : ''}`} aria-pressed={on} data-field={field} onClick={onClick}>
      {toggle ? <span className={`lw__switch${on ? ' lw__switch--on' : ''}`} aria-hidden /> : null}
      <span>
        <b>{t(title)}</b> {tag ? <span className="chip chip--neutral">{t(tag)}</span> : null}
        <br />
        <span className="card__hint">{t(body)}</span>
      </span>
    </button>
  );
}

function Stepper({
  label,
  hint,
  value,
  down,
  up,
  field,
  wrong = false,
}: {
  label: StringKey;
  hint?: StringKey;
  value: string;
  down: () => void;
  up: () => void;
  field?: string;
  wrong?: boolean;
}) {
  const { t } = useSession();
  return (
    <div className="lw__stepper">
      <div className="lw__label">
        <span>{t(label)}</span>
      </div>
      <div className="lw__stepperRow">
        <button type="button" className="btn" aria-label="−" onClick={down}>
          −
        </button>
        <b aria-live="polite">{value}</b>
        <button type="button" className="btn" aria-label="+" data-field={field} aria-describedby={wrong ? PROBLEM_ID : undefined} onClick={up}>
          +
        </button>
      </div>
      {hint ? <small className="card__hint">{t(hint)}</small> : null}
    </div>
  );
}

function Num({
  label,
  value,
  onChange,
  decimals = false,
  field,
  wrong = false,
}: {
  label: StringKey;
  value: number;
  onChange: (v: number) => void;
  /** Taka and percentages may have two decimals; counts may not. */
  decimals?: boolean;
  field?: string;
  wrong?: boolean;
}) {
  const { t } = useSession();
  return (
    <label className="lw__label">
      <span>{t(label)}</span>
      <input
        className="input"
        type="number"
        inputMode={decimals ? 'decimal' : 'numeric'}
        step={decimals ? 0.01 : 1}
        min={0}
        data-field={field}
        aria-invalid={wrong || undefined}
        aria-describedby={wrong ? PROBLEM_ID : undefined}
        value={value || ''}
        onChange={(e) => onChange(Math.max(0, Number(e.target.value) || 0))}
      />
    </label>
  );
}

/** "Add a video (optional)": checked here first, so a refusal does not cost an upload. */
function VideoField({
  file,
  saved,
  onPick,
  onRemove,
}: {
  file: File | null;
  saved: string | null;
  onPick: (file: File) => void;
  onRemove: () => void;
}) {
  const { t } = useSession();
  const [problem, setProblem] = useState<VideoProblem | null>(null);
  const [checking, setChecking] = useState(false);
  const preview = useMemo(() => (file ? URL.createObjectURL(file) : null), [file]);
  useEffect(() => () => void (preview && URL.revokeObjectURL(preview)), [preview]);
  const shown = preview ?? saved;
  return (
    <div className="lw__video" data-testid="listing-video">
      <b>{t('ls.video.title')}</b>
      <small className="card__hint">{t('ls.video.hint')}</small>
      {shown ? <DealVideo src={shown} label={t('ls.video.title')} /> : null}
      <div className="toolbar">
        <label className="btn btn--sm" data-field="video" tabIndex={-1}>
          {t(checking ? 'ls.video.checking' : shown ? 'ls.video.replace' : 'ls.video.pick')}
          <input
            type="file"
            accept="video/mp4"
            hidden
            disabled={checking}
            onChange={async (e) => {
              const picked = e.target.files?.[0];
              e.target.value = '';
              if (!picked) return;
              setChecking(true);
              const found = await videoProblem(picked, LISTING_VIDEO);
              setChecking(false);
              setProblem(found);
              if (!found) onPick(picked);
            }}
          />
        </label>
        {shown ? (
          <button type="button" className="btn btn--ghost btn--sm" onClick={onRemove}>
            {t('ls.video.remove')}
          </button>
        ) : null}
      </div>
      {problem ? (
        <p className="notice notice--warn" role="alert">
          {t(`ls.video.err.${problem}`)}
        </p>
      ) : null}
      {file ? <small className="card__hint">{t('ls.video.later')}</small> : null}
    </div>
  );
}

function ProductStep({
  d,
  set,
  photos,
  setPhotos,
  verified,
  locked,
  wrong,
}: {
  d: ListingDraft;
  set: (p: Partial<ListingDraft>) => void;
  photos: File[];
  setPhotos: (f: File[]) => void;
  verified: boolean;
  locked: boolean;
  wrong?: string;
}) {
  const { t, locale } = useSession();
  const [search, setSearch] = useState('');
  const term = useDebounced(search.trim());
  const products = useApi<Page<ProductHit>>(d.productMode === 'pick' ? '/products' : null, { limit: 20, search: term || undefined });
  const categories = useApi<{ items: Category[] }>('/market/categories');
  const [photoError, setPhotoError] = useState(false);
  const previews = useMemo(() => photos.map((file) => URL.createObjectURL(file)), [photos]);
  useEffect(() => () => previews.forEach((url) => URL.revokeObjectURL(url)), [previews]);
  const marks = (field: string) => ({
    'data-field': field,
    'aria-invalid': wrong === field || undefined,
    'aria-describedby': wrong === field ? PROBLEM_ID : undefined,
  });

  if (locked) {
    // The listing exists: its product is fixed (edit the words on the listing page).
    return (
      <Step title="ls.s2.title" sub="ls.s2.sub">
        <div className="lw__opt lw__opt--on">
          <b>{d.productName}</b> · {formatPaisa(d.productPricePaisa, { locale })}
        </div>
      </Step>
    );
  }
  return (
    <Step title="ls.s2.title" sub="ls.s2.sub">
      <div className="seg" role="group" aria-label={t('ls.s2.title')}>
        <button type="button" aria-pressed={d.productMode === 'pick'} onClick={() => set({ productMode: 'pick' })}>
          {t('ls.s2.pick')}
        </button>
        <button type="button" aria-pressed={d.productMode === 'new'} onClick={() => set({ productMode: 'new' })}>
          {t('ls.s2.new')}
        </button>
      </div>
      {d.productMode === 'pick' ? (
        <>
          <input
            className="input input--search"
            value={search}
            placeholder={t('ls.s2.search')}
            aria-label={t('ls.s2.search')}
            {...marks('product')}
            onChange={(e) => setSearch(e.target.value)}
          />
          {products.error ? <ErrorState error={products.error} onRetry={products.reload} /> : null}
          {products.data && products.data.items.length === 0 && !term ? <p className="card__hint">{t('ls.s2.none')}</p> : null}
          <div className="lw__list">
            {(products.data?.items ?? []).map((item) => (
              <button
                key={item.id}
                type="button"
                className={`lw__opt${d.productId === item.id ? ' lw__opt--on' : ''}`}
                aria-pressed={d.productId === item.id}
                onClick={() => set({ productId: item.id, productName: item.name, productPricePaisa: item.default_selling_price_paisa })}
              >
                <span className="lw__grow">
                  <b>{item.name}</b>
                </span>
                <b>{formatPaisa(item.default_selling_price_paisa, { locale })}</b>
              </button>
            ))}
          </div>
        </>
      ) : (
        <div className="lw__fields">
          <label className="lw__label lw__wide">
            <span>{t('ls.s2.name')}</span>
            <input className="input" value={d.newName} maxLength={120} {...marks('name')} onChange={(e) => set({ newName: e.target.value })} />
          </label>
          <label className="lw__label">
            <span>{t('ls.s2.price')}</span>
            <input className="input" inputMode="decimal" value={d.newPrice} {...marks('price')} onChange={(e) => set({ newPrice: e.target.value })} />
          </label>
          <label className="lw__label">
            <span>{t('ls.s2.category')}</span>
            <select className="select" value={d.newCategory} {...marks('category')} onChange={(e) => set({ newCategory: e.target.value })}>
              <option value="">—</option>
              {(categories.data?.items ?? []).map((item) => (
                <option key={item.slug} value={item.slug}>
                  {locale === 'bn' ? item.name_bn : item.name_en}
                </option>
              ))}
            </select>
          </label>
          <div className="lw__label lw__wide">
            <span>{t('ls.s2.photos')}</span>
            <div className="lw__photos">
              {previews.map((url, i) => (
                <button
                  key={url}
                  type="button"
                  className="lw__photo"
                  style={{ backgroundImage: `url(${url})` }}
                  aria-label={`× ${i + 1}`}
                  onClick={() => setPhotos(photos.filter((_, j) => j !== i))}
                />
              ))}
              {photos.length < 6 && verified ? (
                <label className="lw__photo lw__photo--add">
                  {t('ls.s2.addPhoto')}
                  <input
                    type="file"
                    accept="image/jpeg,image/png,image/webp"
                    multiple
                    hidden
                    onChange={async (e) => {
                      const files = Array.from(e.target.files ?? []).slice(0, 6 - photos.length);
                      e.target.value = '';
                      const ready = await Promise.all(files.map(shrinkPhoto));
                      setPhotoError(ready.some((f) => f === null));
                      setPhotos([...photos, ...ready.filter((f): f is File => f !== null)]);
                    }}
                  />
                </label>
              ) : null}
            </div>
            {photoError ? <small className="notice notice--warn">{t('ls.err.photo')}</small> : null}
            <small className="card__hint">{t('ls.s2.photoNote')}</small>
          </div>
          <label className="lw__label lw__wide">
            <span>{t('ls.s2.descEn')}</span>
            <textarea rows={3} maxLength={4000} value={d.newDescEn} onChange={(e) => set({ newDescEn: e.target.value })} />
          </label>
          <label className="lw__label lw__wide">
            <span>{t('ls.s2.descBn')}</span>
            <textarea rows={3} maxLength={4000} lang="bn" value={d.newDescBn} onChange={(e) => set({ newDescBn: e.target.value })} />
          </label>
          <label className="lw__check lw__wide">
            <input type="checkbox" checked={d.newStock} onChange={(e) => set({ newStock: e.target.checked })} />
            <span>
              {t('ls.s2.stock')}
              <br />
              <small className="card__hint">{t('ls.s2.stockHint')}</small>
            </span>
          </label>
        </div>
      )}
    </Step>
  );
}

function CreatorsStep({ d, set }: { d: ListingDraft; set: (p: Partial<ListingDraft>) => void }) {
  const { t, locale } = useSession();
  const categories = useApi<{ items: Category[] }>('/market/categories');
  const toggle = <T,>(list: T[], value: T) => (list.includes(value) ? list.filter((v) => v !== value) : [...list, value]);
  const platformName: Record<string, string> = { FACEBOOK: 'Facebook', TIKTOK: 'TikTok', YOUTUBE: 'YouTube', INSTAGRAM: 'Instagram', WHATSAPP: 'WhatsApp' };
  return (
    <Step title="ls.s4.title" sub="ls.s4.sub">
      <Option on={d.join === 'OPEN'} onClick={() => set({ join: 'OPEN' })} title="ls.s4.open" body="ls.s4.openBody" />
      <Option on={d.join === 'APPROVAL'} onClick={() => set({ join: 'APPROVAL' })} title="ls.s4.approve" body="ls.s4.approveBody" />
      <div className="lw__label">
        <span>{t('ls.s4.niche')}</span>
        <div className="lw__chips">
          {(categories.data?.items ?? []).map((item) => (
            <button
              key={item.slug}
              type="button"
              className={`chip${d.niches.includes(item.slug) ? ' chip--on' : ''}`}
              aria-pressed={d.niches.includes(item.slug)}
              onClick={() => set({ niches: toggle(d.niches, item.slug).slice(0, 10) })}
            >
              {locale === 'bn' ? item.name_bn : item.name_en}
            </button>
          ))}
        </div>
      </div>
      <div className="lw__label">
        <span>{t('ls.s4.where')}</span>
        <div className="lw__chips">
          {PLATFORMS.map((p) => (
            <button
              key={p}
              type="button"
              className={`chip${d.platforms.includes(p) ? ' chip--on' : ''}`}
              aria-pressed={d.platforms.includes(p)}
              onClick={() => set({ platforms: toggle(d.platforms, p) })}
            >
              {platformName[p]}
            </button>
          ))}
        </div>
      </div>
      <div className="lw__fields">
        <Num label="ls.s4.followers" value={d.minFollowers} onChange={(v) => set({ minFollowers: Math.min(10_000_000, v) })} />
        <label className="lw__label">
          <span>{t('ls.s4.level')}</span>
          <select className="select" value={d.minLevel} onChange={(e) => set({ minLevel: Number(e.target.value) })}>
            <option value={1}>{t('ls.s4.any')}</option>
            {[2, 3, 4].map((n) => (
              <option key={n} value={n}>
                {n}+
              </option>
            ))}
          </select>
        </label>
        <Num label="ls.s4.max" value={d.maxCreators ?? 0} onChange={(v) => set({ maxCreators: v > 0 ? Math.min(10_000, v) : null })} />
        <label className="lw__label">
          <span>{t('ls.s4.ends')}</span>
          <input className="input" type="date" value={d.endsAt} onChange={(e) => set({ endsAt: e.target.value })} />
        </label>
      </div>
    </Step>
  );
}
