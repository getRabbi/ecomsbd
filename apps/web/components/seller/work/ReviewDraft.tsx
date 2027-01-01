'use client';

import { useRef, useState, type FormEvent } from 'react';

import { Panel, useSums } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import { embedUrl, jobTitle } from '@/lib/channel';
import { clock, FILE_FORMATS, parseClock, type DeliverableView, type HireWithWork } from '@/lib/hire-deliver';
import { firstName } from '@/lib/market-v2';
import { readPref, writePref } from '@/lib/prefs';
import { askedFor, changeText, draftChoice, notesOf, playable, type DraftNote, type SellerHire } from '@/lib/seller-jobs';

import { nameOf } from './Jobs';

export type Answered = 'approved' | 'asked' | 'refused';

/**
 * A draft waiting for the shop (ReviewDraft.dc.html, D13): the video, what the shop asked for,
 * notes at a time in the video, the exact deadline and what happens without an answer.
 */
export function ReviewDraft({ hire, work, onAnswered, onChanged }: { hire: HireWithWork & SellerHire; work: DeliverableView & { notes?: DraftNote[] }; onAnswered: (how: Answered) => void; onChanged: () => void }) {
  const { t, locale, num, money, whenDay, when } = useSums();
  const name = firstName(nameOf(hire));
  const round = work.revision_count + 1;
  const player = useRef<HTMLVideoElement | null>(null);
  const [at, setAt] = useState(0);
  const [note, setNote] = useState('');
  const [time, setTime] = useState('');
  const [asking, setAsking] = useState(false);
  const [words, setWords] = useState('');
  const [aiOff, setAiOff] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [wrong, setWrong] = useState<'time' | 'words' | null>(null);
  const key = `ecomsbd.job-check.${hire.id}.${round}`;
  const [checked, setChecked] = useState<string[]>(() => (readPref(key) ?? '').split('\n').filter(Boolean));

  const lines = askedFor(hire.brief, { not: (what) => t('s.rev.not', { what }), paid: FILE_FORMATS.includes(hire.format) ? null : t('s.rev.paid') });
  const notes = notesOf(work.notes ?? [], round);
  const mine = notes.filter((one) => one.side === 'SELLER');
  const choice = draftChoice(work);
  const stamp = (seconds: number) => num(clock(seconds));
  const film = playable(work.draft_url);
  const isFile = film?.kind === 'file';
  const path = `/hires/${hire.id}/drafts/${work.id}`;

  function tick(line: string) {
    const next = checked.includes(line) ? checked.filter((one) => one !== line) : [...checked, line];
    setChecked(next);
    writePref(key, next.join('\n'));
  }

  /** Whether it was saved. */
  async function run(work: () => Promise<unknown>): Promise<boolean> {
    setBusy(true);
    setError(null);
    try {
      await work();
      return true;
    } catch (caught) {
      setError(caught);
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function addNote(event: FormEvent) {
    event.preventDefault();
    if (!note.trim()) return;
    const seconds = isFile ? Math.floor(at) : time.trim() ? parseClock(toLatin(time)) : undefined;
    if (seconds === null) {
      setWrong('time');
      return;
    }
    setWrong(null);
    const saved = await run(() => api.post(`${path}/notes`, { body: note.trim(), ...(seconds === undefined ? {} : { at_seconds: seconds }) }));
    if (!saved) return;
    setNote('');
    setTime('');
    onChanged();
  }

  async function answer(how: Answered) {
    const text = changeText(notes, words, clock);
    if (how === 'asked' && text.length < 5) {
      setWrong('words');
      return;
    }
    setWrong(null);
    const send = {
      approved: () => api.post(`${path}/approve`, {}),
      asked: () => api.post(`${path}/request-revision`, { note: text }),
      refused: () => api.post(`${path}/reject`, { reason: words.trim() || null }),
    }[how];
    if (await run(send)) onAnswered(how);
  }

  async function tidy() {
    setAiOff(false);
    await run(async () => {
      const made = await api.post<{ available: boolean; draft?: { notes: string[] } }>('/ai/review-notes', { hire_id: hire.id, feedback: words.trim() });
      if (made.available && made.draft) setWords(made.draft.notes.map((line) => `• ${line}`).join('\n').slice(0, 1000));
      else setAiOff(true);
    });
  }

  const fee = hire.kill_fee_paisa ?? 0;
  const refuse = fee ? t('s.rev.refuse', { pct: num((hire.kill_fee_bps ?? 0) / 100), sum: money(fee) }) : t('s.rev.refuseFree');
  return (
    <div className="sl-review" data-testid="review-draft">
      <div className="sl-review__film">
        <Film work={work} film={film} title={jobTitle(hire.title, locale)} player={player} onTime={setAt} />
      </div>
      <div className="sl-review__side">
        <p className="sl-soft">{t(work.draft_submitted_at ? 's.rev.sent' : 's.rev.sentNoDay', { name: nameOf(hire), when: work.draft_submitted_at ? when(work.draft_submitted_at) : '' })}</p>
        {work.review_due_at ? (
          <p className="sl-deadline" data-testid="review-deadline">
            <span>
              <b>{t('s.rev.by', { when: whenDay(work.review_due_at) })}</b> {t('s.rev.after')}
            </span>
          </p>
        ) : null}
        {work.draft_note ? (
          <blockquote className="sl-quote">
            {name}: “{work.draft_note}”
          </blockquote>
        ) : null}
        {work.revision_note ? (
          <div className="sl-quote" data-testid="review-last">
            <b>{t('s.rev.last')}</b>
            <p>{work.revision_note}</p>
          </div>
        ) : null}
        {lines.length ? (
          <Panel title={t('s.rev.asked')} aside={<span>{t('s.rev.done', { n: num(lines.filter((line) => checked.includes(line)).length), all: num(lines.length) })}</span>} testId="review-checks">
            <ul className="sl-ticks">
              {lines.map((line) => (
                <li key={line}>
                  <label>
                    <input type="checkbox" checked={checked.includes(line)} onChange={() => tick(line)} />
                    <span>{line}</span>
                  </label>
                </li>
              ))}
            </ul>
          </Panel>
        ) : null}
        <Panel title={t('s.rev.notes')} testId="review-notes">
          {notes.length ? (
            <ul className="sl-notes">
              {notes.map((one) => (
                <li key={one.id}>
                  {one.at_seconds === null ? null : isFile ? (
                    <button
                      type="button"
                      onClick={() => {
                        if (player.current) player.current.currentTime = one.at_seconds ?? 0;
                      }}
                    >
                      {stamp(one.at_seconds)}
                    </button>
                  ) : (
                    <b>{stamp(one.at_seconds)}</b>
                  )}
                  <span>
                    {one.side === 'CREATOR' ? `${name}: ` : ''}
                    {one.body}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="sf-soft">{t('s.rev.noNotes')}</p>
          )}
          <form className="sl-addnote" onSubmit={(event) => void addNote(event)}>
            {isFile ? null : (
              <input
                className="sf-input"
                value={time}
                maxLength={8}
                inputMode="numeric"
                aria-label={t('s.rev.time')}
                placeholder={num('0:32')}
                aria-invalid={wrong === 'time' || undefined}
                onChange={(event) => setTime(event.target.value)}
              />
            )}
            <input className="sf-input" value={note} maxLength={500} aria-label={t('s.rev.add')} placeholder={isFile ? t('s.rev.addAt', { at: stamp(Math.floor(at)) }) : t('s.rev.add')} onChange={(event) => setNote(event.target.value)} />
            <button type="submit" className="sf-btn" disabled={busy || !note.trim()}>
              {t('s.rev.addGo')}
            </button>
          </form>
          {wrong === 'time' ? (
            <p className="sf-bad" role="alert">
              {t('s.rev.timeWrong')}
            </p>
          ) : null}
        </Panel>
        {error ? <ErrorState error={error} /> : null}
        {asking ? (
          <Panel title={t(choice === 'change' ? 's.rev.askTitle' : 's.rev.refuseTitle')}>
            {choice === 'change' && mine.length ? <p className="sf-soft">{t('s.rev.along', { n: mine.length })}</p> : null}
            {choice === 'refuse' ? <p>{refuse}</p> : null}
            <label className="sf-field">
              <span>{t(choice === 'change' ? 's.rev.what' : 's.rev.why', { name })}</span>
              <textarea className="sf-input" rows={3} maxLength={choice === 'change' ? 1000 : 300} autoFocus value={words} aria-invalid={wrong === 'words' || undefined} onChange={(event) => setWords(event.target.value)} />
            </label>
            {wrong === 'words' ? (
              <p className="sf-bad" role="alert">
                {t('s.rev.needWords')}
              </p>
            ) : null}
            {choice === 'change' && words.trim().length >= 5 ? (
              <button type="button" className="sf-link" disabled={busy} onClick={() => void tidy()}>
                {t('hire.d.aiReview')}
              </button>
            ) : null}
            {aiOff ? <p className="sf-soft">{t('hire.d.aiOff')}</p> : null}
            <div className="sl-acts">
              <button type="button" className="sf-btn" onClick={() => setAsking(false)}>
                {t('mv.cancel')}
              </button>
              <button type="button" className="sf-btn sf-btn--main sl-grow" disabled={busy} onClick={() => void answer(choice === 'change' ? 'asked' : 'refused')} data-testid="send-changes">
                {t(choice === 'change' ? 's.rev.send' : 's.rev.refuseGo', { name })}
              </button>
            </div>
          </Panel>
        ) : (
          <>
            <div className="sl-acts sl-review__acts sl-actbar">
              <button type="button" className="sf-btn sf-btn--main sf-btn--big" disabled={busy} onClick={() => void answer('approved')} data-testid="approve-draft">
                <span className="sf-wide">{t(FILE_FORMATS.includes(hire.format) ? 's.rev.approveFiles' : 's.rev.approve', { name })}</span>
                <span className="sf-narrow">{t('s.rev.approveShort')}</span>
              </button>
              <button type="button" className="sf-btn sf-btn--big" disabled={busy} onClick={() => setAsking(true)} data-testid="ask-changes">
                {t(choice === 'refuse' ? 's.rev.refuseTitle' : 's.rev.ask')}
              </button>
            </div>
            <p className="sl-soft">{work.revisions_left > 0 ? `${t('s.rev.left', { n: work.revisions_left })} ${refuse}` : `${t('s.rev.noneLeft')} ${refuse}`}</p>
          </>
        )}
      </div>
    </div>
  );
}

/** Bangla digits typed into a time are read as the same time. */
const toLatin = (text: string) => text.replace(/[০-৯]/g, (digit) => String('০১২৩৪৫৬৭৮৯'.indexOf(digit)));

/** The draft itself: a player where the link has one, else a button that opens it; then the pictures. */
function Film({ work, film, title, player, onTime }: { work: DeliverableView; film: ReturnType<typeof playable>; title: string; player: React.RefObject<HTMLVideoElement | null>; onTime: (seconds: number) => void }) {
  const { t } = useSums();
  const src = film && film.kind !== 'file' ? embedUrl({ platform: film.kind, content_id: film.id, url: work.draft_url ?? '' }) : null;
  const tall = film?.kind === 'tiktok' || /shorts\//.test(work.draft_url ?? '');
  return (
    <>
      {film?.kind === 'file' ? (
        // The creator's own upload has no captions file to show.
        <video ref={player} className="sl-film" src={work.draft_url ?? undefined} controls playsInline preload="metadata" aria-label={title} onTimeUpdate={(event) => onTime(event.currentTarget.currentTime)} />
      ) : src ? (
        <iframe
          className="sl-film"
          data-tall={tall || undefined}
          src={film?.kind === 'youtube' ? `${src}?rel=0&playsinline=1` : src}
          title={title}
          allowFullScreen
          referrerPolicy="strict-origin-when-cross-origin"
          sandbox="allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox allow-presentation"
        />
      ) : work.draft_url ? (
        <a className="sl-film sl-film--link" href={work.draft_url} target="_blank" rel="noreferrer">
          <span className="sf-btn">{t('s.rev.open')}</span>
        </a>
      ) : null}
      {work.draft_images.some((image) => image.url) ? (
        <div className="sl-film__pictures">
          {work.draft_images.map((image) =>
            image.url ? (
              <a key={image.key} href={image.url} target="_blank" rel="noreferrer">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={image.url} alt={title} loading="lazy" />
              </a>
            ) : null,
          )}
        </div>
      ) : null}
      {film && work.draft_url ? (
        <a className="sf-link" href={work.draft_url} target="_blank" rel="noreferrer">
          {t('s.rev.openLink')}
        </a>
      ) : null}
    </>
  );
}
