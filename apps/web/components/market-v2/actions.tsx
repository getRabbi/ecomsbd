'use client';

import '@/lib/market-v2-register';
import './market-v2.css';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useRef, useState, type ReactNode } from 'react';

import { toast } from '@/components/glass/toast';
import { api } from '@/lib/api';
import { inDigits } from '@/lib/digits';
import type { FeedPosition } from '@/lib/discovery';
import { featureState, gateOfState } from '@/lib/features';
import { memberships, type Shortlist, type ShortlistItem } from '@/lib/hire-explore';
import type { ListingView } from '@/lib/market';
import type { ThreadView } from '@/lib/market-deals';
import { firstName, type CreatorModel } from '@/lib/market-v2';
import { verifyHref, type Gate } from '@/lib/personas';
import type { SellerAction } from '@/lib/seller-feed';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';

import { CROSS, Line } from './icons';
import { Modal } from './Modal';

/** The creator an action is about, and where the shop saw them. */
export interface Subject {
  creator: CreatorModel;
  /** Set for creators the matching served: their actions teach it (M8). */
  where?: FeedPosition;
  /** The listing the match is for; without one the shop picks it. */
  listingId?: string | null;
  saved?: boolean;
  invited?: boolean;
  /** The shortlist this card stands in: its bookmark is about that list alone (QA-10). */
  list?: Pick<Shortlist, 'id' | 'name'>;
}

type Membership = { list: Pick<Shortlist, 'id' | 'name'>; item: ShortlistItem };

export interface CreatorActions {
  gate: Gate;
  isSaved: (subject: Subject) => boolean;
  isInvited: (subject: Subject) => boolean;
  /** What the API refused about this creator last, to show on their card. */
  problem: (handle: string) => unknown;
  toggleSave: (subject: Subject) => Promise<boolean>;
  /** Takes one row out of one shortlist, with Undo; every other list keeps the creator and the notes. */
  removeFromList: (list: Membership['list'], item: ShortlistItem) => Promise<boolean>;
  /** `false`: nothing was sent (refused, or no listing was picked). */
  invite: (subject: Subject) => Promise<boolean>;
  /**
   * Opens the chat with this creator. A new chat is about a live listing: the shop picks
   * it when it has several. `false`: nothing was opened (refused, or no listing).
   */
  message: (creator: Who) => Promise<boolean>;
  /** Any other action of the matching: follow, hide, message … */
  act: (subject: Subject, action: SellerAction, extra?: Record<string, unknown>) => Promise<boolean>;
  /** The "Which listing?" question; the page draws it once. */
  dialog: ReactNode;
}

type Who = Pick<CreatorModel, 'handle' | 'name'>;

interface Asking {
  why: 'invite' | 'message';
  creator: Who;
  listings: ListingView[];
  done: (listingId: string | null) => void;
}

/**
 * Save and invite for every creator card of a page, called once per page: a creator invited
 * from the matches is "Invited" in the grid below too. Matched creators go through
 * `/discovery/seller/actions`, the ones from the search through shortlists and invites.
 */
