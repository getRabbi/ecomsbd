'use client';

import '@/lib/market-v2-register';
import './market-v2.css';
import { useState } from 'react';

import { toast } from '@/components/glass/toast';
import { DealVideo } from '@/components/market/DealVideo';
import { Card, ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import type { CreatorProfileView } from '@/lib/market';
import { useSession } from '@/lib/session';
import { INTRO_VIDEO, sendVideo, videoProblem, VideoUploadError, type VideoProblem } from '@/lib/video';

const PATH = '/market/creator/profile/intro';
const TIPS = ['mv.intro.tip1', 'mv.intro.tip2', 'mv.intro.tip3', 'mv.intro.tip4'] as const;

/**
 * The creator's own intro video: what to say, the file, and what became of it. While the
 * switch is off there is nothing to add; one that is there can still be removed.
 */
export function IntroCard({ profile, onChange }: { profile: CreatorProfileView; onChange: () => void }) {
  const { t } = useSession();
  // What the last answer said, until the profile itself is read again.
  const [latest, setLatest] = useState<CreatorProfileView | null>(null);
  const [read, setRead] = useState(profile);
  if (read !== profile) {
    setRead(profile);
    setLatest(null);
  }
  const [step, setStep] = useState<'checking' | 'removing' | number | null>(null);
  const [asking, setAsking] = useState(false);
  const [problem, setProblem] = useState<VideoProblem | null>(null);
  const [error, setError] = useState<unknown>(null);

  const { intro = null, intro_enabled: enabled = false } = latest ?? profile;
  if (!enabled && !intro?.url) return null;
  const busy = step !== null;
  const limits = { seconds: INTRO_VIDEO.seconds, mb: INTRO_VIDEO.bytes / 1_000_000 };

  async function run(first: 'checking' | 'removing', work: () => Promise<void>) {
    setStep(first);
    setProblem(null);
    setError(null);
    try {
      await work();
      onChange();
    } catch (caught) {
      if (caught instanceof VideoUploadError) setProblem('upload');
      else setError(caught);
    } finally {
      setStep(null);
      setAsking(false);
    }
  }

  const pick = (file: File) =>
    run('checking', async () => {
      const found = await videoProblem(file, INTRO_VIDEO);
      if (found) setProblem(found);
      else setLatest(await sendVideo<CreatorProfileView>(PATH, file, setStep));
    });

  const remove = () =>
    run('removing', async () => {
      setLatest(await api.delete<CreatorProfileView>(PATH));
      toast(t('mv.intro.removed'));
    });

  return (
    <Card title={t('mv.intro.title')} hint={t('mv.intro.hint')}>
      <div className="mv-intro" data-testid="intro-card" data-state={intro?.state ?? 'NONE'}>
        {intro ? (
          <p className="mv-note" data-testid="intro-state">
            {t(enabled ? `mv.intro.${intro.state}` : 'mv.intro.off')}
          </p>
        ) : null}
        {intro?.url ? (
          <DealVideo key={intro.url} src={intro.url} poster={profile.avatar_url ?? undefined} className="mv-intro__video" label={t('mv.intro.title')} testId="intro-video" />
        ) : (
          <div>
            <b>{t('mv.intro.tips')}</b>
            <ul className="mv-intro__tips">
              {TIPS.map((tip) => (
                <li key={tip}>{t(tip)}</li>
              ))}
            </ul>
          </div>
        )}
        {enabled ? <p className="mv-intro__warn">{t('mv.intro.warn')}</p> : null}
        {asking ? (
          <div role="group" aria-label={t('mv.intro.removeAsk')} className="mv-intro__ask">
            <b>{t('mv.intro.removeAsk')}</b>
            <span className="mv-intro__acts">
              <button type="button" className="mv-btn" disabled={busy} onClick={() => void remove()} data-testid="intro-remove-yes">
                {t('mv.intro.removeYes')}
              </button>
              {/* The focus was on "Remove", which is gone now. */}
              <button type="button" className="mv-link" disabled={busy} onClick={() => setAsking(false)} autoFocus>
                {t('mv.cancel')}
              </button>
            </span>
          </div>
        ) : (
          <span className="mv-intro__acts">
            {enabled ? (
              <label className="mv-btn mv-btn--main mv-file" aria-disabled={busy || undefined}>
                {t(intro?.url ? 'mv.intro.replace' : 'mv.intro.pick')}
                <input
                  type="file"
                  accept="video/mp4"
                  disabled={busy}
                  data-testid="intro-file"
                  onChange={(event) => {
                    const file = event.target.files?.[0];
                    event.target.value = '';
                    if (file) void pick(file);
                  }}
                />
              </label>
            ) : null}
            {intro?.url ? (
              <button type="button" className="mv-link" disabled={busy} onClick={() => setAsking(true)} data-testid="intro-remove">
                {t('mv.intro.remove')}
              </button>
            ) : null}
          </span>
        )}
        <div role="status">
          {typeof step === 'number' && step < 100 ? (
            <>
              {t('mv.intro.sending', { n: step })} <progress max={100} value={step} aria-hidden="true" />
            </>
          ) : step === 'checking' || typeof step === 'number' ? (
            t('mv.intro.checking')
          ) : null}
        </div>
        {problem ? (
          <p className="notice notice--warn" role="alert" data-testid="intro-problem">
            {t(`mv.intro.err.${problem}`, limits)}
          </p>
        ) : null}
        {error ? <ErrorState error={error} /> : null}
        {enabled ? <small className="mv-soft">{t('mv.intro.limits', limits)}</small> : null}
      </div>
    </Card>
  );
}
