'use client';

import { useState } from 'react';

import { PageHeader } from '@/components/shell';
import { Card, ErrorState, LoadingBlock } from '@/components/ui';
import { api } from '@/lib/api';
import { formatName, platformName } from '@/lib/channel';
import {
  buildTerms, LICENCES, packageModels, paisaToTaka, splitList, TERM_FIELDS,
  type HireFormat, type HireSettingsView, type MediaKitForm, type RateCardView,
} from '@/lib/hire';
import type { StringKey } from '@/lib/i18n';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

interface Draft {
  key: string;
  id?: string;
  format: string;
  platform: string | null;
  title: string;
  model: string;
  amounts: Record<string, string>;
  licence: string | null;
  days: string;
  revisions: string;
  extras: Record<string, number | undefined>;
  threshold?: unknown;
}

/** V6 WP-H1.3: rate card, availability and media kit in the Studio (spec §3.1). */
export default function StudioRateCardPage() {
  const { t } = useSession();
  const card = useApi<RateCardView>('/rate-card');
  const formats = useApi<{ items: HireFormat[] }>('/hire-formats');
  const settings = useApi<HireSettingsView>('/hire-settings');
  const kit = useApi<MediaKitForm>('/media-kit');
  const failed = card.error ?? formats.error ?? settings.error ?? kit.error;
  return (
    <>
      <PageHeader title={t('hire.rc.title')} subtitle={t('hire.rc.subtitle')} />
      <div className="content">
        {failed ? <ErrorState error={failed} onRetry={card.reload} /> : null}
        {!card.data && !failed ? <LoadingBlock rows={4} columns={2} /> : null}
        {card.data && formats.data ? (
          <RateCardEditor
            key={`card-${card.data.version}`}
            card={card.data}
            formats={formats.data.items}
            onSaved={card.reload}
          />
        ) : null}
        <div className="grid2">
          {settings.data ? (
            <SettingsForm key={JSON.stringify(settings.data)} initial={settings.data} onSaved={settings.reload} />
          ) : null}
          {kit.data ? <MediaKitEditor key={JSON.stringify(kit.data)} initial={kit.data} onSaved={kit.reload} /> : null}
        </div>
      </div>
    </>
  );
}

