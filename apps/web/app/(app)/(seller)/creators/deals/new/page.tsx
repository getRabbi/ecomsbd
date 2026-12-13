'use client';

import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { Suspense, useEffect, useMemo, useState, type FormEvent } from 'react';

import { JoinTerms } from '@/components/market/JoinTerms';
import { PageHeader } from '@/components/shell';
import { Card, ErrorState } from '@/components/ui';
import { api, type Page } from '@/lib/api';
import {
  breakEvenAt,
  creatorEarns,
  profitAt,
  type Advice,
  type ListingView,
  type MarketSettings,
} from '@/lib/market';
import { formatPaisa } from '@/lib/money';
import { useSession } from '@/lib/session';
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

type Step = 1 | 2 | 3 | 4;

/**
 * The new-deal wizard (V5 §5.4.2): (1) pick a product and category → a draft
 * listing; (2) commission with the advisor's range and a live profit
 * simulator; (3) the words, optionally drafted by AI; (4) publish, where
 * moderation makes the deal live or holds it for review. `?id=` resumes a
 * draft at step 2.
 */
export default function NewDealPage() {
  return (
    <Suspense fallback={null}>
      <Wizard />
    </Suspense>
  );
}

function Wizard() {
  const { t, locale } = useSession();
  const router = useRouter();
  const resume = useSearchParams().get('id');
  const [step, setStep] = useState<Step>(resume ? 2 : 1);
  const [listing, setListing] = useState<ListingView | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const market = useApi<MarketSettings>('/market/settings');
  const [joining, setJoining] = useState(false);

  useEffect(() => {
    if (!resume) return;
    void api
      .get<ListingView>(`/market/listings/${resume}`)
      .then(setListing)
      .catch(setError);
  }, [resume]);

  function publish(id: string) {
    void run(() => api.post<ListingView>(`/market/listings/${id}/publish`)).then((next) => {
      if (next) setListing(next);
    });
  }

  async function run<T>(work: () => Promise<T>): Promise<T | undefined> {
    setBusy(true);
    setError(null);
    try {
      return await work();
    } catch (caught) {
      setError(caught);
      return undefined;
    } finally {
      setBusy(false);
    }
  }

  const steps: { n: Step; key: 'mkt.wizard.step1' | 'mkt.wizard.step2' | 'mkt.wizard.step3' | 'mkt.wizard.step4' }[] = [
    { n: 1, key: 'mkt.wizard.step1' },
    { n: 2, key: 'mkt.wizard.step2' },
    { n: 3, key: 'mkt.wizard.step3' },
    { n: 4, key: 'mkt.wizard.step4' },
  ];

  return (
    <>
      <PageHeader title={t('mkt.wizard.title')} subtitle={steps.map((s) => (s.n === step ? `[${t(s.key)}]` : t(s.key))).join('  ')} />
      <div className="content">
        {error ? <ErrorState error={error} /> : null}
        {step === 1 ? (
          <ProductStep
            busy={busy}
            onCreate={async (productId, category) => {
              const created = await run(() =>
                api.post<ListingView>('/market/listings/from-product', { product_id: productId, category: category || null }),
              );
              if (created) {
                setListing(created);
                router.replace(`/creators/deals/new?id=${created.id}`);
                setStep(2);
              }
            }}
          />
        ) : null}
        {step === 2 && listing ? (
          <TermsStep
            listing={listing}
            busy={busy}
            locale={locale}
            onSave={async (rateBps) => {
              const saved = await run(() =>
                api.put<ListingView>(`/market/listings/${listing.id}/terms`, { basis: 'PERCENT', rate_bps: rateBps }),
              );
              if (saved) {
                setListing(saved);
                setStep(3);
              }
            }}
          />
        ) : null}
        {step === 3 && listing ? (
          <WordsStep
            listing={listing}
            busy={busy}
            onSave={async (changes) => {
              const saved = await run(() => api.patch<ListingView>(`/market/listings/${listing.id}`, changes));
              if (saved) {
                setListing(saved);
                setStep(4);
              }
            }}
          />
        ) : null}
        {joining && market.data && listing ? (
          <JoinTerms
            settings={market.data}
            onClose={() => setJoining(false)}
            onJoined={() => {
              setJoining(false);
              market.reload();
              publish(listing.id);
            }}
          />
        ) : null}
        {step === 4 && listing ? (
          <Card title={t('mkt.wizard.step4')}>
            {listing.status === 'ACTIVE' ? <div className="notice notice--good">{t('mkt.wizard.published')}</div> : null}
            {listing.status === 'PENDING_REVIEW' ? <div className="notice">{t('mkt.wizard.held')}</div> : null}
            {listing.status === 'DRAFT' || listing.status === 'REJECTED' ? (
              <button
                type="button"
                className="btn btn--primary"
                disabled={busy}
                data-testid="deal-publish"
                onClick={() => {
                  // P4: the marketplace terms once, before the first deal goes live.
                  if (market.data && !market.data.joined) setJoining(true);
                  else publish(listing.id);
                }}
              >
                {t('mkt.wizard.publish')}
              </button>
            ) : (
              <Link className="btn" href="/creators/deals">
                {t('mkt.overview.deals')}
              </Link>
            )}
          </Card>
        ) : null}
        {step > 1 ? (
          <p>
            <button type="button" className="btn btn--ghost btn--sm" onClick={() => setStep((step - 1) as Step)}>
              ←
            </button>
          </p>
        ) : null}
      </div>
    </>
  );
}