export function useCreatorActions({ lists, onListsChanged }: { lists?: Shortlist[]; onListsChanged?: () => void } = {}): CreatorActions {
  const { t } = useSession();
  const { me } = useShop();
  const router = useRouter();
  /** The matching's own "Saved" (its tab), for cards the matching served. */
  const [fed, setFed] = useState<Record<string, boolean>>({});
  /** In a shortlist or not, as this page left it; the lists themselves say so once they are read again. */
  const [listed, setListed] = useState<{ lists: Shortlist[] | undefined; now: Record<string, boolean> }>({ lists, now: {} });
  const [choosing, setChoosing] = useState<{ creator: Who; from: Membership[]; done: (from: Membership | null) => void } | null>(null);
  const [invited, setInvited] = useState<Record<string, true>>({});
  const [problems, setProblems] = useState<Record<string, unknown>>({});
  const [asking, setAsking] = useState<Asking | null>(null);
  const live = useRef<ListingView[] | null>(null);

  async function run(handle: string, work: () => Promise<boolean>): Promise<boolean> {
    setProblems((all) => ({ ...all, [handle]: null }));
    try {
      return await work();
    } catch (caught) {
      setProblems((all) => ({ ...all, [handle]: caught }));
      return false;
    }
  }

  const post = (subject: Subject, action: SellerAction, extra: Record<string, unknown> = {}) =>
    api.post('/discovery/seller/actions', {
      action,
      creator_tenant_id: subject.creator.tenantId,
      surface: subject.where?.surface,
      request_id: subject.where?.request_id,
      position: subject.where?.position,
      ...extra,
    });

  const isSaved = (subject: Subject): boolean => {
    const { handle } = subject.creator;
    if (subject.where) return fed[handle] ?? Boolean(subject.saved);
    if (subject.list) return true;
    const known = listed.lists === lists ? listed.now[handle] : undefined;
    return known ?? (Boolean(subject.saved) || memberships(lists ?? [], handle).length > 0);
  };
  const isInvited = (subject: Subject) => invited[subject.creator.handle] ?? Boolean(subject.invited);

  /** What the lists hold now about this creator, on every card of the page. */
  function noteListed(handle: string, inAny: boolean) {
    setListed((was) => ({ lists, now: { ...(was.lists === lists ? was.now : {}), [handle]: inAny } }));
    onListsChanged?.();
  }

  /** Deletes exactly this membership. Undo puts the same creator, with the same note, back in the same list. */
  async function removeMembership({ list, item }: Membership, inOthers: boolean): Promise<void> {
    await api.delete(`/shortlists/${list.id}/items/${item.id}`);
    const creator = item.creator;
    if (!creator) {
      onListsChanged?.();
      return;
    }
    noteListed(creator.handle, inOthers);
    toast(t('mv.l.removed', { name: creator.display_name, list: list.name }), {
      label: t('mv.l.undo'),
      onAction: () =>
        // The card may be off the screen by now, so a refusal is said where Undo was.
        void run(creator.handle, async () => {
          await api.post(`/shortlists/${list.id}/items`, { handle: creator.handle, note: item.note });
          noteListed(creator.handle, true);
          return true;
        }).then((back) => back || toast(t('mv.l.undoFailed', { name: creator.display_name, list: list.name }))),
    });
  }

  /**
   * The bookmark of a creator the matching did not serve. On: into the first list. Off: out of
   * one list; when the creator is in several, the shop says which (QA-10).
   */
  async function toggleShortlist(subject: Subject): Promise<boolean> {
    const { handle } = subject.creator;
    const all = (await api.get<{ items: Shortlist[] }>('/shortlists')).items;
    const held = memberships(all, handle);
    if (!isSaved(subject)) {
      if (!held.length) {
        const name = all[0]?.name ?? t('hire.ex.lists');
        if (all[0]) await api.post(`/shortlists/${all[0].id}/items`, { handle });
        // A first save makes the list and the item in one request (no race with its commit).
        else await api.post('/shortlists', { name, handle });
        toast(t('mv.l.saved', { list: name }));
      }
      noteListed(handle, true);
      return true;
    }
    const here = subject.list ? held.filter(({ list }) => list.id === subject.list?.id) : held;
    const from = here.length > 1 ? await new Promise<Membership | null>((done) => setChoosing({ creator: subject.creator, from: here, done })) : here[0];
    if (from === null) return false;
    if (from) await removeMembership(from, held.length > 1);
    // Taken out elsewhere already: nothing to delete, only to show.
    else noteListed(handle, held.length > 0);
    return true;
  }

  async function pickListing(why: Asking['why'], creator: Who): Promise<string | null> {
    live.current ??= (await api.get<{ items: ListingView[] }>('/market/listings', { status: 'ACTIVE' })).items;
    const listings = live.current;
    if (listings.length === 1) return listings[0]?.id ?? null;
    return new Promise((done) => setAsking({ why, creator, listings, done }));
  }

  function answer(listingId: string | null) {
    asking?.done(listingId);
    setAsking(null);
  }

  return {
    gate: gateOfState(featureState(me, 'deals')),
    isSaved,
    isInvited,
    problem: (handle) => problems[handle] ?? null,
    toggleSave: (subject) =>
      run(subject.creator.handle, async () => {
        if (!subject.where || !subject.creator.tenantId) return toggleShortlist(subject);
        const now = isSaved(subject);
        await post(subject, now ? 'unsave' : 'save');
        setFed((all) => ({ ...all, [subject.creator.handle]: !now }));
        return true;
      }),
    removeFromList: (list, item) =>
      run(item.creator?.handle ?? item.id, async () => {
        await removeMembership({ list, item }, memberships(lists ?? [], item.creator?.handle ?? '').length > 1);
        return true;
      }),
    invite: (subject) =>
      run(subject.creator.handle, async () => {
        const { handle, name } = subject.creator;
        const listingId = subject.listingId ?? (await pickListing('invite', subject.creator));
        if (!listingId) return false;
        if (subject.where && subject.listingId) await post(subject, 'invite', { listing_id: listingId });
        else await api.post('/market/invites', { listing_id: listingId, handle });
        setInvited((all) => ({ ...all, [handle]: true }));
        toast(t('mv.i.sent', { name }));
        return true;
      }),
    message: (creator) =>
      run(creator.handle, async () => {
        // The newest chat first.
        const threads = (await api.get<{ items: ThreadView[] }>('/market/threads')).items;
        let id = threads.find((thread) => thread.counterpart.handle === creator.handle)?.id;
        if (!id) {
          const listingId = await pickListing('message', creator);
          if (!listingId) return false;
          id = (await api.post<{ id: string }>('/market/threads', { listing_id: listingId, creator_handle: creator.handle })).id;
        }
        router.push(`/creators/inbox?thread=${id}`);
        return true;
      }),
    act: (subject, action, extra) =>
      run(subject.creator.handle, async () => {
        await post(subject, action, extra);
        return true;
      }),
    dialog: asking ? (
      <ListingQuestion why={asking.why} name={firstName(asking.creator.name)} listings={asking.listings} onAnswer={answer} />
    ) : choosing ? (
      <ShortlistQuestion
        name={choosing.creator.name}
        from={choosing.from}
        onAnswer={(from) => {
          choosing.done(from);
          setChoosing(null);
        }}
      />
    ) : null,
  };
}

