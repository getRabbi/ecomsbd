'use client';

// Q-1 item 4: this screen's strings load with it.
import '@/lib/network-screen-register';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { Suspense, useState, type FormEvent } from 'react';

import { toast } from '@/components/glass/toast';
import { LEFT, Line } from '@/components/market-v2/icons';
import { ShopProfile } from '@/components/market-v2/ShopProfile';
import { PageHeader } from '@/components/shell';
import { Card, ErrorState, LoadingBlock } from '@/components/ui';
import { api, upload } from '@/lib/api';
import { mayEditShopProfile } from '@/lib/features';
import type { StringKey } from '@/lib/i18n';
import type { MarketSettings } from '@/lib/market';
import type { ShopPage } from '@/lib/market-v2';
import { shrinkPhoto } from '@/lib/photo';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import { profileCompleteness, type ProfileItem } from '@/lib/shop-profile';
import { useApi } from '@/lib/useApi';
import { categoryText } from '@/lib/words';

const ITEM_LABEL: Record<ProfileItem, StringKey> = {
  logo: 'sp.logo',
  cover: 'sp.cover',
  name: 'sp.name',
  about: 'sp.about',
  category: 'sp.category',
  city: 'sp.city',
  facebook: 'sp.facebook',
  website: 'sp.website',
};

type Draft = Record<'public_name' | 'about_en' | 'about_bn' | 'shop_category' | 'city' | 'facebook_page' | 'website', string>;

function draftOf(settings: MarketSettings): Draft {
  return {
    public_name: settings.public_name ?? '',
    about_en: settings.about_en ?? '',
    about_bn: settings.about_bn ?? '',
    shop_category: settings.shop_category ?? '',
    city: settings.city ?? '',
    facebook_page: settings.facebook_page ?? '',
    website: settings.website ?? '',
  };
}

export default function ShopProfilePage() {
  return (
    <Suspense fallback={null}>
      <FormOrPreview />
    </Suspense>
  );
}

function FormOrPreview() {
  return useSearchParams().get('preview') ? <Preview /> : <ShopProfileForm />;
}

/** Marketplace V2: the shop's page exactly as a creator sees it, from the same component. */
function Preview() {
  const { t } = useSession();
  const shop = useApi<ShopPage>('/network/my-shop');
  return (
    <div className="content" data-testid="shop-preview">
      <Link href="/creators/shop-profile" className="mv-back mv-back--page">
        <Line d={LEFT} size={19} />
        {t('mv.sp.previewBack')}
      </Link>
      <p className="notice">{t('mv.sp.preview')}</p>
      {shop.error && !shop.data ? <ErrorState error={shop.error} onRetry={shop.reload} /> : null}
      {!shop.data && !shop.error ? <LoadingBlock rows={6} columns={2} /> : null}
      {shop.data ? <ShopProfile shop={shop.data} preview /> : null}
    </div>
  );
}

/**
 * Network-first P5: Shop profile, what creators see of the shop (Brands list and
 * brand page): logo, cover, name, about in English and Bangla, category, city,
 * Facebook page and website, with a completeness meter. Deal defaults live in
 * Settings.
 */