function ProductStep({ busy, onCreate }: { busy: boolean; onCreate: (productId: string, category: string) => Promise<void> }) {
  const { t, locale } = useSession();
  const [search, setSearch] = useState('');
  const term = useDebounced(search.trim());
  const products = useApi<Page<ProductHit>>('/products', { limit: 20, search: term || undefined });
  const categories = useApi<{ items: Category[] }>('/market/categories');
  const [productId, setProductId] = useState('');
  const [category, setCategory] = useState('');

  return (
    <Card title={t('mkt.wizard.step1')}>
      <div style={{ display: 'grid', gap: 12, maxWidth: 560 }}>
        <input
          className="input input--search"
          value={search}
          placeholder={t('mkt.wizard.searchProduct')}
          onChange={(event) => setSearch(event.target.value)}
        />
        <label style={{ display: 'grid', gap: 6 }}>
          <span>{t('mkt.wizard.product')}</span>
          <select className="select" value={productId} onChange={(event) => setProductId(event.target.value)} data-testid="deal-product">
            <option value="">—</option>
            {(products.data?.items ?? []).map((item) => (
              <option key={item.id} value={item.id}>
                {item.name} · {formatPaisa(item.default_selling_price_paisa, { locale })}
              </option>
            ))}
          </select>
        </label>
        <label style={{ display: 'grid', gap: 6 }}>
          <span>{t('mkt.wizard.category')}</span>
          <select className="select" value={category} onChange={(event) => setCategory(event.target.value)}>
            <option value="">—</option>
            {(categories.data?.items ?? []).map((item) => (
              <option key={item.slug} value={item.slug}>
                {locale === 'bn' ? item.name_bn : item.name_en}
              </option>
            ))}
          </select>
        </label>
        <div>
          <button type="button" className="btn btn--primary" disabled={busy || !productId} onClick={() => void onCreate(productId, category)}>
            {t('mkt.wizard.create')}
          </button>
        </div>
      </div>
    </Card>
  );
}

function TermsStep({
  listing,
  busy,
  locale,
  onSave,
}: {
  listing: ListingView;
  busy: boolean;
  locale: 'en' | 'bn';
  onSave: (rateBps: number) => Promise<void>;
}) {
  const { t } = useSession();
  const advice = useApi<Advice>(`/market/listings/${listing.id}/commission-advice`);
  // The seller's pick, else the saved rate, else the advisor's suggestion.
  const [rate, setRate] = useState<number | null>(null);
  const current = rate ?? listing.terms?.rate_bps ?? advice.data?.suggested_bps ?? 1000;
  const numbers = useMemo(() => {
    if (!advice.data) return null;
    return {
      profit: profitAt(advice.data.inputs, current),
      breakEven: breakEvenAt(advice.data.inputs, current),
    };
  }, [advice.data, current]);
  const pct = (bps: number) => (bps / 100).toFixed(1).replace(/\.0$/, '');

  return (
    <Card title={t('mkt.wizard.step2')}>
      {advice.error ? <ErrorState error={advice.error} onRetry={advice.reload} /> : null}
      <div style={{ display: 'grid', gap: 12, maxWidth: 560 }}>
        {advice.data ? (
          <p className="card__hint">
            {t('mkt.wizard.suggested', {
              low: pct(advice.data.suggested_low_bps),
              high: pct(advice.data.suggested_high_bps),
              best: pct(advice.data.suggested_bps),
            })}
          </p>
        ) : null}
        <label style={{ display: 'grid', gap: 6 }}>
          <span>{t('mkt.wizard.rate')}</span>
          <input
            type="range"
            min={500}
            max={5000}
            step={50}
            value={current}
            onChange={(event) => setRate(Number(event.target.value))}
            aria-valuetext={`${pct(current)}%`}
          />
          <strong>{pct(current)}%</strong>
        </label>
        <p>{t('mkt.wizard.creatorEarns', { amount: formatPaisa(creatorEarns(listing.display_price_paisa, current), { locale }) })}</p>
        {numbers ? (
          <>
            <p>{t('mkt.wizard.profit', { amount: formatPaisa(numbers.profit, { locale }) })}</p>
            <p className="card__hint">
              {numbers.breakEven === null
                ? t('mkt.wizard.noBreakEven')
                : t('mkt.wizard.breakEven', { rate: `${Math.ceil(numbers.breakEven * 100)}%` })}
            </p>
          </>
        ) : null}
        {advice.data?.inputs.estimated.length ? <p className="card__hint">{t('mkt.wizard.estimate')}</p> : null}
        <div>
          <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void onSave(current)}>
            {t('mkt.wizard.saveTerms')}
          </button>
        </div>
      </div>
    </Card>
  );
}

