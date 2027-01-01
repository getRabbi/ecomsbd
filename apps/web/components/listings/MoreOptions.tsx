'use client';

import type { ReactNode } from 'react';

import { useSums } from '@/components/studio/parts';
import { httpsUrlOk, PLATFORMS, type ListingDraft } from '@/lib/listings';
import type { StringKey } from '@/lib/i18n';
import { PROBLEM_ID } from '@/lib/seller-post';

import type { Category } from './ProductPart';

const PLATFORM: Record<string, string> = { FACEBOOK: 'Facebook', TIKTOK: 'TikTok', YOUTUBE: 'YouTube', INSTAGRAM: 'Instagram', WHATSAPP: 'WhatsApp' };
/** A wrong field in here opens the part, or nobody would see it. */
const FIELDS = ['tiers', 'url', 'video'];

const toggle = <T,>(list: T[], value: T) => (list.includes(value) ? list.filter((one) => one !== value) : [...list, value]);

/** Everything the seven steps asked and few shops need (D14): safe as it stands. */
export function MoreOptions({ d, set, categories, wrong, children }: { d: ListingDraft; set: (patch: Partial<ListingDraft>) => void; categories: Category[]; wrong?: string; children?: ReactNode }) {
  const { t, locale } = useSums();
  const percent = d.basis === 'PERCENT';
  return (
    <details className="sf-card sl-door sl-options" open={(wrong && FIELDS.includes(wrong)) || undefined} data-testid="more-options">
      <summary>
        <span>
          <b>{t('s.offer.more')}</b>
          <small>{t('s.post.moreHint')}</small>
        </span>
      </summary>
      <div className="sl-form">
        <h3>{t('s.post.opt.pay')}</h3>
        <div className="sl-chips" role="group" aria-label={t('s.post.opt.pay')}>
          <button type="button" aria-pressed={percent} onClick={() => set({ basis: 'PERCENT' })}>
            {t('ls.s3.pct')}
          </button>
          <button type="button" aria-pressed={!percent} onClick={() => set({ basis: 'FIXED' })}>
            {t('ls.s3.fixed')}
          </button>
        </div>
        <div className="sf-fields">
          {percent ? <Num label="s.post.opt.exact" decimals max={50} value={d.ratePct} onChange={(ratePct) => set({ ratePct })} /> : null}
          <Num label="ls.s3.discount" decimals max={30} value={d.discountPct} onChange={(discountPct) => set({ discountPct })} />
          <Num label="ls.s3.bonus" decimals value={d.bonusTaka} onChange={(bonusTaka) => set({ bonusTaka })} />
          <Num label="ls.s3.cap" decimals value={d.capTaka} onChange={(capTaka) => set({ capTaka })} />
          {percent ? (
            <>
              <Num label="ls.s3.tierAfter" field="tiers" wrong={wrong === 'tiers'} value={d.tierAfter} onChange={(tierAfter) => set({ tierAfter })} />
              <Num label="ls.s3.tierPct" decimals value={d.tierPct} onChange={(tierPct) => set({ tierPct })} />
              {d.moreTiers.flatMap((tier, index) => {
                const change = (patch: Partial<typeof tier>) => set({ moreTiers: d.moreTiers.map((row, at) => (at === index ? { ...row, ...patch } : row)) });
                return [
                  <Num key={`${index}a`} label="ls.s3.nextTier" value={tier.after} onChange={(after) => change({ after })} />,
                  <Num key={`${index}b`} label="ls.s3.tierPct" decimals value={tier.pct} onChange={(pct) => change({ pct })} />,
                ];
              })}
            </>
          ) : null}
        </div>

        <h3>{t('s.post.opt.who')}</h3>
        <div className="sf-field">
          <span>{t('ls.s4.niche')}</span>
          <div className="sl-chips">
            {categories.map((item) => (
              <button key={item.slug} type="button" aria-pressed={d.niches.includes(item.slug)} onClick={() => set({ niches: toggle(d.niches, item.slug).slice(0, 10) })}>
                {locale === 'bn' ? item.name_bn : item.name_en}
              </button>
            ))}
          </div>
        </div>
        <div className="sf-field">
          <span>{t('ls.s4.where')}</span>
          <div className="sl-chips">
            {PLATFORMS.map((platform) => (
              <button key={platform} type="button" aria-pressed={d.platforms.includes(platform)} onClick={() => set({ platforms: toggle(d.platforms, platform) })}>
                {PLATFORM[platform]}
              </button>
            ))}
          </div>
        </div>
        <div className="sf-fields">
          <Num label="ls.s4.followers" max={10_000_000} value={d.minFollowers} onChange={(minFollowers) => set({ minFollowers })} />
          <label className="sf-field">
            <span>{t('ls.s4.level')}</span>
            <select className="sf-input" value={d.minLevel} onChange={(event) => set({ minLevel: Number(event.target.value) })}>
              <option value={1}>{t('ls.s4.any')}</option>
              {[2, 3, 4].map((level) => (
                <option key={level} value={level}>
                  {level}+
                </option>
              ))}
            </select>
          </label>
          <Num label="ls.s4.max" max={10_000} value={d.maxCreators ?? 0} onChange={(most) => set({ maxCreators: most > 0 ? most : null })} />
          <label className="sf-field">
            <span>{t('ls.s4.ends')}</span>
            <input className="sf-input" type="date" value={d.endsAt} onChange={(event) => set({ endsAt: event.target.value })} />
          </label>
        </div>

        <h3>{t('s.post.opt.where')}</h3>
        <div className="sl-chips" role="group" aria-label={t('s.post.where')}>
          {(['WHATSAPP', 'WEBSITE'] as const).map((destination) => (
            // A second tap goes back to our own order page.
            <button key={destination} type="button" aria-pressed={d.destination === destination} onClick={() => set({ destination: d.destination === destination ? 'FORM' : destination })}>
              {t(`ls.dest.${destination}`)}
            </button>
          ))}
        </div>
        {d.destination === 'WHATSAPP' || d.destination === 'WEBSITE' ? <p className="sl-soft">{t(`ls.dest.${d.destination}.body`)}</p> : null}
        {d.destination === 'WEBSITE' ? (
          <label className="sf-field">
            <span>{t('ls.s5.url')}</span>
            <input
              className="sf-input"
              type="url"
              inputMode="url"
              value={d.destinationUrl}
              placeholder="https://"
              data-field="url"
              aria-invalid={d.destinationUrl || wrong === 'url' ? !httpsUrlOk(d.destinationUrl) : undefined}
              aria-describedby={wrong === 'url' ? PROBLEM_ID : undefined}
              onChange={(event) => set({ destinationUrl: event.target.value })}
            />
            <small className="sl-soft">{t('ls.s5.urlHint')}</small>
          </label>
        ) : null}

        <h3>{t('s.post.opt.words')}</h3>
        <div className="sf-fields">
          <label className="sf-field">
            <span>{t('ls.s6.do')}</span>
            <textarea className="sf-input" rows={3} maxLength={500} value={d.doText} onChange={(event) => set({ doText: event.target.value })} />
          </label>
          <label className="sf-field">
            <span>{t('ls.s6.dont')}</span>
            <textarea className="sf-input" rows={3} maxLength={500} value={d.dontText} onChange={(event) => set({ dontText: event.target.value })} />
          </label>
        </div>
        <label className="sf-field">
          <span>{t('ls.s6.tags')}</span>
          <input className="sf-input" value={d.hashtags} placeholder="#EidKurti" onChange={(event) => set({ hashtags: event.target.value })} />
        </label>
        {children}
      </div>
    </details>
  );
}

function Num({ label, value, onChange, decimals = false, max, field, wrong = false }: { label: StringKey; value: number; onChange: (value: number) => void; /** Taka and percentages may have two decimals; counts may not. */ decimals?: boolean; max?: number; field?: string; wrong?: boolean }) {
  const { t } = useSums();
  return (
    <label className="sf-field">
      <span>{t(label)}</span>
      <input
        className="sf-input"
        type="number"
        inputMode={decimals ? 'decimal' : 'numeric'}
        step={decimals ? 0.01 : 1}
        min={0}
        max={max}
        data-field={field}
        aria-invalid={wrong || undefined}
        aria-describedby={wrong ? PROBLEM_ID : undefined}
        value={value || ''}
        onChange={(event) => onChange(Math.min(max ?? Infinity, Math.max(0, Number(event.target.value) || 0)))}
      />
    </label>
  );
}
