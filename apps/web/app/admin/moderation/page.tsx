'use client';

import { DealVideo } from '@/components/market/DealVideo';
import { YouTubeVideo } from '@/components/market/YouTubeVideo';
import { useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import { Both, type Names, type Sides } from '@/components/admin/market-parts';
import { Chip, Facts, Loaded, PageHead, Panel, ShopLink, words } from '@/components/admin/parts';
import { ReasonAction } from '@/components/admin/ReasonAction';
import { taka, when } from '@/lib/admin-promos';

/** Listings and hire briefs the word filter or the AI held back (nobody sees them until staff
 * decide), Today cards held by the filter or by reports, creators' intro videos, and the reviews their reviewed side
 * reported (people read those until staff decide). */

type Listing = {
  id: string;
  tenant_id: string;
  title_en: string | null;
  title_bn: string | null;
  description_en: string | null;
  description_bn: string | null;
  category: string;
  tags: string[] | null;
  price_paisa: number | null;
  images: string[];
  video_url?: string | null;
  moderation_reason: string | null;
  updated_at: string;
};
type Brief = {
  id: string;
  tenant_id: string;
  held_by: string | null;
  updated_at: string;
  brief: { title?: string; category?: string; objective?: string; budget_paisa?: number; per_creator_max_paisa?: number; key_messages?: string[]; dos?: string[]; donts?: string[]; references?: string[] };
};

type Review = Sides & {
  id: string;
  work: 'HIRE' | 'DEAL';
  author_side: 'SELLER' | 'CREATOR';
  stars: number;
  tags: string[];
  text: string | null;
  reply: string | null;
  submitted_at: string;
  report_reason: string | null;
  report_note: string | null;
  reported_at: string | null;
  moderation: 'VISIBLE' | 'TEXT_HIDDEN' | 'REMOVED' | null;
  moderated_at: string | null;
  moderated_by: string | null;
  moderation_note: string | null;
};

type TodayCard = {
  id: string;
  tenant_id: string;
  side: 'SELLER' | 'CREATOR';
  kind: string;
  line: string;
  text: string | null;
  image_url: string | null;
  state: 'LIVE' | 'HELD' | 'REMOVED' | 'ENDED';
  hold_reason: string | null;
  report_count: number;
  report_reasons: Record<string, number>;
  created_at: string;
  expires_at: string;
  decided_at: string | null;
  decided_by: string | null;
  decision_note: string | null;
};

type Intro = {
  id: string;
  tenant_id: string;
  youtube_id: string | null;
  state: 'LIVE' | 'HELD' | 'REMOVED';
  hold_reason: 'REPORTS' | 'CHECK' | null;
  report_count: number;
  report_reasons: Record<string, number>;
  uploaded_at: string | null;
  decided_at: string | null;
  decided_by: string | null;
  decision_note: string | null;
};

/** `keywords:pistol,knife` in words. */
function held(reason: string | null): string {
  if (!reason) return 'not said';
  const [kind, ...rest] = reason.split(':');
  const text = rest.join(':');
  if (kind === 'keywords' || kind === 'keyword') return `words that are not allowed: ${text}`;
  if (kind === 'category') return `a category that is not allowed: ${text}`;
  if (kind === 'taken_down') return 'staff took it down before; look at what the shop changed';
  if (kind === 'assist') return `the AI was not sure: ${text}`;
  return reason;
}

export default function ModerationPage() {
  const listings = useAdminData<{ items: Listing[]; shops: Names }>('/market/moderation');
  const briefs = useAdminData<{ items: Brief[]; shops: Names }>('/hire-campaigns/moderation');
  const reviews = useAdminData<{ items: Review[]; decided: Review[]; shops: Names }>('/market/reviews/reported');
  const today = useAdminData<{ items: TodayCard[]; decided: TodayCard[]; shops: Names }>('/market/today');
  const intros = useAdminData<{ items: Intro[]; decided: Intro[]; recent: Intro[]; shops: Names }>('/market/intros');
  return (
    <>
      <PageHead title="Listings, briefs, Today cards and reviews" hint="Listings, briefs and held cards are hidden until you decide. A reported review stays open until you decide." />
      <h2>Today cards</h2>
      <p className="card__hint">A card lives for 24 hours, so it cannot wait long. Look for phone numbers and links in the photo too.</p>
      <Loaded from={today}>
        {({ items, decided, shops }) => (
          <>
            {items.length === 0 ? <p className="admin__empty">No card waits.</p> : items.map((row) => <OneCard key={row.id} row={row} name={shops[row.tenant_id]} onDone={today.reload} />)}
            {decided.length ? (
              <details>
                <summary>Decided lately ({decided.length})</summary>
                {decided.map((row) => (
                  <OneCard key={row.id} row={row} name={shops[row.tenant_id]} onDone={today.reload} />
                ))}
              </details>
            ) : null}
          </>
        )}
      </Loaded>
      <h2>Intro videos</h2>
      <p className="card__hint">A creator says here who they are. Listen for phone numbers, addresses and links too.</p>
      <Loaded from={intros}>
        {({ items, decided, recent, shops }) => {
          const show = (row: Intro) => <OneIntro key={row.id} row={row} name={shops[row.tenant_id]} onDone={intros.reload} />;
          const waits = new Set(items.map((row) => row.id));
          const fresh = recent.filter((row) => !waits.has(row.id));
          return (
            <>
              {items.length === 0 ? <p className="admin__empty">No intro video waits.</p> : items.map(show)}
              {fresh.length ? (
                <details>
                  <summary>Newest ({fresh.length})</summary>
                  {fresh.map(show)}
                </details>
              ) : null}
              {decided.length ? (
                <details>
                  <summary>Decided lately ({decided.length})</summary>
                  {decided.map(show)}
                </details>
              ) : null}
            </>
          );
        }}
      </Loaded>
      <h2>Listings</h2>
      <Loaded from={listings}>
        {({ items, shops }) =>
          items.length === 0 ? <p className="admin__empty">No listing waits.</p> : items.map((row) => <OneListing key={row.id} row={row} shop={shops[row.tenant_id]} onDone={listings.reload} />)
        }
      </Loaded>
      <h2>Hire briefs</h2>
      <Loaded from={briefs}>
        {({ items, shops }) => (items.length === 0 ? <p className="admin__empty">No brief waits.</p> : items.map((row) => <OneBrief key={row.id} row={row} shop={shops[row.tenant_id]} onDone={briefs.reload} />))}
      </Loaded>
      <h2>Reviews reported</h2>
      <p className="card__hint">A low rating is not a reason to remove a review.</p>
      <Loaded from={reviews}>
        {({ items, decided, shops }) => (
          <>
            {items.length === 0 ? <p className="admin__empty">No reported review waits.</p> : items.map((row) => <OneReview key={row.id} row={row} shops={shops} onDone={reviews.reload} />)}
            {decided.length ? (
              <details>
                <summary>Decided lately ({decided.length})</summary>
                {decided.map((row) => (
                  <OneReview key={row.id} row={row} shops={shops} onDone={reviews.reload} />
                ))}
              </details>
            ) : null}
          </>
        )}
      </Loaded>
    </>
  );
}

function OneListing({ row, shop, onDone }: { row: Listing; shop?: string; onDone: () => void }) {
  return (
    <Panel title={row.title_en || row.title_bn || 'No title'} testId="listing-held">
      {row.video_url ? <DealVideo src={row.video_url} poster={row.images[0]} label={`Video: ${row.title_en || row.title_bn || 'no title'}`} className="admin__video" /> : null}
      {row.images.length ? (
        <div className="admin__pictures">
          {row.images.map((url) => (
            <a key={url} href={url} target="_blank" rel="noopener noreferrer">
              {/* A short-lived link to private storage: no image service can keep it. */}
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={url} alt="" loading="lazy" />
            </a>
          ))}
        </div>
      ) : null}
      <Facts
        items={[
          ['Shop', <ShopLink key="shop" id={row.tenant_id} name={shop} />],
          ['Held because', held(row.moderation_reason)],
          ['Title in Bangla', row.title_en ? row.title_bn : null],
          ['Category', words(row.category)],
          ['Price', row.price_paisa ? taka(row.price_paisa) : null],
          ['Tags', (row.tags ?? []).join(', ')],
          ['Waits since', when(row.updated_at)],
        ]}
      />
      {[row.description_en, row.description_bn].filter(Boolean).map((text, at) => (
        <p key={at} className="admin__text">
          {text}
        </p>
      ))}
      <Decision path={`/market/listings/${row.id}`} what="listing" onDone={onDone} />
    </Panel>
  );
}

function OneBrief({ row, shop, onDone }: { row: Brief; shop?: string; onDone: () => void }) {
  const { brief } = row;
  const lines = (items?: string[]) => (items?.length ? <span className="admin__text">{items.join('\n')}</span> : null);
  return (
    <Panel title={brief.title ?? 'No title'} testId="brief-held">
      <Facts
        items={[
          ['Shop', <ShopLink key="shop" id={row.tenant_id} name={shop} />],
          ['Held because', held(row.held_by)],
          ['Category', brief.category ? words(brief.category) : null],
          ['Wants', brief.objective ? words(brief.objective) : null],
          ['Budget', brief.budget_paisa ? taka(brief.budget_paisa) : null],
          ['Most for one creator', brief.per_creator_max_paisa ? taka(brief.per_creator_max_paisa) : null],
          ['Waits since', when(row.updated_at)],
          ['Must say', lines(brief.key_messages)],
          ['Do', lines(brief.dos)],
          ["Don't", lines(brief.donts)],
          ['Links', lines(brief.references)],
        ]}
      />
      <Decision path={`/hire-campaigns/${row.id}`} what="brief" onDone={onDone} />
    </Panel>
  );
}

const CARD_STATE = { LIVE: 'Shown', HELD: 'Hidden', REMOVED: 'Removed', ENDED: 'Taken down by its owner' } as const;

function OneCard({ row, name, onDone }: { row: TodayCard; name?: string; onDone: () => void }) {
  const { call } = useAdmin();
  const decide = (decision: 'KEEP' | 'REMOVE') => async (reason: string) => {
    await call(`/market/today/${row.id}/decide`, { method: 'POST', body: { decision, reason } });
    onDone();
  };
  const reports = Object.entries(row.report_reasons).map(([reason, count]) => `${words(reason)} (${count})`);
  return (
    <Panel title={row.line} actions={<Chip tone={row.state === 'LIVE' ? 'neutral' : 'warn'}>{CARD_STATE[row.state] ?? row.state}</Chip>} testId="today-held">
      {row.image_url ? (
        <div className="admin__pictures">
          <a href={row.image_url} target="_blank" rel="noopener noreferrer">
            {/* eslint-disable-next-line @next/next/no-img-element -- a short-lived link to private storage */}
            <img src={row.image_url} alt="" loading="lazy" />
          </a>
        </div>
      ) : null}
      <Facts
        items={[
          [row.side === 'SELLER' ? 'Shop' : 'Creator', <ShopLink key="who" id={row.tenant_id} name={name} />],
          ['Held because', row.hold_reason === 'WORDS' ? 'of its words: a contact, a word that is not allowed or a sales claim' : row.hold_reason === 'REPORTS' ? 'people reported it' : null],
          ['Reports', reports.length ? reports.join(', ') : null],
          ['About', words(row.kind)],
          ['Made', when(row.created_at)],
          ['Gone after', row.decided_at ? null : when(row.expires_at)],
          ['Decided', row.decided_at ? `${when(row.decided_at)}, ${row.decided_by ?? 'not said'}: ${row.decision_note ?? ''}` : null],
        ]}
      />
      {row.text ? <p className="admin__text">{row.text}</p> : null}
      <div className="admin__row">
        {row.decided_at ? null : (
          <ReasonAction
            label="Keep it"
            primary
            reasonLabel="Why it is fine, 8 letters or more (audited)"
            warn={row.hold_reason === 'WORDS' ? 'Everybody can see it, for 24 hours from now.' : 'Everybody can see it until its 24 hours are over.'}
            testId="today-keep"
            run={decide('KEEP')}
          />
        )}
        {row.state === 'REMOVED' ? null : <ReasonAction label="Remove it" warn="Nobody sees it any more. Its owner reads that we took it down." testId="today-remove" run={decide('REMOVE')} />}
      </div>
    </Panel>
  );
}

const INTRO_STATE = { LIVE: 'Shown', HELD: 'Hidden', REMOVED: 'Removed' } as const;
const INTRO_HELD = { REPORTS: 'shops reported it', CHECK: 'the one before it was removed or reported' } as const;

function OneIntro({ row, name, onDone }: { row: Intro; name?: string; onDone: () => void }) {
  const { call } = useAdmin();
  const decide = (decision: 'KEEP' | 'REMOVE') => async (reason: string) => {
    await call(`/market/intros/${row.id}/decide`, { method: 'POST', body: { decision, reason } });
    onDone();
  };
  const reports = Object.entries(row.report_reasons).map(([reason, count]) => `${words(reason)} (${count})`);
  return (
    <Panel title={name ?? 'Creator'} actions={<Chip tone={row.state === 'LIVE' ? 'neutral' : 'warn'}>{INTRO_STATE[row.state] ?? row.state}</Chip>} testId="intro-video">
      {row.youtube_id ? <YouTubeVideo id={row.youtube_id} title={`Intro video: ${name ?? 'creator'}`} locale="en" /> : null}
      <Facts
        items={[
          ['Creator', <ShopLink key="who" id={row.tenant_id} name={name} />],
          ['Held because', row.hold_reason ? INTRO_HELD[row.hold_reason] : null],
          ['Reports', reports.length ? reports.join(', ') : null],
          ['Added', row.uploaded_at ? when(row.uploaded_at) : null],
          ['Decided', row.decided_at ? `${when(row.decided_at)}, ${row.decided_by ?? 'not said'}: ${row.decision_note ?? ''}` : null],
        ]}
      />
      {row.youtube_id ? (
        <div className="admin__row">
          {row.decided_at ? null : (
            <ReasonAction
              label="Keep it"
              primary
              reasonLabel="Why it is fine, 8 letters or more (audited)"
              warn="Everybody who sees the profile can watch it. The creator's next video is shown at once."
              testId="intro-keep"
              run={decide('KEEP')}
            />
          )}
          <ReasonAction label="Remove it" warn="It goes off ecomsbd at once. It stays on YouTube, which we cannot change: if it breaks YouTube's rules, use Report there too. The creator may add another one, which waits here first." testId="intro-remove" run={decide('REMOVE')} />
        </div>
      ) : null}
    </Panel>
  );
}

const REVIEW_STATE = { VISIBLE: 'Shown', TEXT_HIDDEN: 'Text hidden', REMOVED: 'Removed' } as const;

function OneReview({ row, shops, onDone }: { row: Review; shops: Names; onDone: () => void }) {
  const { call } = useAdmin();
  const state = row.moderation ?? 'VISIBLE';
  const decide = (decision: 'KEEP' | 'HIDE_TEXT' | 'REMOVE' | 'RESTORE') => async (reason: string) => {
    await call(`/market/reviews/${row.id}/decide`, { method: 'POST', body: { decision, reason } });
    onDone();
  };
  return (
    <Panel title={`${row.stars} of 5 stars, written by the ${row.author_side === 'SELLER' ? 'shop' : 'creator'}`} actions={<Chip tone={state === 'VISIBLE' ? 'neutral' : 'warn'}>{REVIEW_STATE[state]}</Chip>} testId="review-reported">
      <Facts
        items={[
          ['Between', <Both key="both" row={row} shops={shops} />],
          ['About', row.work === 'HIRE' ? 'a hire' : 'a deal'],
          ['Reported as', row.report_reason ? words(row.report_reason) : null],
          ['They say', row.report_note],
          ['Tags', row.tags.map(words).join(', ')],
          ['Reply', row.reply],
          ['Written', when(row.submitted_at)],
          ['Waits since', row.moderated_at ? null : when(row.reported_at)],
          ['Decided', row.moderated_at ? `${when(row.moderated_at)}, ${row.moderated_by ?? 'not said'}: ${row.moderation_note ?? ''}` : null],
        ]}
      />
      {row.text ? <p className="admin__text">{row.text}</p> : <p className="card__hint">No text.</p>}
      <div className="admin__row">
        {row.moderated_at ? null : <ReasonAction label="Keep it" primary reasonLabel="Why it stays, 8 letters or more (audited)" warn="Nothing changes for readers. The report is closed." testId="review-keep" run={decide('KEEP')} />}
        {state === 'VISIBLE' ? <ReasonAction label="Hide the text" warn="Nobody reads the text. The stars and tags still count." testId="review-hide" run={decide('HIDE_TEXT')} /> : null}
        {state === 'REMOVED' ? null : <ReasonAction label="Remove it" warn="It counts nowhere: the average, the bars and the count change at once. A low rating is not a reason." testId="review-remove" run={decide('REMOVE')} />}
        {state === 'VISIBLE' ? null : <ReasonAction label="Show it again" warn="The text is open again and the review counts." testId="review-restore" run={decide('RESTORE')} />}
      </div>
    </Panel>
  );
}

function Decision({ path, what, onDone }: { path: string; what: 'listing' | 'brief'; onDone: () => void }) {
  const { call } = useAdmin();
  const decide = (verb: 'approve' | 'reject') => async (reason: string) => {
    await call(`${path}/${verb}`, { method: 'POST', body: { reason } });
    onDone();
  };
  return (
    <div className="admin__row">
      <ReasonAction label="Allow it" primary least={3} most={200} reasonLabel="Why it is fine (for the audit log)" warn={`The ${what} is open to everyone at once.`} testId={`${what}-approve`} run={decide('approve')} />
      <ReasonAction label="Refuse it" least={3} most={200} reasonLabel="What is wrong (the shop reads it)" warn={`The ${what} stays closed. The shop can change it and send it again.`} testId={`${what}-reject`} run={decide('reject')} />
    </div>
  );
}
