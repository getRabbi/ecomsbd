'use client';

import '@/lib/studio-final-register';
import '@/lib/studio-work-register';
import './studio.css';
import Link from 'next/link';
import { useState, type ReactNode } from 'react';

import { useNetworkAccess } from '@/components/network/Access';
import { PageHeader } from '@/components/shell';
import { ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import type { HireSettingsView } from '@/lib/hire';
import type { ReceiveMethod } from '@/lib/market-money';
import { verificationState } from '@/lib/personas';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';
import { methodText } from '@/lib/withdraw';

import { Holding, Panel, useSums } from './parts';

const AT = (section: string) => `/studio/settings?s=${section}`;
const ICONS = {
  tick: <path d="m5 12.5 4.5 4.5L19 7.5" />,
  card: (
    <>
      <rect x="3" y="6" width="18" height="13" rx="2" />
      <path d="M3 10.5h18" />
    </>
  ),
  lock: (
    <>
      <rect x="5" y="11" width="14" height="9" rx="2" />
      <path d="M8 11V8a4 4 0 0 1 8 0v3" />
    </>
  ),
  globe: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M3.5 12h17M12 3.5c3 3 3 14 0 17M12 3.5c-3 3-3 14 0 17" />
    </>
  ),
  clock: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 7.5V12l3 2" />
    </>
  ),
  person: (
    <>
      <circle cx="12" cy="8.5" r="3.5" />
      <path d="M5 20c.8-3.8 3.5-5.5 7-5.5s6.2 1.7 7 5.5" />
    </>
  ),
  lines: <path d="M4 7h16M7 12h10M10 17h4" />,
  down: <path d="M12 4v11m0 0 4.5-4.5M12 15l-4.5-4.5M5 20h14" />,
  cross: <path d="M6 6l12 12M18 6 6 18" />,
  screen: (
    <>
      <rect x="4" y="5" width="16" height="11" rx="2" />
      <path d="M9 20h6" />
    </>
  ),
};

/**
 * The Studio's Settings as four groups (Creator Studio final, S6): each line says how it is
 * now and leads to the section that changes it. The sections themselves are the ones of
 * `AppSettings` and the Studio's own payout method and Get verified pages.
 */
export function SettingsHome() {
  const { t, locale, num } = useSums();
  const { setLocale } = useSession();
  const { me } = useShop();
  const access = useNetworkAccess();
  const method = useApi<ReceiveMethod>('/market/creator/receive-method').data;
  const sessions = useApi<unknown[]>('/account/sessions').data;
  const taking = useApi<HireSettingsView>('/hire-settings').data;
  const state = access.data ? verificationState(access.data) : null;
  const left = access.data?.verification?.missing.length ?? 0;
  const verified =
    state === null ? ''
      : state === 'NOT_SUBMITTED' && !left ? t('sg.verify.ready')
        : state === 'VERIFIED' || state === 'IN_REVIEW' || state === 'NEEDS_CHANGES' ? t(`sg.verify.${state}`)
          : t('sg.verify.NOT_SUBMITTED', { n: left });
  return (
    <>
      <PageHeader title={t('acct.title')} />
      <div className="content sf-page" data-testid="studio-settings">
        <div className="sf-half">
          <div className="sf-block">
            <Panel title={t('sg.money')}>
              <ul className="sf-set">
                <Line icon="tick" name={t('sg.verify')} now={verified} href={AT('verification')} act={t('sg.see')} />
                <Line icon="card" name={t('sg.method')} now={method ? methodText(method.masked, locale) ?? t('sg.none') : ''} href={AT('receive')} act={t('sg.change')} />
                <Line icon="lock" name={t('sg.signin')} now={sessions?.length ? t('sg.devices', { n: sessions.length }) : t('sg.signinHint')} href={AT('account')} act={t('sg.see')} />
                <Line
                  icon="globe"
                  name={t('sg.language')}
                  now={t('sg.language.now')}
                  end={
                    <button type="button" className="sf-link" lang={locale === 'bn' ? 'en' : 'bn'} onClick={() => setLocale(locale === 'bn' ? 'en' : 'bn')}>
                      {t('sg.language.other')}
                    </button>
                  }
                />
                <Line icon="screen" name={t('sg.display')} now={t('sg.displayHint')} href={AT('display')} act={t('sg.change')} />
              </ul>
            </Panel>
            <Panel title={t('sg.work')}>
              <ul className="sf-set">
                <Line
                  icon="clock"
                  name={t('sg.taking')}
                  now={taking ? num(t(`sg.taking.${taking.availability_status}`, { n: taking.max_active_hires })) : ''}
                  href="/studio/rate-card"
                  act={t('sg.change')}
                />
                <Line icon="person" name={t('sg.visible')} now={t('sg.visibleHint')} href={AT('visibility')} act={t('sg.change')} />
                <Line icon="lines" name={t('sg.suggest')} now={t('sg.suggestHint')} href={AT('dealprefs')} act={t('sg.change')} />
              </ul>
            </Panel>
          </div>
          <div className="sf-block">
            <TellMe escrow={me?.market_escrow === true} />
            <Panel title={t('sg.privacy')}>
              <ul className="sf-set">
                <Line icon="down" name={t('sg.data')} now={t('sg.dataHint')} href={AT('privacy')} act={t('sg.ask')} />
                <Line icon="cross" name={t('sg.close')} now={t(me?.market_escrow ? 'sg.closeHint' : 'sg.closeHintDue')} href={AT('privacy')} act={t('sg.see')} />
              </ul>
            </Panel>
          </div>
        </div>
      </div>
    </>
  );
}

