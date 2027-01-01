'use client';

import { useState } from 'react';

import { PerformancePanel } from '@/components/tiktok/PerformancePanel';
import { Card, Chip, Row } from '@/components/ui';
import { api, ApiError, upload } from '@/lib/api';
import { dateLine } from '@/lib/channel';
import {
  API_PLATFORMS, clock, deliverActions, DISCLOSURE_HELP, disclosureSteps, FILE_FORMATS, MAX_IMAGES, parseClock, TIMED_FORMATS,
  type DeliverAction, type HireWithWork, type ImageRef, type Stamp,
} from '@/lib/hire-deliver';
import type { StringKey } from '@/lib/i18n';
import { money } from '@/lib/network';
import { useSession } from '@/lib/session';

interface StampRow {
  from: string;
  to: string;
  label: string;
}

const toRows = (stamps: readonly Stamp[]): StampRow[] =>
  stamps.map((s) => ({ from: clock(s.start_s), to: clock(s.end_s), label: s.label ?? '' }));

function toStamps(rows: readonly StampRow[]): Stamp[] | null {
  const out: Stamp[] = [];
  for (const row of rows) {
    const start = parseClock(row.from);
    const end = parseClock(row.to);
    if (start === null || end === null) return null;
    out.push({ start_s: start, end_s: end, label: row.label.trim() || null });
  }
  return out;
}

/** Presigned, short-lived image links from the API (drafts, screenshots). */
function Thumbs({ images }: { images: readonly ImageRef[] }) {
  if (!images.length) return null;
  return (
    <div className="toolbar">
      {images.map((image) =>
        image.url ? (
          <a key={image.key} href={image.url} target="_blank" rel="noreferrer">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={image.url} alt="" width={96} />
          </a>
        ) : null,
      )}
    </div>
  );
}

/**
 * V6 WP-H3.1: the hire page's draft and publish steps (spec §7): the creator hands in
 * a draft (a link or images, timestamps where the format needs them), the seller
 * approves or asks for changes, the creator publishes with the disclosure tick (or
 * hands over UGC files), the live check, the seller's confirmation.
 */
