'use client';

import { useState } from 'react';

import { useSums, Thumb } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import type { Page } from '@/lib/api';
import type { ListingDraft } from '@/lib/listings';
import { shrinkPhoto } from '@/lib/photo';
import { PROBLEM_ID } from '@/lib/seller-post';
import type { AsyncState } from '@/lib/useApi';


export interface ProductHit {
  id: string;
  name: string;
  default_selling_price_paisa: number;
  image_url?: string | null;
  stock_tracking_enabled?: boolean;
  stock_on_hand?: number;
}

export interface Category {
  slug: string;
  name_en: string;
  name_bn: string;
}

/** Part 1: one of the shop's products as a tile, or a new one with its photos. */
export function ProductPart({
  d,
  set,
  products,
  chosen,
  onPick,
  search,
  onSearch,
  categories,
  photos,
  photoUrls,
  setPhotos,
  verified,
  saved,
  wrong,
}: {
  d: ListingDraft;
  set: (patch: Partial<ListingDraft>) => void;
  products: AsyncState<Page<ProductHit>>;
  chosen: ProductHit | null;
  onPick: (item: ProductHit) => void;
  search: string;
  onSearch: (text: string) => void;
  categories: Category[];
  photos: File[];
  photoUrls: string[];
  setPhotos: (files: File[]) => void;
  verified: boolean;
  /** The picture of a listing that exists. */
  saved: string | null;
  wrong?: string;
}) {
  const { t, locale, money, count } = useSums();
  const [photoError, setPhotoError] = useState(false);
  // A phone shows the picked product alone; "Change" brings the others back.
  const [changing, setChanging] = useState(false);
  const marks = (field: string) => ({
    'data-field': field,
    'aria-invalid': wrong === field || undefined,
    'aria-describedby': wrong === field ? PROBLEM_ID : undefined,
  });
  const line = (item: ProductHit) =>
    [money(item.default_selling_price_paisa), item.stock_tracking_enabled ? t('s.post.stock', { n: count(item.stock_on_hand ?? 0) }) : ''].filter(Boolean).join(', ');

  if (d.listingId) {
    // The listing exists: its product stays (the words are edited on the product's own page).
    return (
      <div className="sl-picked">
        <Thumb url={saved ?? chosen?.image_url ?? null} name={d.productName} size={46} />
        <span className="sl-list__words">
          <b>{d.productName}</b>
          <small>{money(d.productPricePaisa)}</small>
        </span>
      </div>
    );
  }
  if (d.productMode === 'new') {
    return (
      <div className="sl-form">
        <label className="sf-field">
          <span>{t('ls.s2.name')}</span>
          <input className="sf-input" value={d.newName} maxLength={120} {...marks('name')} onChange={(event) => set({ newName: event.target.value })} />
        </label>
        <div className="sf-fields">
          <label className="sf-field">
            <span>{t('ls.s2.price')}</span>
            <input className="sf-input" inputMode="decimal" value={d.newPrice} {...marks('price')} onChange={(event) => set({ newPrice: event.target.value })} />
          </label>
          <label className="sf-field">
            <span>{t('ls.s2.category')}</span>
            <select className="sf-input" value={d.newCategory} {...marks('category')} onChange={(event) => set({ newCategory: event.target.value })}>
              <option value="">{t('s.post.pickKind')}</option>
              {categories.map((item) => (
                <option key={item.slug} value={item.slug}>
                  {locale === 'bn' ? item.name_bn : item.name_en}
                </option>
              ))}
            </select>
          </label>
        </div>
        <div className="sf-field">
          <span>{t('ls.s2.photos')}</span>
          <div className="sl-photos">
            {photoUrls.map((url, index) => (
              <button key={url} type="button" style={{ backgroundImage: `url(${url})` }} aria-label={t('s.post.dropPhoto', { n: index + 1 })} onClick={() => setPhotos(photos.filter((_, at) => at !== index))}>
                <span aria-hidden="true">×</span>
              </button>
            ))}
            {photos.length < 6 && verified ? (
              <label className="sf-btn sf-btn--soft sl-pick">
                {t('ls.s2.addPhoto')}
                <input
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  multiple
                  onChange={async (event) => {
                    const files = Array.from(event.target.files ?? []).slice(0, 6 - photos.length);
                    event.target.value = '';
                    const ready = await Promise.all(files.map(shrinkPhoto));
                    setPhotoError(ready.some((file) => file === null));
                    setPhotos([...photos, ...ready.filter((file): file is File => file !== null)]);
                  }}
                />
              </label>
            ) : null}
          </div>
          {photoError ? (
            <small className="sf-bad" role="alert">
              {t('ls.err.photo')}
            </small>
          ) : null}
          <small className="sl-soft">{t(verified ? 'ls.s2.photoNote' : 's.post.photosLater')}</small>
        </div>
        <label className="sf-field">
          <span>{t('ls.s2.descEn')}</span>
          <textarea className="sf-input" rows={2} maxLength={4000} value={d.newDescEn} onChange={(event) => set({ newDescEn: event.target.value })} />
        </label>
        <label className="sf-field">
          <span>{t('ls.s2.descBn')}</span>
          <textarea className="sf-input" rows={2} maxLength={4000} lang="bn" value={d.newDescBn} onChange={(event) => set({ newDescBn: event.target.value })} />
        </label>
        <label className="sl-check">
          <input type="checkbox" checked={d.newStock} onChange={(event) => set({ newStock: event.target.checked })} />
          <span>{t('ls.s2.stock')}</span>
        </label>
        <button type="button" className="sf-link" onClick={() => set({ productMode: 'pick' })}>
          {t('s.post.pickOne')}
        </button>
      </div>
    );
  }
  const found = products.data?.items ?? [];
  // The picked one is always there, also after another search.
  const items = chosen && !found.some((item) => item.id === chosen.id) ? [chosen, ...found] : found;
  const closed = Boolean(chosen) && !changing;
  return (
    <>
      {products.error ? <ErrorState error={products.error} onRetry={products.reload} /> : null}
      {found.length > 5 || search ? (
        <input className={`sf-input ${closed ? 'sf-wide' : ''}`} type="search" value={search} placeholder={t('ls.s2.search')} aria-label={t('ls.s2.search')} onChange={(event) => onSearch(event.target.value)} />
      ) : null}
      {products.data && !items.length ? <p className="sl-soft">{t(search ? 's.post.noMatch' : 's.post.noProducts')}</p> : null}
      <div className="sl-tiles" data-closed={closed || undefined} role="group" aria-label={t('s.offer.product')} tabIndex={-1} {...marks('product')}>
        {items.map((item) => (
          <button
            key={item.id}
            type="button"
            aria-pressed={d.productId === item.id}
            onClick={() => {
              onPick(item);
              setChanging(false);
              set({ productId: item.id, productName: item.name, productPricePaisa: item.default_selling_price_paisa });
            }}
          >
            {item.image_url ? (
              // eslint-disable-next-line @next/next/no-img-element -- signed storage links, a few KB each
              <img src={item.image_url} alt="" loading="lazy" />
            ) : (
              <span className="sl-tiles__none" aria-hidden="true">
                {(item.name.trim()[0] ?? '?').toUpperCase()}
              </span>
            )}
            <span>
              <b>{item.name}</b>
              <small>{line(item)}</small>
            </span>
          </button>
        ))}
      </div>
      {closed ? (
        <button type="button" className="sf-btn sf-narrow" onClick={() => setChanging(true)}>
          {t('s.post.change')}
        </button>
      ) : null}
      <button type="button" className="sf-link" onClick={() => set({ productMode: 'new' })} data-testid="add-product">
        {t('s.post.addNew')}
      </button>
    </>
  );
}