function WordsStep({
  listing,
  busy,
  onSave,
}: {
  listing: ListingView;
  busy: boolean;
  onSave: (changes: Record<string, unknown>) => Promise<void>;
}) {
  const { t } = useSession();
  const [titleEn, setTitleEn] = useState(listing.title_en);
  const [titleBn, setTitleBn] = useState(listing.title_bn ?? '');
  const [descEn, setDescEn] = useState(listing.description_en ?? '');
  const [descBn, setDescBn] = useState(listing.description_bn ?? '');
  const [tags, setTags] = useState(listing.tags.join(', '));
  const [aiNote, setAiNote] = useState<string | null>(null);
  const [drafting, setDrafting] = useState(false);

  async function draft() {
    setDrafting(true);
    setAiNote(null);
    try {
      const result = await api.post<{ available: boolean; draft?: { title_en: string; title_bn: string; description_en: string; description_bn: string; tags: string[] } }>(
        `/market/listings/${listing.id}/copilot`,
      );
      if (!result.available || !result.draft) {
        setAiNote(t('mkt.wizard.copilotOff'));
        return;
      }
      setTitleEn(result.draft.title_en);
      setTitleBn(result.draft.title_bn);
      setDescEn(result.draft.description_en);
      setDescBn(result.draft.description_bn);
      setTags(result.draft.tags.join(', '));
    } catch {
      setAiNote(t('mkt.wizard.copilotOff'));
    } finally {
      setDrafting(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void onSave({
      title_en: titleEn,
      title_bn: titleBn || null,
      description_en: descEn || null,
      description_bn: descBn || null,
      tags: tags
        .split(',')
        .map((tag) => tag.trim())
        .filter(Boolean),
    });
  }

  return (
    <Card
      title={t('mkt.wizard.step3')}
      actions={
        <button type="button" className="btn btn--sm" disabled={drafting} onClick={() => void draft()}>
          {t('mkt.wizard.copilot')}
        </button>
      }
    >
      {aiNote ? <p className="card__hint">{aiNote}</p> : null}
      <form onSubmit={submit} style={{ display: 'grid', gap: 12, maxWidth: 640 }}>
        <label style={{ display: 'grid', gap: 6 }}>
          <span>{t('mkt.wizard.titleEn')}</span>
          <input className="input" value={titleEn} maxLength={120} required onChange={(e) => setTitleEn(e.target.value)} />
        </label>
        <label style={{ display: 'grid', gap: 6 }}>
          <span>{t('mkt.wizard.titleBn')}</span>
          <input className="input" value={titleBn} maxLength={120} onChange={(e) => setTitleBn(e.target.value)} />
        </label>
        <label style={{ display: 'grid', gap: 6 }}>
          <span>{t('mkt.wizard.descEn')}</span>
          <textarea rows={4} value={descEn} maxLength={4000} onChange={(e) => setDescEn(e.target.value)} />
        </label>
        <label style={{ display: 'grid', gap: 6 }}>
          <span>{t('mkt.wizard.descBn')}</span>
          <textarea rows={4} value={descBn} maxLength={4000} onChange={(e) => setDescBn(e.target.value)} />
        </label>
        <label style={{ display: 'grid', gap: 6 }}>
          <span>{t('mkt.wizard.tags')}</span>
          <input className="input" value={tags} onChange={(e) => setTags(e.target.value)} />
        </label>
        <div>
          <button className="btn btn--primary" type="submit" disabled={busy}>
            {t('mkt.wizard.saveWords')}
          </button>
        </div>
      </form>
    </Card>
  );
}
