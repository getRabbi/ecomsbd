'use client';

import '@/lib/market-v2-register';
import './market-v2.css';
import { useId, useState, type FormEvent } from 'react';

import { toast } from '@/components/glass/toast';
import { YouTubeVideo } from '@/components/market/YouTubeVideo';
import { Card, ErrorState } from '@/components/ui';
import { api, ApiError } from '@/lib/api';
import type { CreatorProfileView } from '@/lib/market';
import { useSession } from '@/lib/session';

const PATH = '/market/creator/profile/intro';
const TIPS = ['mv.intro.tip1', 'mv.intro.tip2', 'mv.intro.tip3', 'mv.intro.tip4'] as const;
const STEPS = ['mv.intro.step1', 'mv.intro.step2', 'mv.intro.step3'] as const;

/**
 * The creator's own intro video: what to say, the link to it on YouTube, and what became of
 * it. While the switch is off there is nothing to add; one that is there can still be removed.
 */
export function IntroCard({ profile, onChange }: { profile: CreatorProfileView; onChange: () => void }) {
  const { t, locale } = useSession();
  // What the last answer said, until the profile itself is read again.
  const [latest, setLatest] = useState<CreatorProfileView | null>(null);
  const [read, setRead] = useState(profile);
  if (read !== profile) {
    setRead(profile);
    setLatest(null);
  }
  const [step, setStep] = useState<'checking' | 'removing' | null>(null);
  const [asking, setAsking] = useState(false);
  const [changing, setChanging] = useState(false);
  const [url, setUrl] = useState('');
  const [error, setError] = useState<unknown>(null);

  const { intro = null, intro_enabled: enabled = false } = latest ?? profile;
  const shown = intro?.youtube_id ?? null;
  if (!enabled && !shown) return null;
  const busy = step !== null;

  async function run(what: 'checking' | 'removing', work: () => Promise<void>) {
    setStep(what);
    setError(null);
    try {
      await work();
      setChanging(false);
      onChange();
    } catch (caught) {
      setError(caught);
    } finally {
      setStep(null);
      setAsking(false);
    }
  }

  const save = () =>
    run('checking', async () => {
      const answer = await api.put<CreatorProfileView>(PATH, { url });
      setLatest(answer);
      setUrl('');
      if (answer.intro) toast(t(`mv.intro.${answer.intro.state}`));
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
        {shown ? (
          <YouTubeVideo key={shown} id={shown} title={t('mv.intro.title')} locale={locale} />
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
        {enabled && (!shown || changing) ? (
          <IntroLink
            url={url}
            onUrl={setUrl}
            busy={busy}
            error={error}
            onSave={() => void save()}
            onCancel={
              shown
                ? () => {
                    setChanging(false);
                    setError(null);
                  }
                : undefined
            }
          />
        ) : asking ? (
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
              <button type="button" className="mv-btn mv-btn--main" disabled={busy} onClick={() => setChanging(true)} data-testid="intro-change">
                {t('mv.intro.change')}
              </button>
            ) : null}
            <button type="button" className="mv-link" disabled={busy} onClick={() => setAsking(true)} data-testid="intro-remove">
              {t('mv.intro.remove')}
            </button>
          </span>
        )}
        <div role="status">{step === 'checking' ? t('mv.intro.checking') : null}</div>
        {error && !aboutLink(error) ? <ErrorState error={error} /> : null}
      </div>
    </Card>
  );
}

/** What the API says about the link itself: why it cannot be shown, and what to do. */
const aboutLink = (error: unknown): string | null => (error instanceof ApiError && error.details?.field === 'url' ? error.message : null);

/** The three steps and the field. What was typed stays after an error. */
export function IntroLink({
  url,
  onUrl,
  busy,
  error,
  onSave,
  onCancel,
}: {
  url: string;
  onUrl: (url: string) => void;
  busy: boolean;
  error: unknown;
  onSave: () => void;
  onCancel?: () => void;
}) {
  const { t } = useSession();
  const id = useId();
  const problem = aboutLink(error);
  function submit(event: FormEvent) {
    event.preventDefault();
    if (!busy && url.trim()) onSave();
  }
  return (
    <form className="mv-intro__link" onSubmit={submit}>
      <ol className="mv-intro__tips mv-intro__steps">
        {STEPS.map((step) => (
          <li key={step}>{t(step)}</li>
        ))}
      </ol>
      <label htmlFor={id}>{t('mv.intro.link')}</label>
      <input
        id={id}
        className="input"
        // Not `type="url"`: a link without https:// is fine here.
        type="text"
        inputMode="url"
        autoComplete="off"
        autoCapitalize="none"
        spellCheck={false}
        placeholder="https://youtu.be/…"
        required
        maxLength={500}
        value={url}
        // The focus was on "Change", which is gone now.
        autoFocus={Boolean(onCancel)}
        aria-invalid={problem ? true : undefined}
        aria-describedby={problem ? `${id}-problem` : undefined}
        onChange={(event) => onUrl(event.target.value)}
        data-testid="intro-url"
      />
      {problem ? (
        <p id={`${id}-problem`} className="notice notice--warn" role="alert" data-testid="intro-problem">
          {problem}
        </p>
      ) : null}
      <span className="mv-intro__acts">
        <button type="submit" className="mv-btn mv-btn--main" disabled={busy} data-testid="intro-save">
          {t('mv.intro.save')}
        </button>
        {onCancel ? (
          <button type="button" className="mv-link" disabled={busy} onClick={onCancel}>
            {t('mv.cancel')}
          </button>
        ) : null}
      </span>
    </form>
  );
}