function ListingQuestion({ why, name, listings, onAnswer }: { why: Asking['why']; name: string; listings: ListingView[]; onAnswer: (id: string | null) => void }) {
  const { t, locale } = useSession();
  return (
    <Modal label={t('mv.i.title')} className="mv-sheet" onClose={() => onAnswer(null)}>
      <div className="mv-sheet__box" data-testid={`${why}-listing`}>
        <div className="mv-head">
          <h2>{t('mv.i.title')}</h2>
          <button type="button" className="mv-icon" onClick={() => onAnswer(null)} aria-label={t('mv.close')}>
            <Line d={CROSS} />
          </button>
        </div>
        <p className="mv-soft">{t(why === 'message' ? (listings.length ? 'mv.msg.body' : 'mv.msg.none') : listings.length ? 'mv.i.body' : 'mv.i.none', { name })}</p>
        {listings.map((listing) => (
          <button key={listing.id} type="button" className="mv-pickrow" onClick={() => onAnswer(listing.id)}>
            {(locale === 'bn' && listing.title_bn) || listing.title_en}
          </button>
        ))}
        {listings.length ? null : (
          <Link href="/creators/deals/new" className="mv-btn mv-btn--main">
            {t('mv.x.post')}
          </Link>
        )}
      </div>
    </Modal>
  );
}

/** "Remove from which list?": one list is changed, or none. */
function ShortlistQuestion({ name, from, onAnswer }: { name: string; from: Membership[]; onAnswer: (from: Membership | null) => void }) {
  const { t, locale } = useSession();
  return (
    <Modal label={t('mv.l.which')} className="mv-sheet" onClose={() => onAnswer(null)}>
      <div className="mv-sheet__box" data-testid="shortlist-which">
        <div className="mv-head">
          <h2>{t('mv.l.which')}</h2>
          <button type="button" className="mv-icon" onClick={() => onAnswer(null)} aria-label={t('mv.close')}>
            <Line d={CROSS} />
          </button>
        </div>
        <p className="mv-soft">{t('mv.l.whichBody', { name, n: inDigits(from.length, locale) })}</p>
        {from.map((row) => (
          <button key={row.item.id} type="button" className="mv-pickrow" onClick={() => onAnswer(row)}>
            {t('mv.l.removeFrom', { list: row.list.name })}
          </button>
        ))}
        <button type="button" className="mv-btn" data-focus onClick={() => onAnswer(null)}>
          {t('mv.cancel')}
        </button>
      </div>
    </Modal>
  );
}

/** Opens the chat with a creator (`actions.message`). */
export function MessageButton({ creator, actions, label, testId, onAsk }: { creator: Who; actions: CreatorActions; label: string; testId?: string; onAsk?: () => void }) {
  const [busy, setBusy] = useState(false);
  return (
    <button
      type="button"
      className="mv-btn"
      disabled={busy}
      data-testid={testId}
      onClick={() => {
        setBusy(true);
        onAsk?.();
        void actions.message(creator).then(() => setBusy(false));
      }}
    >
      {label}
    </button>
  );
}

/** "Invite", in the shop's real state: verify first, in review, not open yet, invited. */
export function InviteButton({
  subject,
  actions,
  className = '',
  testId,
  onSent,
}: {
  subject: Subject;
  actions: CreatorActions;
  className?: string;
  testId?: string;
  onSent?: () => void;
}) {
  const { t } = useSession();
  const [busy, setBusy] = useState(false);
  const look = `mv-btn mv-btn--main ${className}`;
  if (actions.gate === 'pending' || actions.gate === 'closed') {
    const why = actions.gate === 'pending' ? 'net.pending' : 'net.closed';
    return (
      <button type="button" className={look} disabled data-gate={actions.gate}>
        {t(why)}
      </button>
    );
  }
  if (actions.gate !== 'open') {
    return (
      <Link className={look} href={verifyHref('SELLER')} data-gate={actions.gate}>
        {t('mv.verifyFirst')}
      </Link>
    );
  }
  const done = actions.isInvited(subject);
  return (
    <button
      type="button"
      className={`${look}${done ? ' mv-btn--done' : ''}`}
      disabled={done || busy}
      data-testid={testId}
      onClick={() => {
        setBusy(true);
        void actions.invite(subject).then((sent) => {
          setBusy(false);
          if (sent) onSent?.();
        });
      }}
    >
      {t(done ? 'mv.invited' : busy ? 'mv.inviting' : 'mv.invite')}
    </button>
  );
}
