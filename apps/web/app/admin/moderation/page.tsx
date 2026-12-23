'use client';

import { useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import type { Names } from '@/components/admin/market-parts';
import { Facts, Loaded, PageHead, Panel, ShopLink, words } from '@/components/admin/parts';
import { ReasonAction } from '@/components/admin/ReasonAction';
import { taka, when } from '@/lib/admin-promos';

/** Listings and hire briefs the word filter or the AI held back. Nobody sees them until staff decide. */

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
  return (
    <>
      <PageHead title="Listings and briefs" hint="Held back by the word filter or the AI, or taken down before. Nobody sees them until you decide." />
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
    </>
  );
}

function OneListing({ row, shop, onDone }: { row: Listing; shop?: string; onDone: () => void }) {
  return (
    <Panel title={row.title_en || row.title_bn || 'No title'} testId="listing-held">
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
