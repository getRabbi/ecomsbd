'use client';

import dynamic from 'next/dynamic';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { Suspense, useEffect, useState } from 'react';

import { useCreatorActions } from '@/components/market-v2/actions';
import { AskPanel, HirePanel } from '@/components/market-v2/HirePanel';
import { LEFT, Line } from '@/components/market-v2/icons';
import { ProfileHero } from '@/components/market-v2/ProfileHero';
import { About, AlsoLookAt, Channels, resultFacts, Results, Videos } from '@/components/market-v2/ProfileSections';
import { RateList } from '@/components/market-v2/RateList';
import { ReviewBlock } from '@/components/market-v2/ReviewBlock';
import { PageHeader } from '@/components/shell';
import { Card, EmptyState, ErrorState, LoadingBlock } from '@/components/ui';
import { WhenNear } from '@/components/WhenNear';
import { api } from '@/lib/api';
import type { Shortlist } from '@/lib/hire-explore';
import type { StringKey } from '@/lib/i18n';
import { fromPage, markSeen, packagePrice, SEEN_KEY, type CreatorPage, type TodayAnswer } from '@/lib/market-v2';
import { readPref, writePref } from '@/lib/prefs';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

const TodayViewer = dynamic(() => import('@/components/market-v2/TodayViewer').then((m) => m.TodayViewer), { ssr: false });

/**
 * WP "Two personas" (B3), Marketplace V2: a creator's profile in the app, as a shop sees it.
 * One page: who they are, each channel with who checked its numbers, the rates, the videos,
 * the reviews, what their work brought, and beside it the price of the picked package with
 * the fee in it. A part without data is not drawn (D1). Contact details are never shown.
 */
export default function CreatorProfilePage() {
  return (
    <Suspense fallback={null}>
      <Profile />
    </Suspense>
  );
}

