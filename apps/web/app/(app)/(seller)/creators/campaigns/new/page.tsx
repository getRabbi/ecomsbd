'use client';

import { useRouter } from 'next/navigation';
import { useMemo, useState } from 'react';

import { toast } from '@/components/glass/toast';
import { AdPlacement, PositionField } from '@/components/hire/AdPlacement';
import { HiringNotice } from '@/components/hire/HiringNotice';
import { BudgetAdviceCard } from '@/components/hire/Intel';
import { TermsFields, type TermsDraft } from '@/components/hire/TermsFields';
import { PageHeader } from '@/components/shell';
import { Card, Chip, ErrorState } from '@/components/ui';
import { api, ApiError } from '@/lib/api';
import { count, dateLine, formatName, platformName } from '@/lib/channel';
import { buildTerms, type HireFormat } from '@/lib/hire';
import {
  briefOf, commissionOnly, dhakaToday, draftTooEarly, emptyWizard, fromTemplate, OBJECTIVES, SETTLE_DAYS, stepProblems,
  WIZARD_STEPS, type CampaignTemplate, type CampaignView, type HiringState, type WizardState,
} from '@/lib/hire-work';
import type { BudgetAdvice } from '@/lib/hire-intel';
import type { StringKey } from '@/lib/i18n';
import { exposureShare, PLACEMENTS, type PlacementPosition } from '@/lib/placements';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

interface BriefDraft {
  title: string;
  key_messages: string[];
  hooks: string[];
  dos: string[];
  donts: string[];
  cta_bn: string;
  hashtags: string[];
}

/** V6 WP-H2.5: the seller's 5-step campaign wizard (spec §7): product → goal →
 * format and platforms → budget and pricing → brief (AI draft), then publish. */
