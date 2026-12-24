'use client';

import { useState } from 'react';

import { Card, Chip, Row } from '@/components/ui';
import { api } from '@/lib/api';
import { dateLine } from '@/lib/channel';
import { clock, disputeKinds, SCRIPT_STATES, type HireWithWork } from '@/lib/hire-deliver';
import type { StringKey } from '@/lib/i18n';
import { useSession } from '@/lib/session';

interface ScriptDraft {
  duration_s: number;
  hook: string;
  lines: { start_s: number; end_s: number; text: string }[];
  cta_bn: string;
  disclosure_bn: string;
}

/**
 * V6 WP-H3.5 on the hire page: the hire's dispute (status, or open one about the
 * post or the readings) and, for the creator, an AI script to start from.
 */
export function HireExtras({
  hire, busy, run, onError,
}: {
  hire: HireWithWork;
  busy: boolean;
  run: (path: string, body?: unknown) => Promise<boolean>;
  onError: (error: unknown) => void;
}) {
  const { t, locale } = useSession();
  const [kind, setKind] = useState('');
  const [summary, setSummary] = useState('');
  const [length, setLength] = useState(60);
  const [script, setScript] = useState<ScriptDraft | null>(null);
  const [scriptOff, setScriptOff] = useState(false);
  const dispute = hire.dispute ?? null;
  const open = dispute !== null && !['RESOLVED', 'WITHDRAWN'].includes(dispute.state);
  const kinds = disputeKinds(hire, open);
  const canScript = hire.side === 'CREATOR' && SCRIPT_STATES.includes(hire.state);
  if (!dispute && !kinds.length && !canScript) return null;

  async function writeScript() {
    setScriptOff(false);
    try {
      const answer = await api.post<{ available: boolean; draft?: ScriptDraft }>('/ai/script', {
        hire_id: hire.id,
        duration_s: length,
      });
      if (answer.available && answer.draft) setScript(answer.draft);
      else setScriptOff(true);
    } catch (caught) {
      onError(caught);
    }
  }

  return (
    <>
      {dispute || kinds.length ? (
        <Card
          title={t('hire.d.dispute')}
          hint={kinds.length ? t(hire.protection === 'ESCROW' ? 'hire.d.disputeHint' : 'hire.d.disputeHintDirect') : undefined}
          actions={dispute ? <Chip label={t(`dispute.state.${dispute.state}` as StringKey)} tone={open ? 'warn' : 'neutral'} /> : null}
        >
          {dispute ? (
            <div className="stack">
              <Row label={t(`dispute.kind.${dispute.kind}` as StringKey)} value={dispute.summary} />
              {open ? <p className="muted">{t('hire.d.disputeBy', { date: dateLine(dispute.respond_by, locale) })}</p> : null}
              {dispute.outcome ? (
                <p className="muted">
                  {t('hire.d.disputeOutcome', { outcome: dispute.outcome })}
                  {dispute.resolution_note ? ` — ${dispute.resolution_note}` : ''}
                </p>
              ) : null}
            </div>
          ) : null}
          {kinds.length ? (
            <div className="stack">
              <label className="field">
                <span className="field__label">{t('hire.d.disputeWhat')}</span>
                <select value={kind} onChange={(e) => setKind(e.target.value)}>
                  <option value="">—</option>
                  {kinds.map((k) => (
                    <option key={k} value={k}>{t(`dispute.kind.${k}` as StringKey)}</option>
                  ))}
                </select>
              </label>
              <textarea value={summary} maxLength={1000} onChange={(e) => setSummary(e.target.value)} aria-label={t('hire.d.disputeWhat')} />
              <div className="toolbar">
                <button
                  type="button"
                  className="btn"
                  disabled={busy || !kind || summary.trim().length < 10}
                  onClick={() => void run(`/hires/${hire.id}/disputes`, { kind, summary: summary.trim() })}
                >
                  {t('hire.d.disputeSend')}
                </button>
              </div>
            </div>
          ) : null}
        </Card>
      ) : null}

      {canScript ? (
        <Card title={t('hire.d.aiScript')}>
          <div className="toolbar">
            <label className="field">
              <span className="field__label">{t('hire.d.aiScriptLength')}</span>
              <select value={length} onChange={(e) => setLength(Number(e.target.value))}>
                {[30, 60, 90].map((n) => (
                  <option key={n} value={n}>{n} s</option>
                ))}
              </select>
            </label>
            <button type="button" className="btn" disabled={busy} onClick={() => void writeScript()}>
              {t('hire.d.aiScript')}
            </button>
          </div>
          {scriptOff ? <p className="muted">{t('hire.d.aiOff')}</p> : null}
          {script ? (
            <div className="stack">
              <strong>{script.hook}</strong>
              {script.lines.map((line) => (
                <Row key={`${line.start_s}-${line.end_s}`} label={`${clock(line.start_s)}–${clock(line.end_s)}`} value={line.text} />
              ))}
              <p>{script.cta_bn}</p>
              <p className="muted">{script.disclosure_bn}</p>
            </div>
          ) : null}
        </Card>
      ) : null}
    </>
  );
}
