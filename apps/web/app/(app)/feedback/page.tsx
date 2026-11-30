'use client';

import { useSearchParams } from 'next/navigation';
import { Suspense, useState, type FormEvent } from 'react';

import { PageHeader } from '@/components/shell';
import { Card, ErrorState } from '@/components/ui';
import { upload } from '@/lib/api';
import {
  MAX_FEEDBACK_TEXT,
  feedbackForm,
  feedbackProblem,
  feedbackScreen,
  webAppVersion,
  type FeedbackKey,
} from '@/lib/feedback';
import { useSession } from '@/lib/session';
import packageJson from '@/package.json';

const WEB_APP_VERSION = webAppVersion(packageJson.version);

/**
 * "Feedback pathan" (launch run 19): any member sends the team a note and an
 * optional screenshot (`POST /v1/feedback`). The account menu opens it with
 * `?from=<the page>`, which is sent as the screen with the web app version.
 */
export default function FeedbackPage() {
  return (
    <Suspense fallback={null}>
      <FeedbackForm />
    </Suspense>
  );
}

function FeedbackForm() {
  const { t } = useSession();
  const screen = feedbackScreen(useSearchParams().get('from'));
  const [text, setText] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [reference, setReference] = useState<string | null>(null);
  const [shown, setShown] = useState(false);
  const problem = feedbackProblem(text, file);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setShown(true);
    if (problem) return;
    setBusy(true);
    setError(null);
    try {
      const sent = await upload<{ reference: string }>('/feedback', feedbackForm(text, screen, file, WEB_APP_VERSION));
      setReference(sent.reference);
      setText('');
      setFile(null);
      setShown(false);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader title={t('nav.feedback')} subtitle={t('fb.subtitle')} />
      <div className="content" style={{ display: 'grid', gap: 18, maxWidth: 720 }}>
        {reference ? (
          <Card>
            <p data-testid="feedback-sent">{t('fb.sent', { reference })}</p>
          </Card>
        ) : null}
        {error ? <ErrorState error={error} /> : null}
        <Card>
          <form onSubmit={(event) => void submit(event)} style={{ display: 'grid', gap: 12 }}>
            <label style={{ display: 'grid', gap: 6 }}>
              <span>{t('fb.label')}</span>
              <textarea
                data-testid="feedback-text"
                rows={6}
                maxLength={MAX_FEEDBACK_TEXT}
                value={text}
                placeholder={t('fb.placeholder')}
                disabled={busy}
                onChange={(event) => setText(event.target.value)}
              />
            </label>
            <label style={{ display: 'grid', gap: 6 }}>
              <span>{t('fb.screenshot')}</span>
              <input
                type="file"
                accept="image/png,image/jpeg"
                data-testid="feedback-screenshot"
                disabled={busy}
                onChange={(event) => setFile(event.target.files?.[0] ?? null)}
              />
            </label>
            <p className="card__hint">{t('fb.attached', { version: WEB_APP_VERSION })}</p>
            {shown && problem ? (
              <p className="card__hint" role="alert">
                {t(`fb.p.${problem}` as FeedbackKey)}
              </p>
            ) : null}
            <div>
              <button className="btn btn--primary" type="submit" disabled={busy} data-testid="feedback-send">
                {t('fb.send')}
              </button>
            </div>
          </form>
        </Card>
      </div>
    </>
  );
}
