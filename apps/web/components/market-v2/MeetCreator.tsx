'use client';

import '@/lib/market-v2-register';
import './market-v2.css';
import { useState } from 'react';

import { toast } from '@/components/glass/toast';
import { DealVideo } from '@/components/market/DealVideo';
import { ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import type { CreatorPage } from '@/lib/market-v2';
import { useSession } from '@/lib/session';

import { REASONS, type ReportReason } from './TodayViewer';

/** The creator's intro video under the top of their page: it plays on a tap, never by itself. */
export function MeetCreator({ page, intro, onReported }: { page: CreatorPage; intro: NonNullable<CreatorPage['intro']>; onReported: () => void }) {
  const { t } = useSession();
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const name = page.display_name;

  async function report(reason: ReportReason) {
    setBusy(true);
    setError(null);
    try {
      await api.post(`/network/creators/${encodeURIComponent(page.handle)}/intro/report`, { reason });
      toast(t('mv.intro.report.done'));
      onReported();
    } catch (caught) {
      setError(caught);
      setBusy(false);
    }
  }

  return (
    <section id="meet" className="mv-panel mv-block" data-testid="creator-intro">
      <div className="mv-head">
        <h2>{t('mv.intro.meet', { name })}</h2>
        {intro.seconds ? <span className="mv-soft">{t('mv.intro.length', { n: intro.seconds })}</span> : null}
      </div>
      <DealVideo src={intro.url} poster={page.avatar_urls[0]} className="mv-intro__video" label={t('mv.intro.label', { name })} testId="intro-video" />
      {error ? <ErrorState error={error} /> : null}
      {asking ? (
        <div className="mv-intro__ask" role="group" aria-label={t('mv.intro.report.title')}>
          <b>{t('mv.intro.report.title')}</b>
          <span className="mv-intro__acts">
            {REASONS.map((reason, at) => (
              // The focus was on "Report", which is gone now.
              <button key={reason} type="button" className="mv-btn" disabled={busy} onClick={() => void report(reason)} autoFocus={at === 0}>
                {t(`mv.report.${reason}`)}
              </button>
            ))}
            <button type="button" className="mv-link" disabled={busy} onClick={() => setAsking(false)}>
              {t('mv.cancel')}
            </button>
          </span>
        </div>
      ) : (
        <button type="button" className="mv-link mv-intro__report" onClick={() => setAsking(true)} data-testid="intro-report">
          {t('mv.intro.report')}
        </button>
      )}
    </section>
  );
}
