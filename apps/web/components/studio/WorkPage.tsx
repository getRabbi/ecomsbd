'use client';

import '@/lib/network-screen-register';
import '@/lib/studio-final-register';
import '@/lib/studio-work-register';
import './studio.css';
import Link from 'next/link';
import { useState, type ReactNode } from 'react';

import { toast } from '@/components/glass/toast';
import { ContractCard } from '@/components/market/ContractCard';
import { useNetworkAccess } from '@/components/network/Access';
import { PageHeader } from '@/components/shell';
import { ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import { formatName, platformName, termsLine } from '@/lib/channel';
import { featureOpen } from '@/lib/features';
import { OPEN_BIDS, type BidView, type HireView } from '@/lib/hire-work';
import { offerExtras, type ApplicationView, type ContractView, type InviteView, type SampleView } from '@/lib/market-deals';
import { useShop } from '@/lib/shop';
import { notShown } from '@/lib/standing';
import { dueDay, payHint, sortHires, WORK_STEPS, workAt, workNow, workTab, WORK_TABS, type WorkHire, type WorkTab } from '@/lib/studio-work';
import { useReviewDeals } from '@/lib/use-review-deals';
import { useApi, type AsyncState } from '@/lib/useApi';

import { Holding, Nothing, Panel, Pill, Thumb, useAddress, useSums, useTitle } from './parts';
import { NotShown } from './Standing';

type Items<T> = AsyncState<{ items: T[] }>;
type MyBid = BidView & { title?: string; created_at?: string };
const FEW = 3;

/**
 * My work (Creator Studio final, S6): the running jobs on their five steps, then what waits
 * for a yes or a no; the other lists are tabs. `/studio/deals` and `/studio/hires` lead here.
 */
export function WorkPage() {
  const { t, count } = useSums();
  const { me } = useShop();
  const { params, go } = useAddress();
  // D7: paid jobs exist here only once they are open for this Studio.
  const jobs = Boolean(me?.hires_open || featureOpen(me, 'direct_hire') || featureOpen(me, 'campaigns'));
  const tab = workTab(params.get('tab'), jobs);
  const [now] = useState(() => Date.now());
  const hires = useApi<{ items: HireView[] }>(jobs ? '/hires' : null);
  const bids = useApi<{ items: MyBid[] }>(jobs ? '/opportunities/bids/mine' : null);
  const contracts = useApi<{ items: ContractView[] }>('/market/contracts');
  const invites = useApi<{ items: InviteView[] }>('/market/invites', { state: 'PENDING' });
  const applications = useApi<{ items: ApplicationView[] }>('/market/applications');

  const sorted = sortHires((hires.data?.items ?? []) as WorkHire[], now);
  const deals = contracts.data?.items ?? [];
  const running = deals.filter((deal) => deal.status !== 'ENDED');
  const ended = deals.filter((deal) => deal.status === 'ENDED');
  const open = (bids.data?.items ?? []).filter((bid) => OPEN_BIDS.includes(bid.state));
  const countered = open.filter((bid) => bid.state === 'COUNTERED');
  const waiting = open.filter((bid) => bid.state !== 'COUNTERED');
  const asked = (applications.data?.items ?? []).filter((item) => item.state === 'PENDING');
  const pending = invites.data?.items ?? [];

  const numbers: Partial<Record<WorkTab, number>> = {
    hires: sorted.running.length,
    applications: asked.length + waiting.length,
    offers: sorted.offers.length + pending.length + countered.length,
    links: running.length,
    finished: sorted.ended.length + ended.length,
  };
  const offers = (few?: number) => (
    <Offers
      few={few}
      hires={sorted.offers}
      invites={pending}
      bids={countered}
      onChanged={() => {
        invites.reload();
        contracts.reload();
        hires.reload();
        bids.reload();
      }}
    />
  );
  const offersReady = !waits(invites) && !waits(hires) && !waits(bids);

  return (
    <>
      <PageHeader title={t('nav.myWork')} />
      <div className="content sf-page" data-testid="my-work">
        <nav className="sf-tabs" aria-label={t('nav.myWork')}>
          {WORK_TABS.filter((key) => jobs || key !== 'hires').map((key) => (
            <button key={key} type="button" aria-current={tab === key ? 'page' : undefined} onClick={() => go({ tab: key, reviews: null }, 'replace')} data-testid={`work-tab-${key}`}>
              {t(`wk.tab.${key}`)}
              {numbers[key] ? ` (${count(numbers[key])})` : ''}
            </button>
          ))}
        </nav>

        {tab === 'hires' ? (
          <Tab answers={[hires]} height={320}>
            {sorted.running.length ? (
              sorted.running.map((hire) => <HireCard key={hire.id} hire={hire} now={now} />)
            ) : (
              <Panel>
                <Nothing title={t('wk.none.hires')} hint={t('wk.none.hiresHint')}>
                  <FindWork />
                </Nothing>
              </Panel>
            )}
            {offersReady && numbers.offers ? (
              <Panel
                title={t('wk.offers')}
                testId="work-offers"
                aside={
                  numbers.offers > FEW ? (
                    <button type="button" className="sf-link" onClick={() => go({ tab: 'offers' }, 'push')}>
                      {t('wk.seeAll')}
                    </button>
                  ) : null
                }
              >
                {offers(FEW)}
              </Panel>
            ) : null}
          </Tab>
        ) : null}

        {tab === 'offers' ? (
          <Tab answers={[invites, hires, bids]} height={260}>
            <Panel testId="work-offers">
              {numbers.offers ? (
                offers()
              ) : (
                <NoOffers />
              )}
            </Panel>
          </Tab>
        ) : null}

        {tab === 'applications' ? (
          <Tab answers={[applications, bids]} height={260}>
            <Applications asked={asked} bids={waiting} onChanged={() => (applications.reload(), bids.reload())} />
          </Tab>
        ) : null}

        {tab === 'links' ? (
          <Tab answers={[contracts]} height={320}>
            {running.length ? (
              <Deals deals={running} onChanged={contracts.reload} />
            ) : (
              <Panel>
                <Nothing title={t('wk.none.links')} hint={t('wk.none.linksHint')}>
                  <FindWork />
                </Nothing>
              </Panel>
            )}
            {/* Without paid jobs this is the first tab: what waits for an answer stands here too. */}
            {!jobs && pending.length ? (
              <Panel title={t('wk.offers')} testId="work-offers">
                {offers(FEW)}
              </Panel>
            ) : null}
          </Tab>
        ) : null}

        {tab === 'finished' ? (
          <Tab answers={[hires, contracts]} height={260}>
            <Panel testId="work-finished">
              {numbers.finished ? (
                <ul className="sf-jobs">
                  {sorted.ended.map((hire) => (
                    <EndedHire key={hire.id} hire={hire} />
                  ))}
                </ul>
              ) : (
                <Nothing title={t('wk.none.finished')} hint={t('wk.none.finishedHint')}>
                  <FindWork />
                </Nothing>
              )}
            </Panel>
            {ended.length ? <Deals deals={ended} onChanged={contracts.reload} /> : null}
          </Tab>
        ) : null}

        {tab === 'samples' ? <Samples /> : null}
      </div>
    </>
  );
}

function waits(answer: Pick<Items<unknown>, 'loading' | 'data' | 'error'>): boolean {
  return answer.loading && !answer.data && !answer.error;
}

/** A tab's lists: a place of the same height until they answer, and what failed to load. */
function Tab({ answers, height, children }: { answers: Pick<Items<unknown>, 'loading' | 'data' | 'error' | 'reload'>[]; height: number; children: ReactNode }) {
  const failed = answers.find((answer) => answer.error && !answer.data);
  if (failed) return <ErrorState error={failed.error} onRetry={failed.reload} />;
  if (answers.some(waits)) return <Holding height={height} />;
  return <div className="sf-block">{children}</div>;
}

/** No invite: when shops cannot find the creator yet, that is why, and it says what to fix. */
function NoOffers() {
  const { t } = useSums();
  const access = useNetworkAccess();
  if (!access.data && !access.error) return <Holding height={120} />;
  const hidden = notShown(access.data).length > 0;
  return (
    <>
      <Nothing title={t('wk.none.offers')} hint={hidden ? undefined : t('wk.none.offersHint')}>
        {hidden ? null : (
          <Link className="sf-btn sf-btn--soft" href="/studio/profile">
            {t('wk.profile')}
          </Link>
        )}
      </Nothing>
      <NotShown access={access.data} />
    </>
  );
}

function FindWork() {
  const { t } = useSums();
  return (
    <Link className="sf-btn sf-btn--soft" href="/studio/opportunities">
      {t('wk.find')}
    </Link>
  );
}

/** "tomorrow, 1 January", "today" or the day alone. */
export function useDue() {
  const { t, day } = useSums();
  return (iso: string | null, now: number) => {
    if (!iso) return '';
    const how = dueDay(iso, now);
    return how === 'today' ? t('wk.today') : how === 'tomorrow' ? t('wk.tomorrow', { date: day(iso) }) : day(iso);
  };
}

/** What is made, unless the job is already named by it (a direct hire without its own name). */
const formatOf = (job: { title: string; format: string }, locale: Parameters<typeof formatName>[1]) => {
  const name = formatName(job.format, locale);
  return name === job.title ? null : name;
};

export function HireCard({ hire, now }: { hire: WorkHire; now: number }) {
  const { t, locale, money, num } = useSums();
  const due = useDue();
  const next = workNow(hire, now);
  const at = workAt(hire.state) ?? 0;
  const who = hire.counterpart.name ?? '';
  const hint = payHint(hire);
  const files = hire.format === 'UGC_ASSET';
  const what = [formatOf(hire, locale), hire.platform ? platformName(hire.platform) : null].filter(Boolean).join(' · ');
  const after =
    next.line === 'draft' && hire.review_hours ? t('wk.l.answer', { n: hire.review_hours })
      : next.line === 'watching' && next.due ? t('wk.l.expected', { date: due(next.due, now) })
        : '';
  const name = (step: (typeof WORK_STEPS)[number]) => t(step === 'post' && files ? 'wk.step.files' : `wk.step.${step}`);
  return (
    <article className="sf-card sf-hire" data-testid="work-hire" data-state={hire.state}>
      <div className="sf-hire__top">
        <Thumb url={null} name={who || hire.title} size={52} />
        <span className="sf-grow">
          <h2>{hire.title}</h2>
          <span className="sf-soft">{[who, what].filter(Boolean).join(', ')}</span>
        </span>
        <span className="sf-hire__pay">
          <b>{hint === 'order' ? termsLine(hire.terms, locale) : money(hire.net_max_paisa ?? hire.funding_paisa)}</b>
          <span className="sf-soft">{t(`wk.pay.${hint}`)}</span>
        </span>
      </div>
      <ol className="sf-five">
        {WORK_STEPS.map((step, index) => (
          <li key={step} data-state={index < at ? 'done' : index === at ? 'now' : 'next'} aria-current={index === at ? 'step' : undefined}>
            <span className="sf-wide">{name(step)}</span>
          </li>
        ))}
      </ol>
      <div className="sf-hire__end">
        <p className="sf-grow">
          <span className="sf-narrow">
            <b>{name(WORK_STEPS[Math.min(at, 4)] ?? 'paid')}</b> <span className="sf-soft">{t('wk.at', { n: Math.min(at + 1, 5) })}</span>{' '}
          </span>
          <b>{num(t(`wk.l.${next.line}`, { who: who || t('wk.message'), date: due(next.due, now) }))}</b> {num(after)}
        </p>
        {hire.thread_id ? (
          <Link className="sf-btn" href={`/studio/inbox?thread=${hire.thread_id}`}>
            {t('wk.message')}
          </Link>
        ) : null}
        <Link className={`sf-btn ${next.mine ? 'sf-btn--main' : ''}`} href={`/studio/hires/${hire.id}`} data-testid="work-do">
          {t(`wk.do.${next.act}`)}
        </Link>
      </div>
    </article>
  );
}

/** What waits for a yes or a no: jobs offered, deals to share, a brand's new price. */
function Offers({ hires, invites, bids, few, onChanged }: { hires: WorkHire[]; invites: InviteView[]; bids: MyBid[]; few?: number; onChanged: () => void }) {
  const { t, locale, money } = useSums();
  const title = useTitle();
  const due = useDue();
  const [now] = useState(() => Date.now());
  const rows: ReactNode[] = [
    ...hires.map((hire) => (
      <OfferRow
        key={hire.id}
        title={hire.title}
        name={hire.counterpart.name ?? hire.title}
        about={[hire.counterpart.name, formatOf(hire, locale)].filter(Boolean).join(', ')}
        note={hire.respond_by ? t('wk.until', { date: due(hire.respond_by, now) }) : ''}
        pay={hire.protection === 'COMMISSION_ONLY' ? termsLine(hire.terms, locale) : money(hire.net_max_paisa ?? hire.funding_paisa)}
        decline={() => api.post(`/hires/${hire.id}/decline`, { reason: null })}
        onChanged={onChanged}
      >
        <Link className="sf-btn sf-btn--soft" href={`/studio/hires/${hire.id}`}>
          {t('wk.do.offer')}
        </Link>
      </OfferRow>
    )),
    ...bids.map((bid) => (
      <OfferRow
        key={bid.id}
        title={bid.title || formatName(bid.format, locale)}
        name={bid.title || '৳'}
        about={t('wk.countered')}
        note={bid.counter ? t('wk.until', { date: due(bid.counter.expires_at, now) }) : ''}
        pay={bid.counter ? termsLine(bid.counter.terms, locale) : ''}
        onChanged={onChanged}
      >
        <Link className="sf-btn sf-btn--soft" href={`/studio/opportunities/${bid.campaign_id}`}>
          {t('wk.do.offer')}
        </Link>
      </OfferRow>
    )),
    ...invites.map((invite) => {
      const name = title({ title_en: invite.listing.title_en ?? null, title_bn: invite.listing.title_bn ?? null });
      return (
        <OfferRow
          key={invite.id}
          testId="work-invite"
          title={name}
          href={invite.listing.slug && invite.listing.status === 'ACTIVE' ? `/studio/deals/${encodeURIComponent(invite.listing.slug)}` : null}
          picture={invite.listing.image_urls?.[0]}
          name={name}
          about={[[invite.counterpart.name, invite.note].filter(Boolean).join(': '), ...offerExtras(invite.terms, t, locale)].join(' · ')}
          note={invite.deal_full ? t('wk.full') : t('wk.until', { date: due(invite.expires_at, now) })}
          pay={invite.per_delivered_paisa ? t('wk.perOrder', { amount: money(invite.per_delivered_paisa) }) : ''}
          decline={() => api.post(`/market/invites/${invite.id}/decline`)}
          accept={invite.deal_full ? undefined : () => api.post(`/market/invites/${invite.id}/accept`)}
          onChanged={onChanged}
        />
      );
    }),
  ];
  return <ul className="sf-jobs">{few ? rows.slice(0, few) : rows}</ul>;
}

/** One offer. "No thanks" asks once more: an invite that was refused does not come back. */
function OfferRow({
  title, name, about, note, pay, picture, href, decline, accept, onChanged, children, testId,
}: {
  title: string;
  name: string;
  about: string;
  note?: string;
  pay: string;
  picture?: string;
  href?: string | null;
  decline?: () => Promise<unknown>;
  accept?: () => Promise<unknown>;
  onChanged: () => void;
  children?: ReactNode;
  testId?: string;
}) {
  const { t } = useSums();
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function act(work: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await work();
      onChanged();
      toast(t('set.saved'));
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
      setAsking(false);
    }
  }

  return (
    <li className="sf-job" data-testid={testId}>
      <Thumb url={picture ?? null} name={name} size={44} />
      <span className="sf-grow">
        <b>{href ? <Link href={href}>{title}</Link> : title}</b>
        <span className="sf-soft">{about}</span>
        {note ? <span className="sf-soft">{note}</span> : null}
      </span>
      {pay ? <b className="sf-job__pay">{pay}</b> : null}
      <span className="sf-job__do">
        {asking && decline ? (
          <>
            <span className="sf-soft">{t('wk.sure')}</span>
            <button type="button" className="sf-btn" disabled={busy} onClick={() => void act(decline)} data-testid="offer-no-sure">
              {t('wk.sureYes')}
            </button>
            <button type="button" className="sf-btn sf-btn--soft" onClick={() => setAsking(false)}>
              {t('wk.sureNo')}
            </button>
          </>
        ) : (
          <>
            {decline ? (
              <button type="button" className="sf-btn" disabled={busy} onClick={() => setAsking(true)} data-testid="offer-no">
                {t('wk.no')}
              </button>
            ) : null}
            {accept ? (
              <button type="button" className="sf-btn sf-btn--soft" disabled={busy} onClick={() => void act(accept)} data-testid="offer-yes">
                {t('wk.accept')}
              </button>
            ) : null}
            {children}
          </>
        )}
      </span>
      {error ? <ErrorState error={error} /> : null}
    </li>
  );
}

