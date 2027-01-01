'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useEffect, useId, useRef, useState, type ReactNode } from 'react';

import { Frame, Title } from '@/components/login/Frame';
import s from '@/components/login/login.module.css';
import { Form, Go, Note } from '@/components/login/parts';
import { useRequest } from '@/components/login/use-request';
import { api, ApiError } from '@/lib/api';
import { platformName } from '@/lib/channel';
import { DISTRICT_BN } from '@/lib/district-names';
import { LEGAL } from '@/lib/legal-paths';
import { CHANNEL_PLATFORMS, DISTRICTS, nicheOptions, type CreatorProfileView, type Niche } from '@/lib/market';
import { forgetRef, rememberRef } from '@/lib/market-growth';
import { forgetInvite, rememberInvite } from '@/lib/personas';
import { asHandle, followerCount, handleFrom, MAIN_DISTRICTS, SETUP_STEPS, setupStep, toggle, TOPICS_MAX, TOPICS_MIN, type SetupStep } from '@/lib/setup';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

import { Chips, LogOut, saveProblem, Swap, useSetupWords } from './parts';
import { useHandleCheck } from './use-handle-check';
import c from './setup.module.css';

type Problem = 'name' | 'handle' | 'topics' | 'link' | 'districts' | 'agree';
type Channel = { id: string; platform: string; url: string };

/** What the address of an invite link says is kept in this browser until the page exists. */
const kept = (read: (search: string, storage: Storage) => string | null) =>
  typeof window === 'undefined' ? null : read(window.location.search, window.localStorage);

/**
 * A creator's four short steps (D26). Every answer is saved as it is given, so the phone and
 * the web go on at the same place. `profile` is null until the first step has made the Studio.
 */