function Line({ icon, name, now, href, act, end }: { icon: keyof typeof ICONS; name: string; now: string; href?: string; act?: string; end?: ReactNode }) {
  return (
    <li>
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        {ICONS[icon]}
      </svg>
      <span className="sf-grow">
        <b>{name}</b>
        <span className="sf-soft">{now}</span>
      </span>
      {href ? (
        <Link className="sf-link" href={href} aria-label={`${act}: ${name}`}>
          {act}
        </Link>
      ) : (
        end
      )}
    </li>
  );
}

interface Topics {
  topics?: string[];
  muted_topics?: string[];
}
const TOPICS = ['MONEY_AVAILABLE', 'WITHDRAWAL', 'WITHDRAW_AGAIN', 'BRAND', 'DRAFT_DUE', 'NEW_WORK'] as const;
type Topic = (typeof TOPICS)[number];

/** One switch for each thing worth a message. While shops pay straight there is no withdrawal. */
function TellMe({ escrow }: { escrow: boolean }) {
  const { t } = useSums();
  const prefs = useApi<Topics>('/account/notification-preferences');
  const [chosen, setChosen] = useState<string[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const known = prefs.data?.topics ?? [];
  const muted = chosen ?? prefs.data?.muted_topics ?? [];
  const shown = TOPICS.filter((topic) => known.includes(topic) && (escrow || (topic !== 'WITHDRAWAL' && topic !== 'WITHDRAW_AGAIN')));

  async function flip(topic: Topic) {
    const next = muted.includes(topic) ? muted.filter((item) => item !== topic) : [...muted, topic];
    setChosen(next);
    setError(null);
    try {
      await api.patch('/account/notification-preferences', { muted_topics: next });
    } catch (caught) {
      setChosen(muted);
      setError(caught);
    }
  }

  return (
    <Panel title={t('sg.tell')} testId="tell-me">
      {prefs.error && !prefs.data ? <ErrorState error={prefs.error} onRetry={prefs.reload} /> : null}
      {!prefs.data && !prefs.error ? <Holding height={280} /> : null}
      {prefs.data ? (
        <>
          <ul className="sf-set sf-set--tell">
            {shown.map((topic) => (
              <li key={topic}>
                <label>
                  <span className="sf-grow">{t(topic === 'MONEY_AVAILABLE' && !escrow ? 'sg.t.MONEY_DUE' : `sg.t.${topic}`)}</span>
                  <input type="checkbox" checked={!muted.includes(topic)} onChange={() => void flip(topic)} />
                </label>
              </li>
            ))}
          </ul>
          {error ? <ErrorState error={error} /> : null}
          <p className="sf-soft">{t('sg.tellHint')}</p>
          <Link className="sf-link" href={AT('notifications')}>
            {t('sg.tellMore')}
          </Link>
        </>
      ) : null}
    </Panel>
  );
}