function Applications({ asked, bids, onChanged }: { asked: ApplicationView[]; bids: MyBid[]; onChanged: () => void }) {
  const { t, locale, day } = useSums();
  const title = useTitle();
  if (!asked.length && !bids.length) {
    return (
      <Panel>
        <Nothing title={t('wk.none.applications')} hint={t('wk.none.applicationsHint')}>
          <FindWork />
        </Nothing>
      </Panel>
    );
  }
  return (
    <Panel testId="work-applications">
      <ul className="sf-jobs">
        {bids.map((bid) => (
          <OfferRow
            key={bid.id}
            title={bid.title || formatName(bid.format, locale)}
            name={bid.title || '৳'}
            about={[formatName(bid.format, locale), bid.created_at ? t('wk.sentOn', { date: day(bid.created_at) }) : null].filter(Boolean).join(', ')}
            pay={termsLine(bid.terms, locale)}
            onChanged={onChanged}
          >
            <Pill tone={bid.state === 'SHORTLISTED' ? 'good' : 'wait'}>{t(bid.state === 'SHORTLISTED' ? 'wk.shortlisted' : 'wk.waiting')}</Pill>
            <Link className="sf-btn" href={`/studio/opportunities/${bid.campaign_id}`}>
              {t('wk.seeCampaign')}
            </Link>
          </OfferRow>
        ))}
        {asked.map((item) => {
          const name = title({ title_en: item.listing.title_en ?? null, title_bn: item.listing.title_bn ?? null });
          return (
            <OfferRow
              key={item.id}
              title={name}
              name={name}
              href={item.listing.slug ? `/studio/deals/${encodeURIComponent(item.listing.slug)}` : null}
              picture={item.listing.image_urls?.[0]}
              about={[item.counterpart.name, t('wk.sentOn', { date: day(item.created_at) })].filter(Boolean).join(', ')}
              pay=""
              onChanged={onChanged}
            >
              <Pill tone="wait">{t('wk.waiting')}</Pill>
              <TakeBack path={`/market/applications/${item.id}/withdraw`} onChanged={onChanged} />
            </OfferRow>
          );
        })}
      </ul>
    </Panel>
  );
}