function RateCardEditor({
  card, formats, onSaved,
}: { card: RateCardView; formats: HireFormat[]; onSaved: () => void }) {
  const { t, locale } = useSession();
  const [published, setPublished] = useState(card.published);
  const [noteEn, setNoteEn] = useState(card.note_en ?? '');
  const [noteBn, setNoteBn] = useState(card.note_bn ?? '');
  const [error, setError] = useState<unknown>(null);
  const [message, setMessage] = useState<'invalid' | null>(null);
  const [drafts, setDrafts] = useState<Draft[]>(() =>
    card.packages.map((p) => ({
      key: p.id,
      id: p.id,
      format: p.format,
      platform: p.platform,
      title: p.title ?? '',
      model: p.terms.model,
      amounts: Object.fromEntries((TERM_FIELDS[p.terms.model] ?? []).map((f) => [f, paisaToTaka(p.terms[f])])),
      licence: typeof p.terms.licence === 'string' ? p.terms.licence : null,
      days: String(p.delivery_days),
      revisions: String(p.revisions),
      extras: p.extras,
      threshold: p.terms.threshold_views,
    })),
  );
  const byCode = new Map(formats.map((f) => [f.code, f]));
  const usable = formats.filter((f) => f.code !== 'BUNDLE' && f.pricing.some((m) => m in TERM_FIELDS));

  function change(key: string, changes: Partial<Draft>) {
    setMessage(null);
    setDrafts((rows) => rows.map((row) => (row.key === key ? { ...row, ...changes } : row)));
  }

  function setFormat(key: string, code: string, platform: string | null) {
    const format = byCode.get(code)!;
    const models = packageModels(format, platform);
    const current = drafts.find((d) => d.key === key);
    change(key, {
      format: code,
      platform,
      days: code === current?.format ? current.days : String(format.sla_days),
      model: current && models.includes(current.model) ? current.model : models[0]!,
      licence: format.licensed ? (current?.licence ?? 'ORGANIC_90D') : null,
    });
  }

  function add() {
    const format = byCode.get('SHORT_VIDEO') ?? usable[0]!;
    const platform = format.platforms.includes('youtube') ? 'youtube' : (format.platforms[0] ?? null);
    setDrafts((rows) => [
      ...rows,
      {
        key: `new-${rows.length}-${Date.now()}`, format: format.code, platform, title: '', model: 'FLAT', amounts: {},
        licence: null, days: String(format.sla_days), revisions: '2', extras: {},
      },
    ]);
  }

  async function save() {
    setError(null);
    const packages = [];
    for (const d of drafts) {
      const terms = buildTerms(d.model, d.amounts, d.licence);
      if (!terms || !(Number(d.days) >= 1)) {
        setMessage('invalid');
        return;
      }
      if (d.model === 'FLAT_PLUS_CPM' && typeof d.threshold === 'number') terms.threshold_views = d.threshold;
      packages.push({
        ...(d.id ? { id: d.id } : {}),
        format: d.format,
        platform: d.platform,
        title: d.title.trim() || null,
        terms,
        delivery_days: Number(d.days),
        revisions: Number(d.revisions) || 0,
        extras: d.extras,
      });
    }
    try {
      await api.put('/rate-card', {
        published, note_en: noteEn.trim() || null, note_bn: noteBn.trim() || null, packages,
      });
      onSaved();
    } catch (caught) {
      setError(caught);
    }
  }

  return (
    <Card title={t('hire.rc.title')}>
      {error ? <ErrorState error={error} /> : null}
      {message === 'invalid' ? <div className="notice notice--bad">{t('hire.rc.invalid')}</div> : null}
      {card.version > 1 && !message && !error ? <p className="muted">{t('hire.rc.saved')}</p> : null}
      {drafts.map((d) => {
        const format = byCode.get(d.format)!;
        return (
          <fieldset key={d.key} className="notice" style={{ flexWrap: 'wrap' }}>
            <div className="grid2" style={{ flex: '1 1 240px' }}>
              <label className="field">
                <span className="field__label">{t('hire.rc.format')}</span>
                <select
                  value={d.format}
                  onChange={(e) => setFormat(d.key, e.target.value, byCode.get(e.target.value)!.platforms[0] ?? null)}
                >
                  {usable.map((f) => (
                    <option key={f.code} value={f.code}>{formatName(f.code, locale)}</option>
                  ))}
                </select>
              </label>
              {format.platforms.length ? (
                <label className="field">
                  <span className="field__label">{t('hire.rc.platform')}</span>
                  <select value={d.platform ?? ''} onChange={(e) => setFormat(d.key, d.format, e.target.value)}>
                    {format.platforms.map((p) => (
                      <option key={p} value={p}>{platformName(p)}</option>
                    ))}
                  </select>
                </label>
              ) : null}
              <label className="field">
                <span className="field__label">{t('hire.rc.name')}</span>
                <input value={d.title} maxLength={120} onChange={(e) => change(d.key, { title: e.target.value })} />
              </label>
              <label className="field">
                <span className="field__label">{t('hire.rc.model')}</span>
                <select value={d.model} onChange={(e) => change(d.key, { model: e.target.value })}>
                  {packageModels(format, d.platform).map((m) => (
                    <option key={m} value={m}>{t(`hire.model.${m}` as StringKey)}</option>
                  ))}
                </select>
              </label>
              {(TERM_FIELDS[d.model] ?? []).map((f) => (
                <label key={f} className="field">
                  <span className="field__label">{t(`hire.term.${f}` as StringKey)}</span>
                  <input
                    inputMode="decimal"
                    value={d.amounts[f] ?? ''}
                    onChange={(e) => change(d.key, { amounts: { ...d.amounts, [f]: e.target.value } })}
                  />
                </label>
              ))}
              {format.licensed ? (
                <label className="field">
                  <span className="field__label">{t('hire.rc.licence')}</span>
                  <select value={d.licence ?? ''} onChange={(e) => change(d.key, { licence: e.target.value })}>
                    {LICENCES.map((l) => (
                      <option key={l} value={l}>{t(`hire.licence.${l}`)}</option>
                    ))}
                  </select>
                </label>
              ) : null}
              <label className="field">
                <span className="field__label">{t('hire.rc.days')}</span>
                <input type="number" min={1} max={60} value={d.days} onChange={(e) => change(d.key, { days: e.target.value })} />
              </label>
              <label className="field">
                <span className="field__label">{t('hire.rc.revisions')}</span>
                <input
                  type="number"
                  min={0}
                  max={5}
                  value={d.revisions}
                  onChange={(e) => change(d.key, { revisions: e.target.value })}
                />
              </label>
            </div>
            <button
              className="btn btn--ghost btn--sm"
              type="button"
              onClick={() => setDrafts((rows) => rows.filter((r) => r.key !== d.key))}
            >
              {t('hire.rc.remove')}
            </button>
          </fieldset>
        );
      })}
      <button className="btn" type="button" onClick={add} disabled={drafts.length >= 20}>{t('hire.rc.add')}</button>
      <div className="grid2">
        <label className="field">
          <span className="field__label">{t('hire.rc.note')}</span>
          <input value={noteEn} maxLength={300} onChange={(e) => setNoteEn(e.target.value)} />
        </label>
        <label className="field">
          <span className="field__label">{t('hire.rc.noteBn')}</span>
          <input value={noteBn} maxLength={300} onChange={(e) => setNoteBn(e.target.value)} />
        </label>
      </div>
      <label className="choice">
        <input type="checkbox" checked={published} onChange={(e) => setPublished(e.target.checked)} /> {t('hire.rc.publish')}
      </label>
      <button className="btn btn--primary" type="button" onClick={() => void save()}>{t('hire.rc.save')}</button>
    </Card>
  );
}

