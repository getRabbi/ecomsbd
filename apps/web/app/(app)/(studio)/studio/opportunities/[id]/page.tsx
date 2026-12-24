'use client';

import Link from 'next/link';
import { use, useEffect, useState } from 'react';

import { BriefLines } from '@/components/hire/BriefLines';
import { SwarmJoin } from '@/components/hire/Growth';
import { FairRange } from '@/components/hire/Intel';
import { TermsFields, type TermsDraft } from '@/components/hire/TermsFields';
import { useDiscoveryEvents } from '@/components/market/useDiscoveryEvents';
import { PageHeader } from '@/components/shell';
import { Card, Chip, ErrorState, LoadingBlock, Row } from '@/components/ui';
import { FeatureGate } from '@/components/network/Access';
import { api } from '@/lib/api';
import { dateLine, formatName, platformName, termsLine, type HireTerms } from '@/lib/channel';
import { buildTerms, paisaToTaka, splitList, TERM_FIELDS } from '@/lib/hire';
import { BRIEF_EVENTS } from '@/lib/hire-signals';
import { briefText, myBidActions, type BidView, type MyBidAction, type OpportunityView } from '@/lib/hire-work';
import type { StringKey } from '@/lib/i18n';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';
import { useShellParam } from '@/lib/use-shell-param';

/** V6 WP-H2.5: a brief, the bid sheet (or the application) and my bids on it. */
export default function OpportunityPage({ params }: { params: Promise<{ id: string }> }) {
  const id = useShellParam(use(params).id, '/studio/opportunities');
  return id ? (
    <FeatureGate feature="campaigns" title="nav.opportunities" creator>
      <Opportunity key={id} id={id} />
    </FeatureGate>
  ) : null;
}

