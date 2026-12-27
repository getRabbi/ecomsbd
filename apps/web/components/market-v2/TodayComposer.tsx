'use client';

import { useEffect, useMemo, useState, type FormEvent } from 'react';

import { toast } from '@/components/glass/toast';
import { ErrorState } from '@/components/ui';
import { upload } from '@/lib/api';
import type { StringKey } from '@/lib/i18n';
import { LINE_MAX, TEXT_MAX, type TodayCard } from '@/lib/market-v2';
import { todayPhoto } from '@/lib/photo';
import { useSession } from '@/lib/session';

import { CROSS, Line, PLUS } from './icons';
import { Modal } from './Modal';
import type { Attach } from './TodayRail';

/** A side's own card of Today: a photo, one line, a little text and what it is about, for 24 hours. */
export function TodayComposer({
  title,
  example,
  kinds,
  live,
  max,
  attach,
  onClose,
  onPosted,
}: {
  title: string;
  /** What the one line may look like. */
  example: string;
  kinds: string[];
  live: number;
  max: number;
  attach: Attach | null;
  onClose: () => void;
  onPosted: () => void;
}) {
  const { t } = useSession();
  const [photo, setPhoto] = useState<File | null>(null);
  const [badPhoto, setBadPhoto] = useState(false);
  const [kind, setKind] = useState(kinds[0] ?? '');
  const [line, setLine] = useState('');
  const [text, setText] = useState('');
  const [attached, setAttached] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const preview = useMemo(() => (photo ? URL.createObjectURL(photo) : null), [photo]);
  useEffect(() => () => void (preview && URL.revokeObjectURL(preview)), [preview]);
  const full = live >= max;

  async function pick(file: File | undefined) {
    if (!file) return;
    const made = await todayPhoto(file);
    setBadPhoto(!made);
    if (made) setPhoto(made);
  }

  async function post(event: FormEvent) {
    event.preventDefault();
    if (!photo || !line.trim()) return;
    setBusy(true);
    setError(null);
    const form = new FormData();
    form.set('image', photo);
    form.set('kind', kind);
    form.set('line', line.trim());
    if (text.trim()) form.set('text', text.trim());
    if (attach && attached) form.set(attach.field, attached);
    try {
      const card = await upload<TodayCard>('/market/today', form);
      toast(t(card.state === 'HELD' ? 'mv.today.held' : 'mv.c.posted'));
      onPosted();
    } catch (caught) {
      setError(caught);
      setBusy(false);
    }
  }

  return (
    <Modal label={title} className="mv-sheet" onClose={onClose}>
      <form className="mv-sheet__box mv-composer" onSubmit={(event) => void post(event)} data-testid="today-composer">
        <div className="mv-head">
          <h2>{title}</h2>
          <button type="button" className="mv-icon" onClick={onClose} aria-label={t('mv.close')}>
            <Line d={CROSS} />
          </button>
        </div>
        {full ? (
          <p className="notice">{t('mv.c.full', { n: live })}</p>
        ) : (
          <>
            <label className="mv-composer__photo" data-on={preview ? true : undefined}>
              {/* eslint-disable-next-line @next/next/no-img-element -- the person's own photo, still on the device */}
              {preview ? <img src={preview} alt="" /> : null}
              <span>
                <Line d={PLUS} size={22} width={2.6} />
                <b>{t(preview ? 'mv.c.photoChange' : 'mv.c.photo')}</b>
                {preview ? null : <span>{t('mv.c.photoHint')}</span>}
              </span>
              <input type="file" accept="image/jpeg,image/png,image/webp" onChange={(event) => void pick(event.target.files?.[0])} data-testid="today-photo" />
            </label>
            {badPhoto ? (
              <p className="notice notice--bad" role="alert">
                {t('mv.c.photoBad')}
              </p>
            ) : null}
            <fieldset className="mv-composer__kinds">
              <legend>{t('mv.c.kind')}</legend>
              {kinds.map((code) => (
                <label key={code} className="mv-chip" data-on={kind === code || undefined}>
                  <input type="radio" name="kind" value={code} checked={kind === code} onChange={() => setKind(code)} />
                  {t(`mv.c.kind.${code}` as StringKey)}
                </label>
              ))}
            </fieldset>
            <label className="field">
              <span className="field__label">{t('mv.c.line')}</span>
              <input className="input" required maxLength={LINE_MAX} value={line} placeholder={example} onChange={(event) => setLine(event.target.value)} data-testid="today-line" />
            </label>
            <label className="field">
              <span className="field__label">{t('mv.c.text')}</span>
              <textarea className="input" rows={2} maxLength={TEXT_MAX} value={text} onChange={(event) => setText(event.target.value)} />
            </label>
            {attach?.options.length ? (
              <label className="field">
                <span className="field__label">{attach.label}</span>
                <select className="select" value={attached} onChange={(event) => setAttached(event.target.value)}>
                  <option value="">{attach.none}</option>
                  {attach.options.map((option) => (
                    <option key={option.id} value={option.id}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </label>
            ) : null}
            <p className="mv-soft">{t('mv.c.rules')}</p>
            {error ? <ErrorState error={error} /> : null}
            <button type="submit" className="mv-btn mv-btn--main" disabled={busy || !photo || !line.trim()} data-testid="today-post">
              {t(busy ? 'mv.c.posting' : 'mv.c.post')}
            </button>
          </>
        )}
      </form>
    </Modal>
  );
}
