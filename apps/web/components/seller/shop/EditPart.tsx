'use client';

import { useState, type FormEvent } from 'react';

import { toast } from '@/components/glass/toast';
import { SidePanel } from '@/components/studio/SidePanel';
import { useSums } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import { api, upload } from '@/lib/api';
import type { MarketSettings } from '@/lib/market';
import { photoForm } from '@/lib/photo';
import type { ShopPart } from '@/lib/shop-setup';
import { useApi } from '@/lib/useApi';
import { categoryText } from '@/lib/words';

const IMAGES = 'image/jpeg,image/png,image/webp';

/** One line of the shop page, open for change: only its own fields are sent. */
export function EditPart({
  part,
  shown,
  onSaved,
  onClose,
}: {
  part: Exclude<ShopPart, 'tick'>;
  shown: MarketSettings;
  onSaved: (next: MarketSettings) => void;
  onClose: () => void;
}) {
  const { t, locale } = useSums();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [draft, setDraft] = useState<Record<string, string>>({});
  const value = (key: keyof MarketSettings) => draft[key] ?? ((shown[key] as string | null | undefined) ?? '');
  const field = (key: keyof MarketSettings) => ({
    id: `shop-${key}`,
    value: value(key),
    onChange: (event: { target: { value: string } }) => setDraft((was) => ({ ...was, [key]: event.target.value })),
  });

  async function run(work: () => Promise<MarketSettings>, close: boolean) {
    setBusy(true);
    setError(null);
    try {
      onSaved(await work());
      toast(t('s.shop.saved'));
      if (close) onClose();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  function save(event: FormEvent) {
    event.preventDefault();
    if (!Object.keys(draft).length) return onClose();
    return void run(() => api.patch<MarketSettings>('/market/settings', draft), true);
  }

  const picture = (kind: 'logo' | 'cover', label: string, close: boolean) => (
    <label className="sf-btn sf-btn--soft sl-pick">
      {busy ? t('s.shop.saving') : label}
      <input
        type="file"
        accept={IMAGES}
        disabled={busy}
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = '';
          if (file) void run(async () => upload<MarketSettings>(`/market/settings/images/${kind}`, await photoForm(file, t('mkt.photoBad'))), close);
        }}
        data-testid={`shop-${kind}`}
      />
    </label>
  );

  const title = t(`s.shop.${part}`);
  const text = part !== 'cover';
  return (
    <SidePanel
      title={title}
      back={t('s.shop.back')}
      onClose={onClose}
      foot={
        text ? (
          <button type="submit" form="shop-part" className="sf-btn sf-btn--main sf-btn--big" disabled={busy} data-testid="shop-save">
            {t(busy ? 's.shop.saving' : 's.shop.save')}
          </button>
        ) : undefined
      }
    >
      {error ? <ErrorState error={error} /> : null}
      <form id="shop-part" className="sl-form" onSubmit={save} data-testid={`shop-edit-${part}`}>
        {part === 'cover' ? (
          <>
            {shown.cover_url ? (
              // eslint-disable-next-line @next/next/no-img-element -- a signed storage link
              <img className="sl-form__cover" src={shown.cover_url} alt="" />
            ) : null}
            <p className="sl-soft">{t('s.shop.coverHint')}</p>
            {picture('cover', t('s.shop.pickCover'), true)}
          </>
        ) : null}
        {part === 'who' ? (
          <>
            <div className="sl-form__logo">
              {shown.logo_url ? (
                // eslint-disable-next-line @next/next/no-img-element -- a signed storage link
                <img src={shown.logo_url} alt="" width={72} height={72} />
              ) : null}
              {picture('logo', t('s.shop.pickLogo'), false)}
            </div>
            <div className="sf-field">
              <label htmlFor="shop-public_name">{t('s.shop.name')}</label>
              <input className="sf-input" maxLength={120} {...field('public_name')} />
            </div>
            <Category {...field('shop_category')} label={t('s.shop.category')} pick={t('s.shop.pickCategory')} locale={locale} />
          </>
        ) : null}
        {part === 'about' ? (
          <>
            <p className="sl-soft">{t('s.shop.aboutHint')}</p>
            <div className="sf-field">
              <label htmlFor="shop-about_bn">{t('s.shop.aboutBn')}</label>
              <textarea className="sf-input" rows={4} maxLength={1000} lang="bn" {...field('about_bn')} />
            </div>
            <div className="sf-field">
              <label htmlFor="shop-about_en">{t('s.shop.aboutEn')}</label>
              <textarea className="sf-input" rows={4} maxLength={1000} lang="en" {...field('about_en')} />
            </div>
          </>
        ) : null}
        {part === 'phone' ? (
          <div className="sf-field">
            {/* Stored encrypted and never sent back: the field starts empty. */}
            <label htmlFor="shop-whatsapp">{t('s.shop.phone')}</label>
            <input
              id="shop-whatsapp"
              className="sf-input"
              type="tel"
              inputMode="tel"
              autoComplete="tel"
              maxLength={20}
              placeholder="01XXXXXXXXX"
              required
              value={draft.whatsapp_number ?? ''}
              onChange={(event) => setDraft({ whatsapp_number: event.target.value })}
            />
            <span className="sl-soft">{t(shown.whatsapp_set ? 's.shop.phoneSet' : 's.shop.phoneHint')}</span>
          </div>
        ) : null}
        {part === 'page' ? (
          <>
            <p className="sl-soft">{t('s.shop.oneOf')}</p>
            <div className="sf-field">
              <label htmlFor="shop-facebook_page">{t('s.shop.facebook')}</label>
              <input className="sf-input" inputMode="url" maxLength={200} placeholder="https://facebook.com/yourshop" {...field('facebook_page')} />
            </div>
            <div className="sf-field">
              <label htmlFor="shop-website">{t('s.shop.website')}</label>
              <input className="sf-input" inputMode="url" maxLength={200} placeholder="https://" {...field('website')} />
            </div>
          </>
        ) : null}
        {part === 'city' ? (
          <div className="sf-field">
            <label htmlFor="shop-city">{t('s.shop.city')}</label>
            <input className="sf-input" maxLength={80} autoComplete="address-level2" {...field('city')} />
          </div>
        ) : null}
      </form>
    </SidePanel>
  );
}

/** The network's categories by name. What a shop typed before there was a list stays until it picks. */
function Category({
  id,
  value,
  onChange,
  label,
  pick,
  locale,
}: {
  id: string;
  value: string;
  onChange: (event: { target: { value: string } }) => void;
  label: string;
  pick: string;
  locale: string;
}) {
  const kinds = useApi<{ items: { slug: string; name_en: string; name_bn: string }[] }>('/market/categories').data?.items ?? [];
  const slug = kinds.find((item) => [item.slug, item.name_en, item.name_bn].includes(value))?.slug ?? value;
  return (
    <div className="sf-field">
      <label htmlFor={id}>{label}</label>
      <select id={id} className="sf-input" value={slug} onChange={onChange}>
        <option value="">{pick}</option>
        {slug && !kinds.some((item) => item.slug === slug) ? <option value={slug}>{categoryText(slug, locale)}</option> : null}
        {kinds.map((item) => (
          <option key={item.slug} value={item.slug}>
            {locale === 'bn' ? item.name_bn : item.name_en}
          </option>
        ))}
      </select>
    </div>
  );
}