export function CreatorSetup({ profile, onSeller }: { profile: CreatorProfileView | null; onSeller?: () => void }) {
  const { t, locale, digits, fill } = useSetupWords();
  const router = useRouter();
  const { me, switchShop } = useShop();
  const { run } = useRequest();
  const first = profile ? (setupStep(profile.next_step) ?? 3) : 0;
  const [at, setAt] = useState<SetupStep>(first);
  const [problem, setProblem] = useState<Problem | null>(null);
  const [failure, setFailure] = useState<string | null>(null);

  const [name, setName] = useState(profile?.display_name ?? me?.display_name ?? '');
  const [typed, setTyped] = useState<string | null>(null);
  const handle = profile?.handle ?? typed ?? handleFrom(name);
  const check = useHandleCheck(handle, !profile?.handle);
  /** The name the API refused when it was saved; somebody was faster than the check. */
  const [refused, setRefused] = useState<{ handle: string; state: 'taken' | 'reserved' | 'format' } | null>(null);
  const state = refused?.handle === handle ? refused.state : check;
  const made = useRef<string | null>(null);
  const [ref] = useState(() => kept(rememberRef));
  const [invite] = useState(() => kept(rememberInvite));

  const topics = useApi<{ niches: Niche[] }>(profile ? '/market/creator/onboarding' : null);
  const [picked, setPicked] = useState<string[]>(profile?.niches ?? []);
  const topicNames = nicheOptions(topics.data?.niches, locale);

  const channels = useApi<{ items: Channel[] }>(profile && at === 2 ? '/market/creator/channels' : null);
  const there = channels.data?.items ?? [];
  const [platform, setPlatform] = useState<string>(CHANNEL_PLATFORMS[0]);
  const [url, setUrl] = useState('');
  const [followers, setFollowers] = useState('');

  const [districts, setDistricts] = useState<string[]>(profile?.audience_districts ?? []);
  const [more, setMore] = useState(false);
  const [agree, setAgree] = useState(false);

  const id = useId();
  const form = useRef<HTMLFormElement>(null);
  useEffect(() => {
    // The box or the first choice that needs an answer.
    if (problem) form.current?.querySelector<HTMLElement>('[aria-invalid], [data-problem] button')?.focus();
  }, [problem]);

  function wrong(): Problem | null {
    if (at === 0) return name.trim().length < 2 ? 'name' : !handle || state === 'format' || state === 'taken' || state === 'reserved' ? 'handle' : null;
    if (at === 1) return picked.length < TOPICS_MIN ? 'topics' : null;
    if (at === 2) return url.trim() || there.length ? null : 'link';
    return !districts.length ? 'districts' : !agree ? 'agree' : null;
  }

  async function saveWho() {
    if (!profile && !made.current) {
      const answer = await api.post<{ tenant_id: string }>('/creators', { display_name: name.trim(), referrer_handle: ref, invite });
      made.current = answer.tenant_id;
      forgetRef(window.localStorage);
      forgetInvite(window.localStorage);
    }
    const changes = {
      ...(name.trim() === profile?.display_name ? {} : { display_name: name.trim() }),
      ...(profile?.handle ? {} : { handle }),
    };
    if (Object.keys(changes).length) await api.patch('/market/creator/profile', changes);
    if (made.current) await switchShop(made.current, '/studio/setup');
  }

  const save: (() => Promise<unknown>)[] = [
    saveWho,
    () => api.patch('/market/creator/profile', { niches: picked }),
    async () => {
      if (url.trim()) await api.post('/market/creator/channels', { platform, url: url.trim(), followers_declared: followerCount(followers) });
      setUrl('');
    },
    async () => {
      await api.patch('/market/creator/profile', { audience_districts: districts });
      await api.post('/market/creator/terms', { version: profile?.terms_version });
      router.replace('/studio');
    },
  ];

  async function next() {
    const missing = wrong();
    setProblem(missing);
    setFailure(null);
    if (missing) return;
    await run(async () => {
      try {
        await save[at]!();
      } catch (caught) {
        const reason = caught instanceof ApiError && caught.details?.field === 'handle' ? caught.details.reason : null;
        if (reason === 'taken' || reason === 'reserved' || reason === 'format') {
          setRefused({ handle, state: reason });
          setProblem('handle');
        } else setFailure(saveProblem(caught, t));
        return;
      }
      if (at < 3 && profile) setAt((at + 1) as SetupStep);
    });
  }

  function back() {
    setProblem(null);
    setFailure(null);
    setAt((at - 1) as SetupStep);
  }

  const missing = (which: Problem, text: string): ReactNode =>
    problem === which ? (
      <p id={`${id}-${which}`} className={s.missing} role="alert">
        {text}
      </p>
    ) : null;
  const bad = (which: Problem) => (problem === which ? { 'aria-invalid': true, 'aria-describedby': `${id}-${which}` } : {});
  const clear = (which: Problem) => {
    if (problem === which) setProblem(null);
    setFailure(null);
  };
  const place = (value: string) => ({ value, label: locale === 'bn' ? (DISTRICT_BN[value] ?? value) : value });
  const everywhere = districts.length === DISTRICTS.length;
  const shown = name.trim() || t.creator.unnamed;
  const names = topicNames.filter((topic) => picked.includes(topic.value)).map((topic) => topic.label);

  const titles = [
    [t.creator.who, t.creator.whoLine],
    [t.creator.topics, fill(t.creator.topicsLine, { n: digits(picked.length) })],
    [t.creator.channel, there.length ? t.creator.another : t.creator.channelLine],
    [t.creator.viewers, t.creator.viewersLine],
  ] as const;

  return (
    <Frame
      foot={<LogOut />}
      aside={{
        label: t.creator.preview,
        card: (
          <div className={c.preview}>
            {profile?.avatar_url ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img className={c.photo} src={profile.avatar_url} alt="" />
            ) : (
              <div className={c.cover} />
            )}
            <div className={c.about}>
              {profile?.avatar_url ? null : (
                <span className={c.letter} aria-hidden="true">
                  {Array.from(shown)[0]!.toUpperCase()}
                </span>
              )}
              <h2>{shown}</h2>
              {handle ? <p>@{handle}</p> : null}
              <p className={c.topics}>{names.slice(0, 3).join(', ') || t.creator.noTopicsYet}</p>
              <span className={c.check}>{t.creator.check}</span>
            </div>
          </div>
        ),
      }}
    >
      <div>
        <ol className={c.bars} aria-hidden="true">
          {Array.from({ length: SETUP_STEPS }, (_, index) => (
            <li key={index} data-state={index < at ? 'done' : index === at ? 'now' : undefined} />
          ))}
        </ol>
        <p className={c.at}>{fill(t.creator.at, { n: digits(at + 1) })}</p>
      </div>
      <Title key={at} moved line={titles[at]![1]}>
        {titles[at]![0]}
      </Title>
      <Form ref={form} tall data-testid="creator-setup" onSend={next}>
        {at === 0 ? (
          <>
            <div>
              <label htmlFor={`${id}-who`}>{t.creator.name}</label>
              <input
                id={`${id}-who`}
                className={s.box}
                autoComplete="name"
                maxLength={80}
                value={name}
                {...bad('name')}
                onChange={(event) => {
                  setName(event.target.value);
                  clear('name');
                }}
              />
              {missing('name', t.creator.noName)}
            </div>
            <div>
              <label htmlFor={`${id}-as`}>{t.creator.handle}</label>
              <div className={c.handle}>
                <span aria-hidden="true">ecomsbd.com/@</span>
                <input
                  id={`${id}-as`}
                  autoComplete="off"
                  autoCapitalize="none"
                  spellCheck={false}
                  readOnly={Boolean(profile?.handle)}
                  value={handle}
                  aria-invalid={problem === 'handle' ? true : undefined}
                  aria-describedby={`${id}-state`}
                  onChange={(event) => {
                    setTyped(asHandle(event.target.value));
                    clear('handle');
                  }}
                />
              </div>
              <p id={`${id}-state`} className={c.state} role="status" data-state={state ?? undefined} data-bad={problem === 'handle' ? '' : undefined}>
                {profile?.handle ? t.creator.handleKept : state ? t.creator.states[state] : problem === 'handle' ? t.creator.states.format : null}
              </p>
            </div>
          </>
        ) : null}
        {at === 1 ? (
          <div data-problem={problem === 'topics' ? '' : undefined}>
            <Chips
              legend={t.creator.topics}
              unseen
              options={topicNames}
              picked={picked}
              onPick={(value) => {
                setPicked((now) => toggle(now, value, TOPICS_MAX));
                clear('topics');
              }}
            />
            {missing('topics', t.creator.noTopics)}
          </div>
        ) : null}
        {at === 2 ? (
          <>
            {there.length ? (
              <ul className={c.kept} aria-label={t.creator.channelKept}>
                {there.map((channel) => (
                  <li key={channel.id}>
                    <strong>{platformName(channel.platform.toLowerCase())}</strong> {channel.url.replace(/^https?:\/\/(www\.)?/, '')}
                  </li>
                ))}
              </ul>
            ) : null}
            <Chips
              legend={t.creator.channel}
              unseen
              options={CHANNEL_PLATFORMS.map((value) => ({ value, label: platformName(value.toLowerCase()) }))}
              picked={[platform]}
              onPick={setPlatform}
            />
            <div>
              <label htmlFor={`${id}-url`}>{t.creator.link}</label>
              <input
                id={`${id}-url`}
                className={s.box}
                type="text"
                inputMode="url"
                autoCapitalize="none"
                spellCheck={false}
                maxLength={300}
                placeholder={PLACEHOLDER[platform]}
                value={url}
                {...bad('link')}
                onChange={(event) => {
                  setUrl(event.target.value);
                  clear('link');
                }}
              />
              {missing('link', t.creator.noLink)}
            </div>
            <div>
              <label htmlFor={`${id}-followers`}>{t.creator.followers}</label>
              <input id={`${id}-followers`} className={s.box} inputMode="numeric" autoComplete="off" value={followers} onChange={(event) => setFollowers(event.target.value)} />
            </div>
          </>
        ) : null}
        {at === 3 ? (
          <>
            <div data-problem={problem === 'districts' ? '' : undefined}>
              <Chips
                legend={t.creator.viewers}
                unseen
                options={[
                  { value: '', label: t.creator.all },
                  ...(more ? DISTRICTS : [...MAIN_DISTRICTS, ...(everywhere ? [] : districts.filter((value) => !MAIN_DISTRICTS.includes(value)))]).map(place),
                ]}
                picked={everywhere ? [''] : districts}
                onPick={(value) => {
                  setDistricts(value === '' ? (everywhere ? [] : [...DISTRICTS]) : everywhere ? [value] : toggle(districts, value));
                  clear('districts');
                }}
              >
                {more ? null : (
                  <button type="button" className={c.more} onClick={() => setMore(true)}>
                    {t.creator.more}
                  </button>
                )}
              </Chips>
              {missing('districts', t.creator.noViewers)}
            </div>
            <div>
              <label className={`${s.check} ${c.agree}`}>
                <input
                  type="checkbox"
                  checked={agree}
                  {...bad('agree')}
                  onChange={(event) => {
                    setAgree(event.target.checked);
                    clear('agree');
                  }}
                />
                <span>{t.creator.agree}</span>
              </label>
              <Link href={LEGAL.terms[locale]} target="_blank" className={c.rules}>
                {t.creator.rules}
              </Link>
              {missing('agree', t.creator.noAgree)}
            </div>
          </>
        ) : null}
        {failure ? <Note tone="bad">{failure}</Note> : null}
        <div className={c.buttons}>
          {at > 0 ? (
            <button type="button" className={s.plain} onClick={back}>
              {t.back}
            </button>
          ) : null}
          <Go>{at === 3 ? t.creator.finish : t.next}</Go>
        </div>
      </Form>
      {onSeller && at === 0 ? <Swap ask={t.creator.swap} go={t.creator.swapGo} onClick={onSeller} /> : null}
    </Frame>
  );
}

const PLACEHOLDER: Record<string, string> = {
  FACEBOOK_PAGE: 'facebook.com/yourpage',
  FACEBOOK_PROFILE: 'facebook.com/yourname',
  INSTAGRAM: 'instagram.com/yourname',
  TIKTOK: 'tiktok.com/@yourname',
  YOUTUBE: 'youtube.com/@yourname',
  WHATSAPP_CHANNEL: 'whatsapp.com/channel/…',
};