export default function NewHireCampaignPage() {
  const { t, locale } = useSession();
  const router = useRouter();
  const today = useMemo(() => dhakaToday(), []);
  const [state, setState] = useState<WizardState>(() => emptyWizard(today));
  const [step, setStep] = useState(0);
  const [fixed, setFixed] = useState<TermsDraft>({ model: 'FLAT', amounts: {} });
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [aiOff, setAiOff] = useState(false);
  // The budget step's answer, so the format step can show the views it found.
  const [advice, setAdvice] = useState<BudgetAdvice | null>(null);
  const templates = useApi<{ items: CampaignTemplate[] }>('/hire/campaigns/templates');
  const formats = useApi<{ items: (HireFormat & { name_en: string; name_bn: string; publishes: boolean })[] }>(
    '/hire/campaigns/formats',
  );
  const categories = useApi<{ items: { slug: string; name_en: string; name_bn: string }[] }>('/market/categories');
  const hiring = useApi<HiringState>('/hire/campaigns/hiring').data;
  const products = useApi<{ items: { id: string; name: string }[] }>('/products', { limit: 50 });

  const set = (changes: Partial<WizardState>) => setState((s) => ({ ...s, ...changes }));
  const format = formats.data?.items.find((f) => f.code === state.format);
  const withFixed: WizardState = { ...state, fixedTerms: buildTerms(fixed.model, fixed.amounts, null) };
  const problems = stepProblems(withFixed, step, today, (format?.platforms.length ?? 1) > 0);
  const last = step === WIZARD_STEPS.length - 1;
  // Commission only costs nothing up front: a shop that cannot pay for a hire yet may still use it.
  const free = commissionOnly(state.pricingMode === 'BIDDING' ? state.pricingModels : [withFixed.fixedTerms?.model]);
  const exposure = exposureShare(state.format);
  const views =
    advice?.format === state.format && advice.platforms.join() === state.platforms.join() ? advice.views : null;
  const models = format ? format.pricing.filter((m) => m !== 'HYBRID') : ['FLAT'];

  async function aiDraft() {
    if (!state.productId) return;
    setError(null);
    try {
      const answer = await api.post<{ available: boolean; draft?: BriefDraft }>('/ai/brief', {
        product_id: state.productId,
        objective: state.objective,
        formats: state.format ? [state.format] : [],
        platforms: state.platforms,
      });
      if (!answer.available || !answer.draft) {
        setAiOff(true);
        return;
      }
      const d = answer.draft;
      set({
        title: state.title || d.title,
        keyMessages: [...d.key_messages, ...d.hooks, d.cta_bn, d.hashtags.join(' ')].join('\n'),
        dos: d.dos.join('\n'),
        donts: d.donts.join('\n'),
      });
    } catch (caught) {
      setError(caught);
    }
  }

  async function save(publish: boolean) {
    setBusy(true);
    setError(null);
    try {
      const made = await api.post<CampaignView>('/hire/campaigns', briefOf(withFixed, locale));
      if (publish) {
        try {
          await api.post(`/hire/campaigns/${made.id}/publish`);
        } catch (refused) {
          // The draft is saved: say why it is not out, and open that draft.
          toast(refused instanceof ApiError ? refused.message : t('err.offline'));
        }
      }
      router.push(`/creators/campaigns/${made.id}`);
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  const toggle = (list: string[], value: string) =>
    list.includes(value) ? list.filter((v) => v !== value) : [...list, value];
  return (
    <>
      <PageHeader title={t('hire.w.newCampaign')} subtitle={t('hire.w.disclosure')} />
      <div className="content">
        <div className="toolbar">
          {WIZARD_STEPS.map((name, index) => (
            <Chip key={name} label={`${index + 1}. ${t(`hire.w.step.${name}` as StringKey)}`} tone={index === step ? 'good' : 'neutral'} />
          ))}
        </div>
        {error ? <ErrorState error={error} /> : null}
        {free ? null : <HiringNotice hiring={hiring} />}
        <Card title={t(`hire.w.step.${WIZARD_STEPS[step]}` as StringKey)}>
          {step === 0 ? (
            <div className="grid2">
              <label className="field">
                <span className="field__label">{t('hire.w.template')}</span>
                <select
                  value={state.template ?? ''}
                  onChange={(e) => {
                    const chosen = templates.data?.items.find((x) => x.key === e.target.value);
                    setState((s) => (chosen ? fromTemplate(s, chosen, locale) : { ...s, template: null }));
                  }}
                >
                  <option value="">{t('hire.w.noTemplate')}</option>
                  {(templates.data?.items ?? []).map((x) => (
                    <option key={x.key} value={x.key}>{locale === 'bn' ? x.name_bn : x.name_en}</option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span className="field__label">{t('hire.w.title')}</span>
                <input value={state.title} maxLength={120} onChange={(e) => set({ title: e.target.value })} />
              </label>
              <label className="field">
                <span className="field__label">{t('hire.w.category')}</span>
                <select value={state.category} onChange={(e) => set({ category: e.target.value })}>
                  <option value="" />
                  {(categories.data?.items ?? []).map((c) => (
                    <option key={c.slug} value={c.slug}>{locale === 'bn' ? c.name_bn : c.name_en}</option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span className="field__label">{t('hire.w.product')}</span>
                <select value={state.productId} onChange={(e) => set({ productId: e.target.value })}>
                  <option value="" />
                  {(products.data?.items ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select>
              </label>
            </div>
          ) : null}
          {step === 1 ? (
            <div className="stack">
              {OBJECTIVES.map((o) => (
                <label key={o} className="choice">
                  <input type="radio" checked={state.objective === o} onChange={() => set({ objective: o })} />{' '}
                  {t(`hire.w.objective.${o}` as StringKey)}
                </label>
              ))}
            </div>
          ) : null}
          {step === 2 ? (
            <div className="grid2">
              <label className="field">
                <span className="field__label">{t('hire.rc.format')}</span>
                <select value={state.format} onChange={(e) => set({ format: e.target.value, position: '', platforms: [] })}>
                  <option value="" />
                  {(formats.data?.items ?? []).map((f) => (
                    <option key={f.code} value={f.code}>{formatName(f.code, locale)}</option>
                  ))}
                </select>
              </label>
              <div className="field">
                <span className="field__label">{t('hire.w.platforms')}</span>
                {(format?.platforms ?? []).map((p) => (
                  <label key={p} className="choice">
                    <input
                      type="checkbox"
                      checked={state.platforms.includes(p)}
                      onChange={() => set({ platforms: toggle(state.platforms, p) })}
                    />{' '}
                    {platformName(p)}
                  </label>
                ))}
              </div>
              {PLACEMENTS[state.format] ? (
                <div className="stack">
                  <PositionField format={state.format} value={state.position} onChange={(position) => set({ position })} />
                  <AdPlacement format={state.format} position={(state.position || null) as PlacementPosition | null} facts>
                    {exposure !== null ? <span>{t('hire.i.exposure', { pct: exposure })}</span> : null}
                    {views ? (
                      <span>
                        {t('hire.i.budgetViews')}:{' '}
                        {t('hire.i.span', {
                          low: count(views.p10, locale),
                          high: count(views.p90, locale),
                          mid: count(views.median, locale),
                        })}
                      </span>
                    ) : null}
                  </AdPlacement>
                </div>
              ) : null}
            </div>
          ) : null}
          {step === 3 ? (
            <div className="stack">
              <div className="grid2">
                {(['BIDDING', 'FIXED', 'SWARM'] as const).map((mode) => (
                  <label key={mode} className="choice">
                    <input type="radio" checked={state.pricingMode === mode} onChange={() => set({ pricingMode: mode })} />{' '}
                    {t(`hire.w.mode.${mode}` as StringKey)}
                  </label>
                ))}
              </div>
              {state.pricingMode === 'BIDDING' ? (
                <div className="field">
                  <span className="field__label">{t('hire.w.models')}</span>
                  {models.map((m) => (
                    <label key={m} className="choice">
                      <input
                        type="checkbox"
                        checked={state.pricingModels.includes(m)}
                        onChange={() => set({ pricingModels: toggle(state.pricingModels, m) })}
                      />{' '}
                      {t(`hire.model.${m}` as StringKey)}
                    </label>
                  ))}
                </div>
              ) : state.pricingMode === 'SWARM' ? (
                <>
                  <p className="muted">{t('hire.g.swarmHint')}</p>
                  <TermsFields models={['FLAT']} value={fixed} onChange={setFixed} />
                  <label className="field">
                    <span className="field__label">{t('hire.g.slots')}</span>
                    <input inputMode="numeric" value={state.slots} onChange={(e) => set({ slots: e.target.value })} />
                  </label>
                </>
              ) : (
                <TermsFields models={models} value={fixed} onChange={setFixed} />
              )}
              <div className="grid2">
                {state.pricingMode === 'SWARM' ? null : (<>
                <label className="field">
                  <span className="field__label">{t('hire.w.budget')}</span>
                  <input inputMode="numeric" value={state.budget} onChange={(e) => set({ budget: e.target.value })} />
                </label>
                <label className="field">
                  <span className="field__label">{t('hire.w.perCreator')}</span>
                  <input inputMode="numeric" value={state.perCreator} onChange={(e) => set({ perCreator: e.target.value })} />
                </label>
                </>)}
                <label className="field">
                  <span className="field__label">{t('hire.w.settleDays')}</span>
                  <select value={state.settleDays} onChange={(e) => set({ settleDays: Number(e.target.value) as 7 | 14 | 30 })}>
                    {SETTLE_DAYS.map((d) => <option key={d} value={d}>{d}</option>)}
                  </select>
                </label>
              </div>
              {state.pricingMode === 'SWARM' ? null : <BudgetAdviceCard state={state} onAdvice={setAdvice} />}
            </div>
          ) : null}
          {step === 4 ? (
            <div className="stack">
              <button type="button" className="btn" disabled={!state.productId} onClick={() => void aiDraft()}>
                {t('hire.w.aiBrief')}
              </button>
              {aiOff ? <p className="muted">{t('hire.w.aiOff')}</p> : null}
              {(['keyMessages', 'dos', 'donts'] as const).map((key) => (
                <label key={key} className="field">
                  <span className="field__label">{t(`hire.w.${key}` as StringKey)}</span>
                  <textarea rows={4} value={state[key]} onChange={(e) => set({ [key]: e.target.value })} />
                </label>
              ))}
              <div className="grid2">
                {(['applyUntil', 'draftDue', 'publishFrom', 'publishUntil'] as const).map((key) => (
                  <label key={key} className="field">
                    <span className="field__label">{t(`hire.w.${key}` as StringKey)}</span>
                    <input type="date" value={state[key]} min={today} onChange={(e) => set({ [key]: e.target.value })} />
                  </label>
                ))}
                <label className="field">
                  <span className="field__label">{t('hire.w.visibility')}</span>
                  <select value={state.visibility} onChange={(e) => set({ visibility: e.target.value as WizardState['visibility'] })}>
                    {(['PUBLIC', 'INVITE_ONLY'] as const).map((v) => (
                      <option key={v} value={v}>{t(`hire.w.visibility.${v}` as StringKey)}</option>
                    ))}
                  </select>
                </label>
                <label className="field">
                  <span className="field__label">{t('hire.w.minLevel')}</span>
                  <select value={state.minLevel} onChange={(e) => set({ minLevel: Number(e.target.value) })}>
                    {[1, 2, 3, 4].map((l) => <option key={l} value={l}>{l}</option>)}
                  </select>
                </label>
              </div>
            </div>
          ) : null}
          {last && !free && hiring?.hire_from && draftTooEarly(state.draftDue, hiring) ? (
            <p className="notice notice--warn">
              {t('hire.w.draftTooEarly', { date: dateLine(hiring.hire_from, locale) })}
            </p>
          ) : null}
          {problems.map((p) => (
            <p key={p} className="notice notice--warn">{t(`hire.w.problem.${p}` as StringKey)}</p>
          ))}
          <div className="toolbar">
            {step > 0 ? (
              <button type="button" className="btn" onClick={() => setStep(step - 1)}>{t('hire.w.back')}</button>
            ) : null}
            {!last ? (
              <button type="button" className="btn btn--primary" disabled={problems.length > 0} onClick={() => setStep(step + 1)}>
                {t('hire.w.next')}
              </button>
            ) : (
              <>
                <button type="button" className="btn" disabled={busy || problems.length > 0} onClick={() => void save(false)}>
                  {t('hire.w.saveDraft')}
                </button>
                <button type="button" className="btn btn--primary" disabled={busy || problems.length > 0} onClick={() => void save(true)}>
                  {t('hire.w.publish')}
                </button>
              </>
            )}
          </div>
        </Card>
      </div>
    </>
  );
}
