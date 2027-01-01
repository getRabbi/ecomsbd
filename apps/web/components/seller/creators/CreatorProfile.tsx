'use client';

import '@/lib/network-screen-register';
import '@/lib/market-v2-register';
import '@/lib/seller-register';
import '@/components/market-v2/market-v2.css';
import '@/components/studio/studio.css';
import '../seller.css';
import dynamic from 'next/dynamic';
import Link from 'next/link';
import { useState } from 'react';

import { MessageButton, useCreatorActions } from '@/components/market-v2/actions';
import { SaveButton } from '@/components/market-v2/CreatorCardV2';
import { Face, Photo } from '@/components/market-v2/Face';
import { Line, SHARE } from '@/components/market-v2/icons';
import { MeetCreator } from '@/components/market-v2/MeetCreator';
import { About, AlsoLookAt, Videos } from '@/components/market-v2/ProfileSections';
import { ReviewBlock } from '@/components/market-v2/ReviewBlock';
import { toast } from '@/components/glass/toast';
import { PageHeader } from '@/components/shell';
import { Holding, Nothing, Panel, Pill, useAddress, useSums } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import { WhenNear } from '@/components/WhenNear';
import { api } from '@/lib/api';
import { availabilityLine, jobTitle, percent, platformName, type ChannelStat } from '@/lib/channel';
import { featureOpen } from '@/lib/features';
import type { Shortlist, WithYou } from '@/lib/hire-explore';
import type { StringKey } from '@/lib/i18n';
import { ratingText } from '@/lib/market-trust';
import { cardWords, firstName, fromPage, hasPublicPage, markSeen, packagePrice, platformLabel, SEEN_KEY, shortCount, sourceKey, type CreatorPage, type TodayAnswer } from '@/lib/market-v2';
import { SITE, type NetLocale } from '@/lib/network';
import { readPref, writePref } from '@/lib/prefs';
import { SELL } from '@/lib/seller-find';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';
import { categoryText } from '@/lib/words';

import { HireOffer } from './HireOffer';
import { SellOffer } from './SellOffer';

const TodayViewer = dynamic(() => import('@/components/market-v2/TodayViewer').then((m) => m.TodayViewer), { ssr: false });

/**
 * A creator's page as a shop sees it (seller app final, S4): who they are and what is
 * measured, what they did for this shop, their channels and reviews, and beside it the
 * offer: a paid job where both sides may (D9), selling on commission everywhere else.
 * Contact details are never shown.
 */