function TakeBack({ path, onChanged }: { path: string; onChanged: () => void }) {
  const { t } = useSums();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  return (
    <>
      <button
        type="button"
        className="sf-btn"
        disabled={busy}
        onClick={() => {
          setBusy(true);
          setError(null);
          api.post(path).then(onChanged, setError).finally(() => setBusy(false));
        }}
      >
        {t('wk.takeBack')}
      </button>
      {error ? <ErrorState error={error} /> : null}
    </>
  );
}

/** The deals a creator shares: link, code, posts, pause and end (one card for either side). */
function Deals({ deals, onChanged }: { deals: ContractView[]; onChanged: () => void }) {
  const { items, opens } = useReviewDeals(deals);
  return (
    <>
      {items.map((contract) => (
        <ContractCard key={contract.id} contract={contract} side="CREATOR" reviewsOpen={opens(contract)} onChanged={onChanged} />
      ))}
    </>
  );
}

function EndedHire({ hire }: { hire: WorkHire }) {
  const { t, locale, money } = useSums();
  const state = hire.state as 'SETTLED' | 'RESOLVED' | 'DECLINED' | 'EXPIRED' | 'CANCELLED';
  const paid = state === 'SETTLED' || state === 'RESOLVED';
  return (
    <li className="sf-job">
      <Thumb url={null} name={hire.counterpart.name ?? hire.title} size={44} />
      <span className="sf-grow">
        <b>
          <Link href={`/studio/hires/${hire.id}`}>{hire.title}</Link>
        </b>
        <span className="sf-soft">{[hire.counterpart.name, formatOf(hire, locale)].filter(Boolean).join(', ')}</span>
      </span>
      {paid && payHint(hire) === 'live' ? <b className="sf-job__pay">{money(hire.net_max_paisa ?? hire.funding_paisa)}</b> : null}
      <Pill tone={state === 'SETTLED' ? 'good' : 'plain'}>{t(`wk.ended.${state}`)}</Pill>
    </li>
  );
}

