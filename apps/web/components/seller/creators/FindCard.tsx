'use client';

import '@/lib/seller-register';
import '@/lib/market-v2-register';
import Link from 'next/link';
import type { ReactNode, Ref } from 'react';

import { SaveButton } from '@/components/market-v2/CreatorCardV2';
import { InviteButton, type CreatorActions, type Subject } from '@/components/market-v2/actions';
import { CreatorCard } from '@/components/seller/parts';
import { Holding, useSums } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import { percent } from '@/lib/channel';
import type { ExploreCard } from '@/lib/hire-explore';
import { platformLabel, shortCount, type CreatorModel } from '@/lib/market-v2';
import type { NetLocale } from '@/lib/network';
import { amountsOf, pageHref, SELL } from '@/lib/seller-find';
import { useApi } from '@/lib/useApi';
import { categoryText } from '@/lib/words';

/** What the page knows and every card needs: the goal, the shop's own products, the comparison. */
export interface View {
  /** `sell` or the format of the paid goal (D8). */
  goal: string;
  /** Whether this person may order a job. */
  mayHire: boolean;
  /** What a creator gets for one delivered order, by the shop's product. */
  pays: Record<string, number>;
  /** `false`: four are picked already. */
  compare: { has: (handle: string) => boolean; full: boolean; toggle: (handle: string) => void };
}

/** What the shop pays in all for these prices, from the API (never made here). `null`: on its way. */
export function useTotals(prices: Record<string, number>[], goal: string): Record<string, number> | null {
  const amounts = amountsOf(prices, goal).slice(0, 60);
  const answer = useApi<{ items: Record<string, number> }>(amounts.length ? '/creators/totals' : null, { amounts: amounts.join(',') });
  if (!amounts.length) return {};
  return answer.data?.items ?? (answer.error ? {} : null);
}

/** "Instagram, 128K followers". */
export function useOn(): (creator: CreatorModel) => string {
  const { t, locale } = useSums();
  return (creator) => {
    const platform = platformLabel(creator.platform);
    return creator.followers ? t('s.home.on', { platform, n: shortCount(creator.followers, locale) }) : platform;
  };
}

/** Measured only (D10): "New" until ten finished orders or three jobs; unknown views are not named. */
export function useFacts(): (creator: CreatorModel) => { label: string; value: string }[] {
  const { t, locale } = useSums();
  const share = (bps: number | null) => (bps === null ? t('s.find.new') : percent(bps, locale as NetLocale));
  return (creator) => [
    ...(creator.views ? [{ label: t('s.home.views'), value: shortCount(creator.views, locale) }] : []),
    { label: t('s.find.arrive'), value: share(creator.arriveBps) },
    { label: t('s.home.onTime'), value: share(creator.onTimeBps) },
  ];
}

const TAGS = ['TOP_RATED', 'NICHE_MATCH', 'OPEN_FOR_WORK', 'VERIFIED_CHANNEL'] as const;

/** The tag on the photo and the sentence under the numbers, from what the search says about them. */
export function useWords(): (card: ExploreCard) => { tag: string | null; why: string | null } {
  const { t, count, locale } = useSums();
  return (card) => {
    const tag = TAGS.find((code) => card.reasons.includes(code));
    const brought = card.with_you;
    const what = card.niches.slice(0, 2).map((niche) => categoryText(niche, locale)).join(', ');
    return {
      tag: brought ? t('s.find.tag.with') : tag ? t(`s.find.tag.${tag}`) : null,
      why: brought?.delivered ? t('s.find.brought', { n: count(brought.delivered), days: count(brought.days) }) : what ? t('s.find.about', { what }) : null,
    };
  };
}

/** One creator of Find creators: the numbers, the price of the goal, one button. */
export function FindCard({
  subject,
  actions,
  view,
  totals,
  tag,
  why,
  onOpen,
  cardRef,
  footer,
}: {
  subject: Subject;
  actions: CreatorActions;
  view: View;
  /** `useTotals` of the list this card stands in. */
  totals: Record<string, number> | null;
  tag?: string | null;
  why?: string | null;
  onOpen?: () => void;
  cardRef?: Ref<HTMLElement>;
  footer?: ReactNode;
}) {
  const { t, money } = useSums();
  const on = useOn();
  const facts = useFacts();
  const { creator } = subject;
  const problem = actions.problem(creator.handle);
  const href = pageHref(creator.handle, view.goal);
  const own = Object.values(view.pays);
  // The match's product; without one, the shop's only one.
  const pays = (subject.listingId ? view.pays[subject.listingId] : undefined) ?? (own.length === 1 ? own[0] : undefined);
  const paid = view.goal !== SELL;
  const price = creator.hireOpen ? creator.prices[view.goal] : undefined;
  const total = price === undefined ? undefined : totals?.[String(price)];

  const sum = !paid
    ? { big: pays ? money(pays) : t('s.find.commission'), small: t(pays ? 's.find.each' : 's.find.onlyDelivered') }
    : total !== undefined
      ? { big: money(total), small: t('s.find.feeIn') }
      : { big: '', small: !creator.hireOpen ? t('s.find.notOpen') : price !== undefined && totals === null ? '' : t('s.find.askPrice') };
  return (
    <CreatorCard
      name={creator.name}
      href={href}
      photo={creator.photo}
      niche={creator.niches[0]}
      on={on(creator)}
      facts={facts(creator)}
      tag={tag}
      why={why}
      save={<SaveButton subject={subject} actions={actions} className="sl-save" />}
      onOpen={onOpen}
      cardRef={cardRef}
      handle={creator.handle}
      footer={footer}
    >
      {problem ? <ErrorState error={problem} /> : null}
      <p className="sl-creator__sum" data-testid="card-price">
        {sum.big ? <b>{sum.big}</b> : null}
        <small>{sum.small}</small>
      </p>
      <label className="sl-check">
        <input
          type="checkbox"
          checked={view.compare.has(creator.handle)}
          disabled={view.compare.full && !view.compare.has(creator.handle)}
          onChange={() => view.compare.toggle(creator.handle)}
          aria-label={t('mv.x.compareName', { name: creator.name })}
        />
        {t('mv.x.compare')}
      </label>
      {paid ? (
        <Link className="sf-btn sf-btn--main" href={href} onClick={onOpen} data-testid={creator.hireOpen && view.mayHire ? 'card-hire' : 'card-page'}>
          {t(creator.hireOpen && view.mayHire ? 's.find.hire' : 's.home.profile')}
        </Link>
      ) : (
        <InviteButton subject={subject} actions={actions} className="sl-invite" testId="creator-card-invite" />
      )}
    </CreatorCard>
  );
}

/** As many cards as will come, as tall as they are. */
export function CardsOnTheWay({ n = 3 }: { n?: number }) {
  return (
    <div className="sl-cards" aria-hidden="true">
      {Array.from({ length: n }, (_, i) => (
        <Holding key={i} height={404} />
      ))}
    </div>
  );
}