export function CreatorProfile() {
  const { t, locale } = useSums();
  const { params, go } = useAddress();
  const { me, can } = useShop();
  const handle = (params.get('handle') ?? '').replace(/^@/, '');
  const answer = useApi<CreatorPage>(handle ? `/network/creators/${encodeURIComponent(handle)}` : null);
  const lists = useApi<{ items: Shortlist[] }>(handle ? '/shortlists' : null);
  const today = useApi<TodayAnswer>(handle ? '/market/today' : null);
  const actions = useCreatorActions({ lists: lists.data?.items, onListsChanged: lists.reload });
  const [watching, setWatching] = useState(false);
  const [reported, setReported] = useState<string[]>([]);
  // Gone at once for the shop that reported it; the next answer leaves it out.
  const [introGone, setIntroGone] = useState<string | null>(null);

  if (!handle) {
    // P2 #4: the page keeps its heading, and offers the way to find a creator.
    return (
      <>
        <PageHeader title={t('nav.findCreators')} />
        <div className="content">
          <Nothing title={t('net.p.notFound')}>
            <Link className="sf-btn sf-btn--main" href="/creators/explore">
              {t('nav.findCreators')}
            </Link>
          </Nothing>
        </div>
      </>
    );
  }
  // The page of the creator before this one stays only until this one answers.
  const page = answer.data && !answer.refreshing ? answer.data : answer.data?.handle === handle ? answer.data : null;
  const back = (
    <Link href="/creators/explore" className="sl-backlink">
      {t('s.cp.back')}
    </Link>
  );
  if (!page || !me) {
    return (
      <div className="content">
        <div className="sf-page">
          {back}
          {answer.error ? <ErrorState error={answer.error} onRetry={answer.reload} /> : <Holding height={420} />}
        </div>
      </div>
    );
  }
  const channel = page.profile ?? page.channel;
  const creator = fromPage(page);
  const subject = { creator };
  const packages = channel?.rate_card?.packages ?? [];
  // D9: a price or an order only where the shop, this person and the creator all may.
  const jobs = featureOpen(me, 'direct_hire') && can('hire.manage');
  const hiring = jobs && creator.hireOpen && packages.length > 0;
  const goal = params.get('goal');
  const wanted = params.get('package');
  const pack =
    packages.find((one) => one.id === wanted) ??
    packages.filter((one) => one.format === goal).sort((a, b) => (packagePrice(a.terms).paisa ?? 0) - (packagePrice(b.terms).paisa ?? 0))[0] ??
    packages.find((one) => packagePrice(one.terms).basis === 'TOTAL') ??
    null;
  const card = today.data?.cards.find((one) => !one.mine && one.by.handle === handle && !reported.includes(one.id)) ?? null;
  const intro = introGone !== handle && page.intro?.youtube_id ? page.intro : null;
  const name = firstName(creator.name);

  return (
    <div className="content" data-testid="creator-profile">
      <div className="sf-page sl-profile" data-bar>
        {back}
        <div className="sl-profile__cols">
          <div className="sl-profile__main">
            <section className="sf-card sl-who" data-testid="creator-hero" data-first>
              <div className="sl-who__photo">
                <Photo name={creator.name} url={creator.photo} niche={creator.niches[0]} eager />
              </div>
              <div className="sl-who__in">
                <div className="sl-who__top">
                  <h1>{creator.name}</h1>
                  {creator.verified ? <Pill tone="good">{t('mv.verified')}</Pill> : null}
                  <span className="sl-who__acts">
                    {actions.gate === 'open' ? <MessageButton creator={creator} actions={actions} label={t('mv.message')} testId="profile-message" /> : null}
                    {hasPublicPage(page) ? <Share page={page} /> : null}
                    <SaveButton subject={subject} actions={actions} className="sl-save" />
                  </span>
                </div>
                <p className="sl-soft">
                  {[`@${page.handle}`, creator.districts[0], availabilityLine(channel?.availability ?? null, locale as NetLocale)].filter(Boolean).join(', ')}
                </p>
                <p className="breakall">{locale === 'bn' ? (page.bio_bn ?? page.bio_en) : (page.bio_en ?? page.bio_bn)}</p>
                <Facts page={page} views={creator.views} />
                <div className="sl-tags">
                  {page.niches.map((niche) => (
                    <span key={niche}>{categoryText(niche, locale)}</span>
                  ))}
                  {(channel?.badges ?? [])
                    .filter((code) => BADGES.includes(code))
                    .map((code) => (
                      <span key={code}>{t(`hire.g.badge.${code}` as StringKey)}</span>
                    ))}
                </div>
                {hasPublicPage(page) ? null : (
                  <p className="sf-soft" role="note" data-testid="private-profile">
                    {t('mv.p.private')}
                  </p>
                )}
                {card ? (
                  <button
                    type="button"
                    className="sl-who__today"
                    data-testid="profile-today"
                    onClick={() => {
                      writePref(SEEN_KEY, markSeen(readPref(SEEN_KEY), card.id));
                      setWatching(true);
                    }}
                  >
                    <Face name={creator.name} url={card.image_url ?? creator.photo} niche={creator.niches[0]} size={40} />
                    <span>
                      <b>{cardWords(card, t as never, locale).line}</b>
                      <small>{t('mv.p.seeToday', { name })}</small>
                    </span>
                  </button>
                ) : null}
              </div>
            </section>
            {page.with_you?.orders ? <Together name={name} of={page.with_you} /> : null}
            {page.job ? (
              <section className="sf-card sl-openjob" data-first data-testid="open-job">
                <span>
                  <b>{t('s.cp.job', { name })}</b>
                  <small>{jobTitle(page.job.title, locale)}</small>
                </span>
                <Link className="sf-btn sf-btn--soft" href={`/creators/hires/${page.job.id}`}>
                  {t('s.offer.follow')}
                </Link>
              </section>
            ) : null}
            {intro ? <MeetCreator key={intro.youtube_id} page={page} intro={intro} onReported={() => setIntroGone(handle)} /> : null}
            {channel?.stats.length ? <ChannelTable stats={channel.stats} /> : null}
            {channel?.videos.length ? <Videos videos={channel.videos} total={channel.video_count} handle={page.handle} open={hasPublicPage(page)} /> : null}
            <WhenNear fallback={<Holding height={200} />}>
              <ReviewBlock key={handle} path={`/network/creators/${encodeURIComponent(handle)}/reviews`} title={t('s.cp.say')} />
            </WhenNear>
            <About about={channel?.about ?? null} handle={page.handle} open={hasPublicPage(page)} />
            <WhenNear>
              <AlsoLookAt key={handle} handle={handle} priced={jobs} />
            </WhenNear>
          </div>
          <aside className="sl-profile__side">
            {hiring && pack && goal !== SELL ? (
              <HireOffer
                key={handle}
                handle={handle}
                name={creator.name}
                niche={creator.niches[0]}
                packages={packages}
                start={{ packageId: pack.id, rush: params.get('rush') === '1' }}
                onSell={() => go({ goal: SELL }, 'replace')}
              />
            ) : (
              <SellOffer key={handle} subject={subject} actions={actions} closed={jobs && !hiring && goal !== null && goal !== SELL} onHire={hiring ? () => go({ goal: null }, 'replace') : undefined} />
            )}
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

const BADGES = ['VERIFIED_VIEWS', 'TOP_RATED', 'ON_TIME_PRO', 'RISING', 'LIVE_SELLER'];

function Share({ page }: { page: CreatorPage }) {
  const { t } = useSums();
  async function share() {
    const url = `${SITE}/@${page.handle}`;
    try {
      if (navigator.share) await navigator.share({ title: page.display_name, url });
      else {
        await navigator.clipboard.writeText(url);
        toast(t('mv.p.shared'));
      }
    } catch {
      // Closed without sharing.
    }
  }
  return (
    <button type="button" className="mv-icon" onClick={() => void share()} aria-label={t('mv.p.share')}>
      <Line d={SHARE} />
    </button>
  );
}

/** Four measured things, each with what it was measured on; "New" where there is too little (D10). */
function Facts({ page, views }: { page: CreatorPage; views: number | null }) {
  const { t, locale, num } = useSums();
  const share = (bps: number | null | undefined, band: string | null | undefined, of: 's.cp.ofOrders' | 's.cp.ofJobs', few: 's.cp.fewOrders' | 's.cp.fewJobs'): [string, string] =>
    bps == null ? [t('s.find.new'), t(few)] : [percent(bps, locale as NetLocale), band ? t(of, { band: num(band) }) : ''];
  const facts: [StringKey, [string, string]][] = [
    ...(views ? ([['s.home.views', [shortCount(views, locale), t('s.cp.recent')]]] as [StringKey, [string, string]][]) : []),
    ['s.find.arrive', share(page.arrive_bps, page.arrive_of, 's.cp.ofOrders', 's.cp.fewOrders')],
    ['s.home.onTime', share(page.on_time_bps, page.on_time_of, 's.cp.ofJobs', 's.cp.fewJobs')],
    ['mv.x.row.rating', page.reviews && page.rating_avg ? [ratingText(page.rating_avg, locale), t('mv.p.fact.reviews', { n: page.reviews })] : [t('s.find.new'), t('s.cp.noReviews')]],
  ];
  return (
    <dl className="sl-who__facts">
      {facts.map(([label, [value, note]]) => (
        <div key={label}>
          <dt>{t(label)}</dt>
          <dd>
            <b>{value}</b>
            <small>{note}</small>
          </dd>
        </div>
      ))}
    </dl>
  );
}

/** What they did for this shop in the last 30 days, from its own orders. */
function Together({ name, of }: { name: string; of: WithYou }) {
  const { t, money, count } = useSums();
  return (
    <section className="sf-card sl-together" data-first data-testid="with-you">
      <h2>{t('s.cp.together', { name })}</h2>
      <p>
        <b>{of.delivered ? t('s.cp.brought', { n: count(of.delivered), days: count(of.days), sum: money(of.sales_paisa) }) : t('s.cp.onWay', { n: count(of.orders), days: count(of.days) })}</b>{' '}
        {of.commission_paisa ? t('s.cp.earned', { name, sum: money(of.commission_paisa) }) : ''} {of.returned ? t('s.cp.backN', { n: count(of.returned), all: count(of.finished) }) : ''}
      </p>
    </section>
  );
}

/** Each channel and who checked its numbers; a list on a phone (M4). */
function ChannelTable({ stats }: { stats: ChannelStat[] }) {
  const { t, locale, day } = useSums();
  return (
    <Panel title={t('mv.p.channels')} testId="creator-stats">
      <table className="sl-table sl-stack">
        <thead>
          <tr>
            <th scope="col">{t('s.cp.channel')}</th>
            <th scope="col">{t('mv.x.row.followers')}</th>
            <th scope="col">{t('s.home.views')}</th>
            <th scope="col">{t('mv.x.row.engagement')}</th>
            <th scope="col">{t('s.cp.source')}</th>
          </tr>
        </thead>
        <tbody>
          {stats.map((stat) => {
            const source = sourceKey(stat);
            const platform = platformLabel(stat.platform) || platformName(stat.platform);
            const cell = (value: string | null) => value ?? <span className="sf-soft">{t('mv.x.unknown')}</span>;
            return (
              <tr key={`${stat.platform}:${stat.url}`}>
                <th scope="row">
                  <a href={stat.url} target="_blank" rel="noopener noreferrer" aria-label={t('mv.p.openChannel', { platform })}>
                    {platform}
                  </a>
                </th>
                <td data-label={t('mv.x.row.followers')}>{cell(stat.followers === null ? null : shortCount(stat.followers, locale))}</td>
                <td data-label={t('s.home.views')}>{cell(stat.median_views === null ? null : shortCount(stat.median_views, locale))}</td>
                <td data-label={t('mv.x.row.engagement')}>{cell(stat.engagement_bps === null ? null : percent(stat.engagement_bps, locale as NetLocale))}</td>
                <td data-label={t('s.cp.source')}>
                  <Pill tone={source === 'mv.p.src.told' ? 'plain' : 'good'}>{t(source, { date: stat.read_at ? day(stat.read_at) : '' })}</Pill>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </Panel>
  );
}