function Samples() {
  const { t, day } = useSums();
  const title = useTitle();
  const samples = useApi<{ items: SampleView[] }>('/market/sample-requests');
  return (
    <Tab answers={[samples]} height={220}>
      <Panel testId="work-samples">
        {samples.data?.items.length ? (
          <ul className="sf-jobs">
            {samples.data.items.map((item) => {
              const name = title({ title_en: item.listing.title_en ?? null, title_bn: item.listing.title_bn ?? null });
              return (
                <OfferRow
                  key={item.id}
                  title={name}
                  name={name}
                  href={item.listing.slug ? `/studio/deals/${encodeURIComponent(item.listing.slug)}` : null}
                  picture={item.listing.image_urls?.[0]}
                  about={[item.counterpart.name, t('wk.sentOn', { date: day(item.created_at) })].filter(Boolean).join(', ')}
                  note={item.decline_reason ?? ''}
                  pay=""
                  onChanged={samples.reload}
                >
                  <Pill tone={item.state === 'APPROVED' ? 'good' : item.state === 'PENDING' ? 'wait' : 'plain'}>{t(`wk.sample.${item.state}`)}</Pill>
                  {item.state === 'PENDING' ? <TakeBack path={`/market/sample-requests/${item.id}/withdraw`} onChanged={samples.reload} /> : null}
                </OfferRow>
              );
            })}
          </ul>
        ) : (
          <Nothing title={t('wk.none.samples')} hint={t('wk.none.samplesHint')}>
            <FindWork />
          </Nothing>
        )}
      </Panel>
    </Tab>
  );
}