function Opportunity({ id }: { id: string }) {
  const { t, locale } = useSession();
  const page = useApi<OpportunityView>(`/opportunities/${id}`);
  const [itemId, setItemId] = useState('');
  const [platform, setPlatform] = useState('');
  const [terms, setTerms] = useState<TermsDraft>({ model: 'FLAT', amounts: {} });
  const [delivery, setDelivery] = useState('');
  const [revisions, setRevisions] = useState(2);
  const [pitch, setPitch] = useState('');
  const [samples, setSamples] = useState('');
  const [editing, setEditing] = useState<BidView | null>(null);
  const [aiOff, setAiOff] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const { track, flush } = useDiscoveryEvents(BRIEF_EVENTS);
  const loaded = page.data !== null && page.data !== undefined;
  useEffect(() => {
    if (!loaded) return;
    track({ type: 'open', campaign_id: id, surface: 'opportunities' });
    flush();
  }, [flush, id, loaded, track]);

  if (page.error) return <ErrorState error={page.error} onRetry={page.reload} />;
  if (!page.data) return <LoadingBlock rows={4} columns={2} />;
  const o = page.data;
  const brief = o.brief as Record<string, unknown> & {
    title?: string;
    pricing_mode?: string;
    pricing_models?: string[];
    fixed_terms?: HireTerms | null;
    timeline?: Record<string, string>;
  };
  const fixed = brief.pricing_mode === 'FIXED';
  const swarm = o.swarm ?? null;
  const items = o.items ?? [];
  const item = items.find((i) => i.id === (editing?.item_id ?? itemId)) ?? items[0];
  const models = (brief.pricing_models ?? []).filter((m) => m in TERM_FIELDS);
  const priced = fixed ? null : buildTerms(terms.model, terms.amounts, null);
  const ready = pitch.trim().length >= 10 && (fixed || priced !== null) && (!item?.platforms.length || platform);

  async function run(work: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await work();
      page.reload();
      return true;
    } catch (caught) {
      setError(caught);
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function aiPitch() {
    setError(null);
    try {
      const answer = await api.post<{ available: boolean; draft?: { pitch: string; sample_urls: string[] } }>(
        '/ai/pitch',
        { campaign_id: id, item_id: item?.id ?? null },
      );
      if (!answer.available || !answer.draft) return setAiOff(true);
      setPitch(answer.draft.pitch);
      if (answer.draft.sample_urls.length) setSamples(answer.draft.sample_urls.join('\n'));
    } catch (caught) {
      setError(caught);
    }
  }

  function edit(bid: BidView) {
    setEditing(bid);
    setItemId(bid.item_id);
    setPlatform(bid.platform ?? '');
    setTerms({
      model: bid.terms.model,
      amounts: Object.fromEntries((TERM_FIELDS[bid.terms.model] ?? []).map((f) => [f, paisaToTaka(bid.terms[f])])),
    });
    setDelivery(bid.delivery_date);
    setRevisions(bid.revisions);
    setPitch(bid.pitch);
    setSamples(bid.samples.join('\n'));
  }

  async function submit() {
    const body = {
      ...(fixed ? {} : { terms: priced }),
      delivery_date: delivery || null,
      revisions,
      pitch,
      samples: splitList(samples),
    };
    const done = editing
      ? await run(() => api.patch(`/opportunities/bids/${editing.id}`, body))
      : await run(() =>
          api.post(`/opportunities/${id}/bids`, { ...body, item_id: item?.id, platform: platform || null }),
        );
    if (done) setEditing(null);
  }

  async function myAction(bid: BidView, action: MyBidAction) {
    if (action === 'edit') return edit(bid);
    if (action === 'withdraw') return run(() => api.post(`/opportunities/bids/${bid.id}/withdraw`));
    return run(() => api.post(`/opportunities/bids/${bid.id}/counter`, { accept: action === 'acceptCounter' }));
  }

  const mine = o.my_bids ?? [];
  const asked = briefText(brief);
  const canBid = !swarm && o.accepting && o.reasons.length === 0;
  return (
    <>
      <PageHeader title={brief.title ?? t('hire.w.opportunities')} subtitle={t('hire.w.opportunitiesHint')} />
      <div className="content">
        {error ? <ErrorState error={error} /> : null}
        <Card>
          {asked ? <BriefLines brief={asked} /> : null}
          {fixed && brief.fixed_terms ? <Row label={t('hire.w.fixedAt', { terms: termsLine(brief.fixed_terms, locale) })} value="" /> : null}
          {brief.timeline?.draft_due ? (
            <Row label={t('hire.w.draftDue')} value={dateLine(brief.timeline.draft_due, locale)} />
          ) : null}
          <p className="muted">{t('hire.w.disclosure')}</p>
          <div className="toolbar">
            {o.reasons.map((r) => (
              <Chip key={r} label={t(`hire.w.reason.${r}` as StringKey)} tone="warn" />
            ))}
          </div>
          {o.reasons.includes('PROTECTED_ONLY') && !mine.length ? (
            <p className="notice notice--warn">
              <span>
                {t('hire.w.protectedOnly')} <Link href="/studio/level">{t('hire.w.seeLevel')}</Link>
              </span>
            </p>
          ) : null}
        </Card>

        {swarm ? (
          <SwarmJoin
            campaignId={id}
            swarm={swarm}
            accepting={o.accepting}
            reasons={o.reasons}
            platforms={items[0]?.platforms ?? []}
            mySlot={o.my_slot}
            onJoined={page.reload}
          />
        ) : null}

        {mine.length ? (
          <Card title={t('hire.w.myBids')}>
            {mine.map((bid) => (
              <div key={bid.id} className="stack">
                <Row label={termsLine(bid.terms, locale)} value={<Chip label={t(`hire.w.bidState.${bid.state}` as StringKey)} />} />
                {bid.counter ? (
                  <p className="notice notice--warn">
                    {t('hire.w.counterFrom', { terms: termsLine(bid.counter.terms, locale) })}
                    {bid.counter.message ? ` — ${bid.counter.message}` : ''}
                  </p>
                ) : null}
                <div className="toolbar">
                  {myBidActions(bid, o.accepting).map((action) => (
                    <button key={action} type="button" className="btn" disabled={busy} onClick={() => void myAction(bid, action)}>
                      {t(`hire.w.action.${action}` as StringKey)}
                    </button>
                  ))}
                </div>
              </div>
            ))}
          </Card>
        ) : null}

        {canBid || editing ? (
          <Card title={t(fixed ? 'hire.w.applySheet' : 'hire.w.bidSheet')}>
            <div className="grid2">
              <label className="field">
                <span className="field__label">{t('hire.w.item')}</span>
                <select value={item?.id ?? ''} disabled={Boolean(editing)} onChange={(e) => setItemId(e.target.value)}>
                  {items.map((i) => <option key={i.id} value={i.id}>{formatName(i.format, locale)}</option>)}
                </select>
              </label>
              {item?.platforms.length ? (
                <label className="field">
                  <span className="field__label">{t('hire.rc.platform')}</span>
                  <select value={platform} disabled={Boolean(editing)} onChange={(e) => setPlatform(e.target.value)}>
                    <option value="" />
                    {item.platforms.map((p) => <option key={p} value={p}>{platformName(p)}</option>)}
                  </select>
                </label>
              ) : null}
              <label className="field">
                <span className="field__label">{t('hire.w.deliveryDate')}</span>
                <input type="date" value={delivery} max={brief.timeline?.draft_due?.slice(0, 10)} onChange={(e) => setDelivery(e.target.value)} />
              </label>
              <label className="field">
                <span className="field__label">{t('hire.rc.revisions')}</span>
                <select value={revisions} onChange={(e) => setRevisions(Number(e.target.value))}>
                  {[0, 1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n}</option>)}
                </select>
              </label>
            </div>
            {fixed || !platform ? null : <FairRange campaignId={id} itemId={item?.id} platform={platform} />}
            {fixed ? null : <TermsFields models={models.length ? models : ['FLAT']} value={terms} onChange={setTerms} />}
            <label className="field">
              <span className="field__label">{t('hire.w.pitch')}</span>
              <textarea rows={5} maxLength={1000} value={pitch} onChange={(e) => setPitch(e.target.value)} />
            </label>
            <button type="button" className="btn" onClick={() => void aiPitch()}>{t('hire.w.aiPitch')}</button>
            {aiOff ? <p className="muted">{t('hire.w.aiOff')}</p> : null}
            <label className="field">
              <span className="field__label">{t('hire.w.samples')}</span>
              <textarea rows={3} value={samples} onChange={(e) => setSamples(e.target.value)} />
            </label>
            <button type="button" className="btn btn--primary" disabled={busy || !ready} onClick={() => void submit()}>
              {t(editing ? 'hire.w.action.edit' : fixed ? 'hire.w.submitApply' : 'hire.w.submitBid')}
            </button>
          </Card>
        ) : null}
      </div>
    </>
  );
}