export function DeliverableCard({
  hire, busy, run, onError,
}: {
  hire: HireWithWork;
  busy: boolean;
  /** Whether it was saved: a refused form keeps what was typed. */
  run: (path: string, body?: unknown) => Promise<boolean>;
  onError: (error: unknown) => void;
}) {
  const { t, locale } = useSession();
  const work = hire.deliverable ?? null;
  const actions = deliverActions(hire, work);
  const [url, setUrl] = useState('');
  const [note, setNote] = useState('');
  const [images, setImages] = useState<ImageRef[]>([]);
  const [rows, setRows] = useState<StampRow[]>(() => toRows(work?.timestamps ?? []));
  const [disclosure, setDisclosure] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [aiOff, setAiOff] = useState(false);
  const timed = TIMED_FORMATS.includes(hire.format);
  const noApi = !hire.platform || !API_PLATFORMS.includes(hire.platform);
  const files = FILE_FORMATS.includes(hire.format);
  const held = hire.protection === 'ESCROW';
  const path = `/hires/${hire.id}`;

  if (!work && !actions.length) return null;

  async function addImage(file: File | undefined) {
    if (!file) return;
    setUploading(true);
    try {
      const form = new FormData();
      form.append('image', file);
      const stored = await upload<ImageRef>(`${path}/uploads`, form);
      setImages((current) => [...current, stored].slice(0, MAX_IMAGES));
    } catch (caught) {
      onError(caught);
    } finally {
      setUploading(false);
    }
  }

  async function clearNotes() {
    setAiOff(false);
    try {
      const answer = await api.post<{ available: boolean; draft?: { notes: string[] } }>('/ai/review-notes', {
        hire_id: hire.id,
        feedback: note.trim(),
      });
      if (answer.available && answer.draft) setNote(answer.draft.notes.map((line) => `• ${line}`).join(String.fromCharCode(10)).slice(0, 1000));
      else setAiOff(true);
    } catch (caught) {
      onError(caught);
    }
  }

  function stampsOrError(): Stamp[] | undefined {
    const stamps = toStamps(rows);
    if (stamps === null) {
      onError(new ApiError(422, 'VALIDATION_ERROR', t('hire.d.reason.timestamps_order'), { details: { reason: 'timestamps_order' } }));
      return undefined;
    }
    return stamps;
  }

  async function act(action: DeliverAction) {
    let saved: boolean;
    if (action === 'draft') {
      const stamps = timed ? stampsOrError() : [];
      if (stamps === undefined) return;
      saved = await run(`${path}/drafts`, { url: url.trim() || null, images: images.map((i) => i.key), note: note.trim() || null, timestamps: stamps });
    } else if (action === 'files') {
      saved = await run(`${path}/files`, { url: url.trim() });
    } else if (action === 'publish') {
      const stamps = timed ? stampsOrError() : undefined;
      if (timed && stamps === undefined) return;
      saved = await run(`${path}/publish`, {
        url: url.trim(), disclosure, timestamps: timed ? stamps : null, evidence: images.map((i) => i.key),
      });
    } else if (action === 'approve' && work) {
      saved = await run(`${path}/drafts/${work.id}/approve`);
    } else if (action === 'reject' && work) {
      saved = await run(`${path}/drafts/${work.id}/reject`, { reason: note.trim() || null });
    } else if (action === 'revise' && work) {
      saved = await run(`${path}/drafts/${work.id}/request-revision`, { note: note.trim() });
    } else if (action === 'confirm' && work) {
      saved = await run(`${path}/deliverables/${work.id}/confirm`);
    } else if (action === 'lateCancel') {
      saved = await run(`${path}/cancel`, { reason: null });
    } else {
      return;
    }
    if (!saved) return;
    setUrl('');
    setNote('');
    setImages([]);
  }

  const creatorForm = actions.includes('draft') || actions.includes('publish') || actions.includes('files');
  const publishing = actions.includes('publish');
  return (
    <Card
      title={t('hire.d.title')}
      actions={work ? <Chip label={t(`hire.d.dState.${work.state}` as StringKey)} tone={actions.length ? 'warn' : 'neutral'} /> : null}
    >
      {work?.draft_url ? <Row label={t('hire.d.round', { n: work.revision_count + 1 })} value={<a className="breakall" href={work.draft_url} target="_blank" rel="noreferrer">{work.draft_url}</a>} /> : null}
      <Thumbs images={work?.draft_images ?? []} />
      {work?.draft_note ? <p className="muted">{work.draft_note}</p> : null}
      {work?.timestamps.length ? (
        <Row label={t('hire.d.stamps')} value={work.timestamps.map((s) => `${clock(s.start_s)}–${clock(s.end_s)}${s.label ? ` ${s.label}` : ''}`).join(', ')} />
      ) : null}
      {work?.state === 'IN_REVIEW' && work.review_due_at ? <p className="muted">{t('hire.d.reviewBy', { date: dateLine(work.review_due_at, locale) })}</p> : null}
      {work && work.state !== 'DRAFTING' ? <Row label={t('hire.d.revisionsLeft', { n: work.revisions_left })} value="" /> : null}
      {work?.revision_note && work.state === 'CHANGES_REQUESTED' ? <p className="notice notice--warn">{t('hire.d.changesAsked')} {work.revision_note}</p> : null}
      {work?.state === 'APPROVED' && hire.publish_from ? <Row label={t('hire.d.publishFrom', { date: dateLine(hire.publish_from, locale) })} value="" /> : null}
      {work?.state === 'APPROVED' && work.publish_due_at ? <Row label={t('hire.d.publishBy', { date: dateLine(work.publish_due_at, locale) })} value="" /> : null}
      {work?.state === 'APPROVED' && work.late_cancel_from ? <p className="muted">{t('hire.d.lateFrom', { date: dateLine(work.late_cancel_from, locale) })}</p> : null}
      {work?.files_url ? <Row label={t('hire.d.filesLink')} value={<a className="breakall" href={work.files_url} target="_blank" rel="noreferrer">{work.files_url}</a>} /> : null}
      {work?.published_url ? (
        <Row label={t('hire.d.liveLink')} value={<a className="breakall" href={work.published_url} target="_blank" rel="noreferrer">{work.published_url}</a>} />
      ) : null}
      {work?.published_late ? <Chip label={t('hire.d.late')} tone="warn" /> : null}
      {work?.state === 'PUBLISHED' && work.live_check === 'API' ? <p className="muted">{t('hire.d.checkApi')}</p> : null}
      {work?.seller_confirm_due_at && !work.seller_confirmed_at ? (
        <p className="muted">{t('hire.d.checkSeller', { date: dateLine(work.seller_confirm_due_at, locale) })}</p>
      ) : null}
      {work?.fix_by && work.state === 'FIX_NEEDED' ? <p className="notice notice--warn">{t('hire.d.fixBy', { date: dateLine(work.fix_by, locale) })}</p> : null}
      {work?.keep_live_until ? <Row label={t('hire.d.keepLive', { date: dateLine(work.keep_live_until, locale) })} value="" /> : null}
      {/* A TikTok post read by the API: both sides follow its numbers here. */}
      {hire.platform === 'tiktok' && work?.published_url && work.live_check === 'API' ? (
        <PerformancePanel path={`/hires/${hire.id}/performance`} refreshPath={`/hires/${hire.id}/performance/refresh`} />
      ) : hire.metrics?.latest?.available && hire.metrics.latest.views !== null ? (
        <>
          <Row
            label={t('hire.d.views', { n: hire.metrics.latest.views.toLocaleString(locale === 'bn' ? 'bn-BD' : 'en-US') })}
            value={`${hire.metrics.latest.verified ? t('hire.d.verified') : ''} · ${t('hire.d.readAt', { date: dateLine(hire.metrics.latest.read_at, locale) })}`}
          />
          {hire.metrics.latest.likes !== null ? <Row label={t('hire.d.likes', { n: hire.metrics.latest.likes.toLocaleString(locale === 'bn' ? 'bn-BD' : 'en-US') })} value="" /> : null}
        </>
      ) : null}
      {hire.settlement ? (
        <div className="stack">
          <strong>{t('hire.d.settled')}</strong>
          {hire.settlement.kind === 'KILL_FEE' ? (
            <Row label={t('hire.d.killFee')} value={money(hire.settlement.kill_fee_paisa, locale)} />
          ) : (
            <Row label={t('hire.d.gross')} value={money(hire.settlement.gross_paisa, locale)} />
          )}
          {hire.settlement.holdback_paisa > 0 ? <Row label={t('hire.d.held')} value={money(hire.settlement.holdback_paisa, locale)} /> : null}
          {/* Paid directly, nothing goes through ecomsbd: the payments between the two say what is paid. */}
          {held && hire.settlement.net_now_paisa !== undefined ? <Row label={t('hire.d.paidNow')} value={money(hire.settlement.net_now_paisa, locale)} /> : null}
          <Row label={t('hire.d.fee')} value={money(hire.settlement.fee_paisa, locale)} />
          {held && hire.settlement.refund_paisa ? <Row label={t('hire.d.refund')} value={money(hire.settlement.refund_paisa, locale)} /> : null}
          {hire.settlement.recheck_state ? (
            <Row label={t(`hire.d.recheck.${hire.settlement.recheck_state}` as StringKey)} value={hire.settlement.released_holdback_paisa ? money(hire.settlement.released_holdback_paisa, locale) : ''} />
          ) : hire.settlement.recheck_due_at ? (
            <Row label={t('hire.d.recheckOn', { date: dateLine(hire.settlement.recheck_due_at, locale) })} value="" />
          ) : null}
        </div>
      ) : null}
      {hire.metrics?.under_review ? <p className="notice notice--warn">{t('hire.d.underReview')}</p> : null}
      {hire.metrics?.missing_since && !hire.metrics.removed_at ? (
        <p className="notice notice--warn">{t('hire.d.missingSince', { date: dateLine(hire.metrics.missing_since, locale) })}</p>
      ) : null}
      <Thumbs images={work?.evidence ?? []} />

      {creatorForm ? (
        <div className="stack">
          <label className="field">
            <span className="field__label">{t(publishing ? 'hire.d.liveLink' : files && actions.includes('files') ? 'hire.d.filesLink' : 'hire.d.draftLink')}</span>
            <input type="url" value={url} maxLength={500} onChange={(e) => setUrl(e.target.value)} />
          </label>
          {actions.includes('draft') ? <p className="muted">{t('hire.d.draftHint')}</p> : null}
          {publishing && hire.platform === 'tiktok' ? <p className="muted">{t('tt.handIn')}</p> : null}
          {actions.includes('draft') || (publishing && noApi) ? (
            <label className="field">
              <span className="field__label">{t(publishing ? 'hire.d.screenshots' : 'hire.d.images')}</span>
              <input
                type="file"
                accept="image/jpeg,image/png,image/webp"
                disabled={uploading || images.length >= MAX_IMAGES}
                onChange={(e) => void addImage(e.target.files?.[0])}
              />
              {publishing ? <span className="muted">{t('hire.d.screenshotsHint')}</span> : null}
              <span className="muted">{images.length} / {MAX_IMAGES}</span>
            </label>
          ) : null}
          {timed && !actions.includes('files') ? (
            <div className="stack">
              <span className="field__label">{t('hire.d.stamps')}</span>
              <span className="muted">{t('hire.d.stampsHint')}</span>
              {rows.map((row, index) => (
                <div key={index} className="toolbar">
                  {(['from', 'to', 'label'] as const).map((part) => (
                    <input
                      key={part}
                      aria-label={t(`hire.d.${part}` as StringKey)}
                      placeholder={t(`hire.d.${part}` as StringKey)}
                      value={row[part]}
                      maxLength={part === 'label' ? 40 : 8}
                      onChange={(e) => setRows(rows.map((r, i) => (i === index ? { ...r, [part]: e.target.value } : r)))}
                    />
                  ))}
                  <button type="button" className="btn" onClick={() => setRows(rows.filter((_, i) => i !== index))}>
                    {t('hire.d.removeStamp')}
                  </button>
                </div>
              ))}
              {rows.length < 10 ? (
                <button type="button" className="btn" onClick={() => setRows([...rows, { from: '', to: '', label: '' }])}>
                  {t('hire.d.addStamp')}
                </button>
              ) : null}
            </div>
          ) : null}
          {actions.includes('draft') ? (
            <label className="field">
              <span className="field__label">{t('hire.d.note')}</span>
              <textarea value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />
            </label>
          ) : null}
          {publishing ? (
            <>
              <label className="choice">
                <input type="checkbox" checked={disclosure} onChange={(e) => setDisclosure(e.target.checked)} /> {t('hire.d.disclosure')}
              </label>
              <p className="muted">
                {t(`hire.d.disclosureSteps.${disclosureSteps(hire.platform)}` as StringKey)}
                {hire.platform && DISCLOSURE_HELP[hire.platform] ? (
                  <>
                    {' '}{t('hire.d.disclosureNote')}{' '}
                    <a href={DISCLOSURE_HELP[hire.platform]} target="_blank" rel="noreferrer">{t('hire.d.disclosureHelp')}</a>
                  </>
                ) : null}
              </p>
            </>
          ) : null}
          <div className="toolbar">
            {actions.includes('draft') ? (
              <button type="button" className="btn btn--primary" disabled={busy || uploading || (!url.trim() && !images.length)} onClick={() => void act('draft')}>
                {t('hire.d.sendDraft')}
              </button>
            ) : null}
            {actions.includes('files') ? (
              <button type="button" className="btn btn--primary" disabled={busy || !url.trim()} onClick={() => void act('files')}>
                {t('hire.d.sendFiles')}
              </button>
            ) : null}
            {publishing ? (
              <button type="button" className="btn btn--primary" disabled={busy || uploading || !url.trim() || !disclosure} onClick={() => void act('publish')}>
                {t('hire.d.publishNow')}
              </button>
            ) : null}
          </div>
        </div>
      ) : null}

      {hire.side === 'SELLER' && actions.length ? (
        <div className="stack">
          {actions.includes('reject') ? <p className="notice notice--warn">{t('hire.d.rejectHint')}</p> : null}
          {actions.includes('revise') || actions.includes('reject') ? (
            <label className="field">
              <span className="field__label">{t('hire.d.askChanges')}</span>
              <textarea value={note} maxLength={1000} onChange={(e) => setNote(e.target.value)} />
            </label>
          ) : null}
          {actions.includes('revise') ? (
            <div className="toolbar">
              <button type="button" className="btn" disabled={busy || note.trim().length < 5} onClick={() => void clearNotes()}>
                {t('hire.d.aiReview')}
              </button>
              {aiOff ? <span className="muted">{t('hire.d.aiOff')}</span> : null}
            </div>
          ) : null}
          <div className="toolbar">
            {actions.map((action) => (
              <button
                key={action}
                type="button"
                className={action === 'approve' || action === 'confirm' ? 'btn btn--primary' : 'btn'}
                disabled={busy || (action === 'revise' && note.trim().length < 5)}
                onClick={() => void act(action)}
              >
                {t(`hire.d.action.${action}` as StringKey)}
              </button>
            ))}
          </div>
        </div>
      ) : null}
    </Card>
  );
}