function SettingsForm({ initial, onSaved }: { initial: HireSettingsView; onSaved: () => void }) {
  const { t } = useSession();
  const [max, setMax] = useState(String(initial.max_active_hires));
  const [status, setStatus] = useState(initial.availability_status);
  const [until, setUntil] = useState(initial.available_from?.slice(0, 10) ?? '');
  const [adult, setAdult] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function save() {
    setError(null);
    try {
      await api.patch('/hire-settings', {
        max_active_hires: Number(max),
        availability_status: status,
        ...(status === 'BUSY' && until ? { available_from: `${until}T00:00:00+06:00` } : {}),
        ...(adult ? { adult_attested: true } : {}),
      });
      onSaved();
    } catch (caught) {
      setError(caught);
    }
  }

  return (
    <Card title={t('hire.set.title')}>
      {error ? <ErrorState error={error} /> : null}
      <label className="field">
        <span className="field__label">{t('hire.set.status')}</span>
        <select value={status} onChange={(e) => setStatus(e.target.value as HireSettingsView['availability_status'])}>
          {(['OPEN', 'BUSY', 'CLOSED'] as const).map((s) => (
            <option key={s} value={s}>{t(`hire.set.${s}`)}</option>
          ))}
        </select>
      </label>
      {status === 'BUSY' ? (
        <label className="field">
          <span className="field__label">{t('hire.set.until')}</span>
          <input type="date" value={until} onChange={(e) => setUntil(e.target.value)} required />
        </label>
      ) : null}
      <label className="field">
        <span className="field__label">{t('hire.set.max')}</span>
        <input type="number" min={1} max={20} value={max} onChange={(e) => setMax(e.target.value)} />
      </label>
      {initial.adult_attested_at ? (
        <p className="muted">{t('hire.set.adultDone')}</p>
      ) : (
        <label className="choice">
          <input type="checkbox" checked={adult} onChange={(e) => setAdult(e.target.checked)} /> {t('hire.set.adult')}
        </label>
      )}
      <button className="btn btn--primary" type="button" onClick={() => void save()}>{t('hire.set.save')}</button>
    </Card>
  );
}

const KIT_FIELDS = [
  ['headline_en', 'hire.mk.headline'],
  ['headline_bn', 'hire.mk.headlineBn'],
  ['style_tags', 'hire.mk.styles'],
  ['brands', 'hire.mk.brands'],
] as const;

function MediaKitEditor({ initial, onSaved }: { initial: MediaKitForm; onSaved: () => void }) {
  const { t } = useSession();
  const [form, setForm] = useState({
    published: initial.published,
    show_brands: initial.show_brands,
    headline_en: initial.headline_en ?? '',
    headline_bn: initial.headline_bn ?? '',
    brands: initial.brands.join(', '),
    style_tags: initial.style_tags.join(', '),
  });
  const [error, setError] = useState<unknown>(null);
  const set = (changes: Partial<typeof form>) => setForm((f) => ({ ...f, ...changes }));

  async function save() {
    setError(null);
    try {
      await api.put('/media-kit', {
        ...form,
        headline_en: form.headline_en.trim() || null,
        headline_bn: form.headline_bn.trim() || null,
        brands: splitList(form.brands),
        style_tags: splitList(form.style_tags),
      });
      onSaved();
    } catch (caught) {
      setError(caught);
    }
  }

  return (
    <Card title={t('hire.mk.title')}>
      {error ? <ErrorState error={error} /> : null}
      {KIT_FIELDS.map(([key, label]) => (
        <label key={key} className="field">
          <span className="field__label">{t(label)}</span>
          <input value={form[key]} onChange={(e) => set({ [key]: e.target.value })} />
        </label>
      ))}
      <label className="choice">
        <input type="checkbox" checked={form.show_brands} onChange={(e) => set({ show_brands: e.target.checked })} />{' '}
        {t('hire.mk.showBrands')}
      </label>
      <label className="choice">
        <input type="checkbox" checked={form.published} onChange={(e) => set({ published: e.target.checked })} />{' '}
        {t('hire.mk.publish')}
      </label>
      <button className="btn btn--primary" type="button" onClick={() => void save()}>{t('hire.mk.save')}</button>
    </Card>
  );
}