function ShopProfileForm() {
  const { t, locale } = useSession();
  const { me, can } = useShop();
  const settings = useApi<MarketSettings>('/market/settings');
  const categories = useApi<{ items: { slug: string; name_en: string; name_bn: string }[] }>('/market/categories');
  // The answer of the last save: shown as it is, since a read sent right after a save can still see the row before it.
  const [latest, setLatest] = useState<MarketSettings | null>(null);
  const shown = latest ?? settings.data;
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<unknown>(null);
  // R2 R3: the phone for the verification checklist. Stored encrypted and never sent
  // back, so the field starts empty and is sent only when filled.
  const [phone, setPhone] = useState('');
  const editable = mayEditShopProfile(me, can);

  // The form starts from the saved profile; edits live in `draft` until saved.
  const form = draft ?? (shown ? draftOf(shown) : null);

  const kinds = categories.data?.items ?? [];
  // The field was free text with the names as suggestions: a saved name is its category.
  const typed = form?.shop_category ?? '';
  const category = kinds.find((item) => [item.slug, item.name_en, item.name_bn].includes(typed))?.slug ?? typed;

  const meter = profileCompleteness(shown);

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!form) return;
    setBusy(true);
    setError(null);
    setSaved(false);
    try {
      const next = await api.patch<MarketSettings>(
        '/market/settings',
        { ...form, shop_category: category, ...(phone.trim() ? { whatsapp_number: phone.trim() } : {}) },
      );
      setLatest({ ...next, logo_url: shown?.logo_url ?? null, cover_url: shown?.cover_url ?? null });
      setDraft(draftOf(next));
      setPhone('');
      setSaved(true);
      toast(t('sp.saved'));
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  async function image(kind: 'logo' | 'cover', file: File | undefined) {
    if (!file) return;
    setError(null);
    const form = new FormData();
    // A file that is not an image goes as it is: the API says which kinds it takes.
    form.append('image', (await shrinkPhoto(file)) ?? file);
    try {
      setLatest(await upload<MarketSettings>(`/market/settings/images/${kind}`, form));
    } catch (caught) {
      setError(caught);
    }
  }

  const set = (key: keyof Draft) => (event: { target: { value: string } }) => {
    const value = event.target.value;
    setDraft((current) => {
      const base = current ?? (shown ? draftOf(shown) : null);
      return base ? { ...base, [key]: value } : base;
    });
  };

  return (
    <>
      <PageHeader
        title={t('nav.shopProfile')}
        subtitle={t('sp.subtitle')}
        actions={
          <>
            {/* Q-1 item 6: the Reviews & badges page had no way in. */}
            <Link className="btn" href="/creators/reviews" data-testid="shop-profile-reviews">
              {t('trust.seller.title')}
            </Link>
            <Link className="btn btn--primary" href="/creators/shop-profile?preview=1" data-testid="shop-profile-preview">
              {t('mv.sp.previewCta')}
            </Link>
          </>
        }
      />
      <div className="content stack">
        {settings.error ? <ErrorState error={settings.error} onRetry={settings.reload} /> : null}
        {!shown && !settings.error ? <LoadingBlock rows={4} columns={2} /> : null}
        {shown ? (
          <Card title={t('sp.meter', { n: meter.percent })}>
            <div className="card__body stack" data-testid="shop-profile-meter">
              <div className="meter" role="progressbar" aria-label={t('nav.shopProfile')} aria-valuenow={meter.percent} aria-valuemin={0} aria-valuemax={100}>
                <span className="meter__fill" style={{ width: `${meter.percent}%` }} />
              </div>
              {meter.missing.length ? (
                <p className="card__hint">
                  {t('sp.missing')} {meter.missing.map((item) => t(ITEM_LABEL[item])).join(' · ')}
                </p>
              ) : (
                <p className="card__hint">{t('sp.complete')}</p>
              )}
            </div>
          </Card>
        ) : null}
        {error ? <ErrorState error={error} /> : null}
        {shown ? (
          <Card title={t('sp.images')}>
            <div className="card__body profileimages">
              <div className="profileimages__cover" style={shown.cover_url ? { backgroundImage: `url(${shown.cover_url})` } : undefined}>
                {shown.logo_url ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img className="profileimages__logo" src={shown.logo_url} alt="" width={72} height={72} />
                ) : (
                  <span className="profileimages__logo profileimages__logo--empty" aria-hidden="true">
                    {(shown.public_name ?? '?').slice(0, 1).toUpperCase()}
                  </span>
                )}
              </div>
              {editable ? (
                <div className="chiprow">
                  <label className="btn btn--sm">
                    {t('sp.uploadLogo')}
                    <input type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={(event) => void image('logo', event.target.files?.[0])} />
                  </label>
                  <label className="btn btn--sm">
                    {t('sp.uploadCover')}
                    <input type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={(event) => void image('cover', event.target.files?.[0])} />
                  </label>
                  <span className="card__hint">{t('sp.imageHint')}</span>
                </div>
              ) : null}
            </div>
          </Card>
        ) : null}
        {form ? (
          <Card title={t('sp.details')}>
            <form className="form card__body" onSubmit={(event) => void save(event)} data-testid="shop-profile-form">
              <fieldset disabled={!editable} className="formgrid">
                <label className="field">
                  <span className="field__label">{t('sp.name')}</span>
                  <input className="input" value={form.public_name} onChange={set('public_name')} maxLength={120} />
                </label>
                <label className="field">
                  <span className="field__label">{t('sp.category')}</span>
                  {/* The network's categories by name; what a shop typed before stays until it picks one. */}
                  <select className="select" value={category} onChange={set('shop_category')}>
                    <option value="">{t('sp.categoryPick')}</option>
                    {category && !kinds.some((item) => item.slug === category) ? (
                      <option value={category}>{categoryText(category, locale)}</option>
                    ) : null}
                    {kinds.map((item) => (
                      <option key={item.slug} value={item.slug}>
                        {locale === 'bn' ? item.name_bn : item.name_en}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="field">
                  <span className="field__label">{t('sp.aboutEn')}</span>
                  <textarea className="input" rows={3} value={form.about_en} onChange={set('about_en')} maxLength={1000} />
                </label>
                <label className="field">
                  <span className="field__label">{t('sp.aboutBn')}</span>
                  <textarea className="input" rows={3} value={form.about_bn} onChange={set('about_bn')} maxLength={1000} lang="bn" />
                </label>
                <label className="field">
                  <span className="field__label">{t('sp.city')}</span>
                  <input className="input" value={form.city} onChange={set('city')} maxLength={80} />
                </label>
                <label className="field">
                  <span className="field__label">{t('sp.facebook')}</span>
                  <input className="input" value={form.facebook_page} onChange={set('facebook_page')} maxLength={200} placeholder="https://facebook.com/yourshop" />
                </label>
                <label className="field">
                  <span className="field__label">{t('sp.website')}</span>
                  <input className="input" value={form.website} onChange={set('website')} maxLength={200} placeholder="https://" />
                </label>
                <label className="field">
                  <span className="field__label">{t('sp.phone')}</span>
                  <input
                    className="input"
                    type="tel"
                    inputMode="tel"
                    autoComplete="tel"
                    value={phone}
                    onChange={(event) => setPhone(event.target.value)}
                    maxLength={20}
                    placeholder="01XXXXXXXXX"
                    data-testid="shop-profile-phone"
                  />
                  {shown?.whatsapp_set ? <span className="field__hint">{t('sp.phoneSet')}</span> : null}
                </label>
              </fieldset>
              {editable ? (
                <div className="chiprow">
                  <button type="submit" className="btn btn--primary" disabled={busy} data-testid="shop-profile-save">
                    {t('sp.save')}
                  </button>
                  {saved ? (
                    <span className="notice notice--good" role="status">
                      {t('sp.saved')}
                    </span>
                  ) : null}
                </div>
              ) : null}
            </form>
          </Card>
        ) : null}
      </div>
    </>
  );
}
