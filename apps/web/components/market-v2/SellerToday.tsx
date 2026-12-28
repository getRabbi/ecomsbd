'use client';

import Link from 'next/link';

import { useDiscoveryEvents } from '@/components/market/useDiscoveryEvents';
import { ErrorState } from '@/components/ui';
import type { ListingView } from '@/lib/market';
import { fromFace, type TodayAnswer } from '@/lib/market-v2';
import { SELLER_CARD_EVENTS } from '@/lib/seller-feed';
import { useSession } from '@/lib/session';
import type { AsyncState } from '@/lib/useApi';

import { InviteButton, type CreatorActions } from './actions';
import { creatorHref } from './CreatorCardV2';
import { TodayRail } from './TodayRail';

/** Creators' cards of the last 24 hours, and the shop's own: each opens to a profile or an invite. */
export function SellerToday({
  today,
  title,
  actions,
  listings,
  onAttachNeeded,
}: {
  today: AsyncState<TodayAnswer>;
  title: string;
  actions: CreatorActions;
  /** The shop's listings, read when the form opens. */
  listings: ListingView[] | null;
  onAttachNeeded: () => void;
}) {
  const { t, locale } = useSession();
  const events = useDiscoveryEvents(SELLER_CARD_EVENTS);
  if (!today.data) return null;
  return (
    <TodayRail
      answer={today.data}
      title={title}
      attach={{
        field: 'listing_id',
        label: t('mv.c.listing'),
        none: t('mv.c.listingNone'),
        options: (listings ?? [])
          .filter((listing) => listing.status === 'ACTIVE')
          .map((listing) => ({ id: listing.id, label: (locale === 'bn' && listing.title_bn) || listing.title_en })),
      }}
      onAttachNeeded={onAttachNeeded}
      onOpen={(card) => events.track({ type: 'open', creator_tenant_id: card.by.id, surface: 'seller_today' })}
      onChanged={today.reload}
      renderAction={(card) => {
        const subject = { creator: fromFace(card.by) };
        const problem = actions.problem(subject.creator.handle);
        const packageId = card.attachment?.type === 'PACKAGE' ? card.attachment.id : undefined;
        return (
          <>
            {problem ? <ErrorState error={problem} /> : null}
            <Link className="mv-btn" href={creatorHref(subject.creator.handle, packageId)}>
              {t('mv.today.profile')}
            </Link>
            <InviteButton subject={subject} actions={actions} testId="today-invite" />
          </>
        );
      }}
    />
  );
}
