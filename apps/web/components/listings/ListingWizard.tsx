'use client';

import '@/lib/network-screen-register';
import '@/lib/market-v2-register';
import '@/lib/seller-register';
import '@/components/market-v2/market-v2.css';
import '@/components/studio/studio.css';
import '@/components/seller/seller.css';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';

import { JoinTerms } from '@/components/market/JoinTerms';
import { VerificationCard } from '@/components/network/Verification';
import { Panel, useSums } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import { api, upload, type Page } from '@/lib/api';
import { featureOpen } from '@/lib/features';
import type { StringKey } from '@/lib/i18n';
import {
  buyerPricePaisa,
  draftFromListing,
  draftKey,
  earnPerOrderPaisa,
  effectLines,
  emptyDraft,
  firstProblem,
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
import { PROBLEM_ID, rateAdvice, sayPoints, sayText, type UsualRate } from '@/lib/seller-post';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import { shownShop } from '@/lib/me';
import { useApi, useDebounced } from '@/lib/useApi';
import { sendVideo, VideoUploadError } from '@/lib/video';

import { MoreOptions } from './MoreOptions';
import { OrderMoney } from './OrderMoney';
import { ProductPart, type Category, type ProductHit } from './ProductPart';
import { VideoField } from './VideoField';

type SavedListing = ListingView & Record<string, unknown>;

/** The field each problem is about, by its `data-field` (QA-07). */
const PROBLEM_FIELD: Partial<Record<StringKey, string>> = {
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

/**
 * Post a product (NewListing.dc.html, D14): one page with three parts and what creators will
 * see beside it. The draft autosaves on this device. Publishing: the product (new: B1, one
 * transaction with its photos), then the creators/destination/brief PATCH, the terms and
 * publish. An unverified shop (deals not OPEN, D7) never calls the market API: its draft
 * stays saved here and the verification card shows. `editId` edits a saved listing (terms
 * stay versioned, L11).
 */
export function ListingWizard({ editId }: { editId: string | null }) {
  const { t, money, num } = useSums();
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
  const main = useRef<HTMLDivElement>(null);
  const [done, setDone] = useState<'published' | 'held' | 'draft' | 'updated' | null>(null);
  const [joining, setJoining] = useState(false);
  const original = useRef<SavedListing | null>(null);
  // Q-1: a brand-new draft starts from the shop's Deal defaults once they load.
  const fresh = useRef(false);
  const [search, setSearch] = useState('');
  const term = useDebounced(search.trim());
  const [picked, setPicked] = useState<ProductHit | null>(null);
  const [say, setSay] = useState<string | null>(null);
  const products = useApi<Page<ProductHit>>(loaded && !d.listingId && d.productMode === 'pick' ? '/products' : null, { limit: 20, search: term || undefined });
  const categories = useApi<{ items: Category[] }>('/market/categories');
  const market = useApi<MarketSettings>(verified ? '/market/settings' : null);
  const edit = useApi<SavedListing>(editId && verified ? `/market/listings/${editId}` : null);

  // Restore: a saved listing being edited, else this device's draft.
  useEffect(() => {
    if (!me || loaded) return;
    if (editId && verified) {
      if (!edit.data) return;
      original.current = edit.data;
      // eslint-disable-next-line react-hooks/set-state-in-effect -- the saved draft lives in this browser's storage
      setD(resumeEdit(window.localStorage.getItem(key), edit.data));
      setSavedVideo(edit.data.video_url ?? null);
    } else {
      const saved = readDraft(window.localStorage.getItem(key));
      fresh.current = saved === null;
      // The old form asked for a goal first; this page only posts products.
      setD({ ...(saved ?? emptyDraft()), goal: 'sell' });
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
  // The first wrong field takes the focus; the message in its part says why.
  useEffect(() => {
    const field = problem ? PROBLEM_FIELD[problem.key] : undefined;
    if (field) main.current?.querySelector<HTMLElement>(`[data-field="${field}"]`)?.focus();
  }, [problem]);
  const wrong = problem ? PROBLEM_FIELD[problem.key] : undefined;

  const pricePaisa = d.productMode === 'new' && !d.listingId ? takaToPaisa(d.newPrice) : d.productPricePaisa;
  const earn = earnPerOrderPaisa(d, pricePaisa);
  const buyer = buyerPricePaisa(pricePaisa, d.discountPct);
  const pct = (value: number) => num(pctText(value));
  const live = original.current && original.current.status !== 'DRAFT' && original.current.status !== 'REJECTED';
  // QA-04: what this edit does to creators is the server's answer, by the rule that saving applies.
  const effect = useTermsEffect(live && !stepProblem(d, 3) ? d.listingId : null, termsPayload(d));
  const effectNote = live ? <EffectNote effect={effect} /> : null;
  const kept = keptParts(d.baseTerms);
  const photoUrls = useMemo(() => photos.map((file) => URL.createObjectURL(file)), [photos]);
  useEffect(() => () => photoUrls.forEach((url) => URL.revokeObjectURL(url)), [photoUrls]);
  // D15: what shops of this kind usually pay; silent while too few products say so.
  const kind = (d.productMode === 'new' && !d.listingId ? d.newCategory : edit.data?.category) || market.data?.shop_category || '';
  const usual = useApi<UsualRate>(kind ? '/market/usual-commission' : null, { category: kind });

  async function finish() {
    const issue = firstProblem(d);
    if (issue) {
      setProblem(issue);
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
        setProblem({ step: 2, key: 'ls.video.err.upload' });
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

  const isNew = d.productMode === 'new' && !d.listingId;
  const name = isNew ? d.newName.trim() : d.productName;
  const chosen = products.data?.items.find((item) => item.id === d.productId) ?? (picked?.id === d.productId ? picked : null);
  const picture = isNew ? photoUrls[0] : (original.current?.image_urls[0] ?? chosen?.image_url);
  const percent = d.basis === 'PERCENT';
  const advice = percent ? rateAdvice(d.ratePct, usual.data) : null;
  /** What is wrong, in the part it is about. */
  const issue = (...steps: number[]) =>
    problem && steps.includes(problem.step) ? (
      <p className="notice notice--warn" role="alert" id={PROBLEM_ID} data-testid="listing-problem">
        {t(problem.key)}
      </p>
    ) : null;
  const action = live ? 's.post.save' : verified ? 's.post.go' : 'ls.saveDraft';

  return (
    <div className="sf-page sl-post" ref={main} data-testid="post-product">
      {edit.error ? <ErrorState error={edit.error} onRetry={edit.reload} /> : null}
      <div className="sl-post__cols">
        <div className="sl-post__main">
          <Panel title={t('s.post.one')}>
            <ProductPart
              d={d}
              set={set}
              products={products}
              chosen={chosen}
              onPick={setPicked}
              search={search}
              onSearch={setSearch}
              categories={categories.data?.items ?? []}
              photos={photos}
              photoUrls={photoUrls}
              setPhotos={setPhotos}
              verified={verified}
              saved={original.current?.image_urls[0] ?? photoUrls[0] ?? null}
              wrong={wrong}
            />
            {issue(1, 2)}
          </Panel>

          <Panel title={t('s.post.two')}>
            <p className="sl-soft">{t('s.post.twoHint')}</p>
            {percent ? (
              <div className="sl-slide">
                <input
                  type="range"
                  min={5}
                  max={d.ratePct > 25 ? 50 : 25}
                  step={Number.isInteger(d.ratePct) ? 1 : 'any'}
                  value={d.ratePct}
                  aria-label={t('s.post.rate')}
                  aria-valuetext={`${pct(d.ratePct)}%`}
                  data-field="rate"
                  aria-describedby={wrong === 'rate' ? PROBLEM_ID : undefined}
                  onChange={(event) => set({ ratePct: Math.round(Number(event.target.value)) })}
                />
                <output>{pct(d.ratePct)}%</output>
              </div>
            ) : (
              <label className="sf-field">
                <span>{t('ls.s3.taka')}</span>
                <input
                  className="sf-input"
                  type="number"
                  inputMode="decimal"
                  min={30}
                  step={0.01}
                  value={d.fixedTaka || ''}
                  data-field="rate"
                  aria-invalid={wrong === 'rate' || undefined}
                  aria-describedby={wrong === 'rate' ? PROBLEM_ID : undefined}
                  onChange={(event) => set({ fixedTaka: Math.max(0, Number(event.target.value) || 0) })}
                />
              </label>
            )}
            {advice ? (
              <p className="sl-advice" data-tone={advice.tone} data-testid="rate-advice">
                {t(`s.post.advice.${advice.tone}`, { low: pct(advice.low), high: pct(advice.high) })}
              </p>
            ) : null}
            {pricePaisa > 0 ? (
              <div className="sf-narrow">
                <OrderMoney buyerPaisa={buyer} earnPaisa={earn} light />
              </div>
            ) : null}
            {kept.length ? (
              <p className="sl-soft" data-testid="listing-kept">
                {t('ls.s3.kept', { what: kept.map((part) => t(`ls.part.${part}`)).join(', ') })}
              </p>
            ) : null}
            {effectNote}
            {wrong === 'tiers' ? null : issue(3)}
          </Panel>

          <Panel title={t('s.post.three')}>
            <fieldset className="sl-choice" aria-label={t('s.post.who')}>
              {(['OPEN', 'APPROVAL'] as const).map((join) => (
                <Choice key={join} name="join" on={d.join === join} onPick={() => set({ join })} title={t(`s.post.join.${join}`)} hint={t(`s.post.join.${join}.hint`)} />
              ))}
            </fieldset>
            <fieldset className="sl-choice" aria-label={t('s.post.where')}>
              {(['FORM', 'MESSENGER'] as const).map((destination) => (
                <Choice key={destination} name="destination" on={d.destination === destination} onPick={() => set({ destination })} title={t(`s.post.to.${destination}`)} hint={t(`s.post.to.${destination}.hint`)} />
              ))}
            </fieldset>
            <label className="sf-field">
              <span>{t('s.post.say')}</span>
              <textarea
                className="sf-input"
                rows={3}
                maxLength={600}
                placeholder={t('s.post.sayHint')}
                value={say ?? sayText(d.points)}
                onChange={(event) => {
                  setSay(event.target.value);
                  set({ points: sayPoints(event.target.value) });
                }}
              />
            </label>
            <label className="sl-check">
              <input type="checkbox" checked={d.samples} onChange={(event) => set({ samples: event.target.checked })} />
              <span>{t('s.post.samples')}</span>
            </label>
          </Panel>

          <MoreOptions d={d} set={set} categories={categories.data?.items ?? []} wrong={wrong}>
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
            {issue(5)}
            {wrong === 'tiers' ? issue(3) : null}
          </MoreOptions>
        </div>

        <div className="sl-post__side">
          <section className="sf-card sl-preview sf-wide" aria-label={t('s.post.preview')} data-testid="post-preview">
            <p className="sl-soft">{t('s.post.preview')}</p>
            {picture ? (
              // eslint-disable-next-line @next/next/no-img-element -- a signed storage link or a file of this device
              <img src={picture} alt="" />
            ) : null}
            <div>
              <b>{name || t('s.post.noName')}</b>
              <p className="sl-soft">{pricePaisa > 0 ? t('s.post.shopPrice', { shop: market.data?.public_name || shownShop(me)?.name || '', sum: money(pricePaisa) }) : t('ls.side.noPrice')}</p>
              {d.discountPct && pricePaisa > 0 ? <p className="sl-soft">{t('ls.side.buyer', { price: money(buyer), pct: pct(d.discountPct) })}</p> : null}
              {pricePaisa > 0 ? (
                <p className="sl-preview__earn">
                  <b>{money(earn)}</b> {t('s.post.each')}
                </p>
              ) : null}
            </div>
          </section>
          {pricePaisa > 0 ? (
            <div className="sf-wide">
              <OrderMoney buyerPaisa={buyer} earnPaisa={earn} offers={verified} />
            </div>
          ) : null}
          {verified ? null : (
            <>
              <p className="notice notice--warn" role="status">
                <b>{t('ls.s7.draftOnly')}</b>
              </p>
              <VerificationCard />
            </>
          )}
          {sending !== null ? (
            <p className="notice" role="status" data-testid="video-progress">
              {sending < 100 ? t('ls.video.sending', { n: sending }) : t('ls.video.checking')} <progress max={100} value={sending} />
            </p>
          ) : null}
          {error ? <ErrorState error={error} /> : null}
          {done ? (
            <p className={`notice ${done === 'held' ? '' : 'notice--good'}`} role="status">
              {t(({ draft: 'ls.savedLocal', updated: 'ls.updated', held: 'ls.held', published: 'ls.published' } as const)[done])}
            </p>
          ) : null}
          <div className="sl-actbar">
            <button type="button" className="sf-btn sf-btn--main sf-btn--big" disabled={busy || !loaded} onClick={() => void finish()} data-testid="listing-next">
              {t(action)}
            </button>
          </div>
          <p className="sl-post__saved" aria-live="polite">
            {loaded ? t('ls.savedLocal') : ''}{' '}
            <Link className="sf-link" href="/creators/work?tab=products">
              {t('s.post.leave')}
            </Link>
          </p>
        </div>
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
    </div>
  );
}

function Choice({ name, on, onPick, title, hint }: { name: string; on: boolean; onPick: () => void; title: ReactNode; hint: ReactNode }) {
  return (
    <label className="sl-pack" data-on={on || undefined}>
      <input type="radio" name={name} checked={on} onChange={onPick} />
      <span>
        <b>{title}</b>
        <small>{hint}</small>
      </span>
    </label>
  );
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