function Profile() {
  const { t, locale } = useSession();
  const query = useSearchParams();
  const handle = (query.get('handle') ?? '').replace(/^@/, '');
  const answer = useApi<CreatorPage>(handle ? `/network/creators/${encodeURIComponent(handle)}` : null);
  const lists = useApi<{ items: Shortlist[] }>(handle ? '/shortlists' : null);
  const today = useApi<TodayAnswer>(handle ? '/market/today' : null);
  const actions = useCreatorActions({ lists: lists.data?.items, onListsChanged: lists.reload });
  // The package belongs to its creator: another profile starts at its own first one.
  const [choice, setChoice] = useState<{ handle: string; id: string } | null>(null);
  const [watching, setWatching] = useState(false);
  const [reported, setReported] = useState<string[]>([]);

  if (!handle) {
    // P2 #4: the page keeps its heading, and offers the way to find a creator.
    return (
      <>
        <PageHeader title={t('nav.exploreCreators')} />
        <div className="content">
          <Card>
            <EmptyState
              icon="search"
              title={t('net.p.notFound')}
              action={
                <Link className="btn btn--primary" href="/creators/explore">
                  {t('nav.exploreCreators')}
                </Link>
              }
            />
          </Card>
        </div>
      </>
    );
  }
  const creator = answer.data;
  if (!creator) {
    return (
      <div className="content">
        {answer.error ? <ErrorState error={answer.error} onRetry={answer.reload} /> : <LoadingBlock rows={6} columns={2} />}
      </div>
    );
  }
  const channel = creator.profile ?? creator.channel;
  const subject = { creator: fromPage(creator) };
  const packages = channel?.rate_card?.packages ?? [];
  const wanted = choice?.handle === handle ? choice.id : query.get('package');
  const pack = packages.find((p) => p.id === wanted) ?? packages.find((p) => packagePrice(p.terms).basis === 'TOTAL') ?? packages[0] ?? null;
  const card = today.data?.cards.find((one) => !one.mine && one.by.handle === handle && !reported.includes(one.id)) ?? null;
  const facts = resultFacts(creator, channel, locale);
  const sections: [id: string, label: StringKey, drawn: boolean][] = [
    ['channels', 'mv.p.channels', Boolean(channel?.stats.length)],
    ['rates', 'mv.p.rates', packages.length > 0],
    ['videos', 'mv.p.videos', Boolean(channel?.videos.length)],
    ['reviews', 'mv.p.reviews', true],
    ['results', 'mv.p.results', facts.length > 0],
    ['about', 'mv.p.about', true],
  ];

  return (
    <div className="content" data-testid="creator-profile">
      <div className="mv-page" data-bar={pack ? true : undefined}>
        <Link href="/creators/explore" className="mv-back">
          <Line d={LEFT} size={19} />
          {t('mv.p.back')}
        </Link>
        <ProfileHero
          page={creator}
          channel={channel}
          subject={subject}
          actions={actions}
          today={card}
          onToday={() => {
            if (!card) return;
            writePref(SEEN_KEY, markSeen(readPref(SEEN_KEY), card.id));
            setWatching(true);
          }}
        />
        <div className="mv-profile">
          <div className="mv-profile__main">
            <SectionNav key={handle} sections={sections.filter(([, , drawn]) => drawn).map(([id, label]) => [id, t(label)])} label={t('mv.p.onPage')} />
            {channel?.stats.length ? <Channels stats={channel.stats} /> : null}
            {packages.length ? <RateList packages={packages} picked={pack?.id ?? null} onPick={(id) => setChoice({ handle, id })} /> : null}
            {channel?.videos.length ? <Videos videos={channel.videos} total={channel.video_count} handle={creator.handle} /> : null}
            <WhenNear fallback={<div id="reviews" className="mv-panel mv-wait" />}>
              <ReviewBlock key={handle} path={`/network/creators/${encodeURIComponent(handle)}/reviews`} title={t('mv.p.sellerReviews')} />
            </WhenNear>
            {facts.length ? <Results facts={facts} /> : null}
            <About about={channel?.about ?? null} handle={creator.handle} />
            <WhenNear>
              <AlsoLookAt key={handle} handle={handle} />
            </WhenNear>
          </div>
          <aside className="mv-profile__side">
            {pack ? <HirePanel key={handle} subject={subject} pack={pack} actions={actions} bar /> : <AskPanel subject={subject} actions={actions} />}
          </aside>
        </div>
      </div>
      {watching && card ? (
        <TodayViewer
          cards={[card]}
          at={0}
          onGo={() => undefined}
          onClose={() => setWatching(false)}
          renderAction={(_, close) => (
            <button type="button" className="mv-btn mv-btn--main" onClick={close}>
              {t('mv.today.profile')}
            </button>
          )}
          onReport={async (one, reason) => {
            await api.post(`/market/today/${one.id}/report`, { reason });
            setReported((ids) => [...ids, one.id]);
            setWatching(false);
          }}
          onEnd={async () => undefined}
        />
      ) : null}
      {actions.dialog}
    </div>
  );
}

/** Jumps to the parts of the page; the one being read is dark. */
function SectionNav({ sections, label }: { sections: [id: string, label: string][]; label: string }) {
  const [at, setAt] = useState(sections[0]?.[0]);
  const ids = sections.map(([id]) => id).join();
  useEffect(() => {
    const onScreen = () => {
      const passed = ids.split(',').filter((id) => (document.getElementById(id)?.getBoundingClientRect().top ?? Infinity) < window.innerHeight * 0.4);
      const last = passed.at(-1);
      if (last) setAt(last);
    };
    window.addEventListener('scroll', onScreen, { passive: true });
    return () => window.removeEventListener('scroll', onScreen);
  }, [ids]);
  return (
    <nav className="mv-nav" aria-label={label}>
      {sections.map(([id, text]) => (
        <a key={id} href={`#${id}`} aria-current={at === id ? 'true' : undefined} onClick={() => setAt(id)}>
          {text}
        </a>
      ))}
    </nav>
  );
}
