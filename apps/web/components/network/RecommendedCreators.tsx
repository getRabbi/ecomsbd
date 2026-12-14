'use client';

import { useState } from 'react';

import { Card, Chip, EmptyState, ErrorState } from '@/components/ui';
import { api, ApiError } from '@/lib/api';
import { chipText, type InviteTopResult, type RecommendedCreator } from '@/lib/discovery';
import { featureOpen } from '@/lib/features';
import type { ListingView } from '@/lib/market';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

const TOP = 10;

/**
 * Creators › "Recommended for your deals" (D9; was `/creators/discover`, V5 §4.9,
 * WP-M5.8): for one live deal, the creators most likely to sell it
 * (`R = p_take · s · Md · Q · G_load · L`, spread across niches), why each is
 * there, one-click invites and "Invite top 10" (Starter and above; a daily cap
 * per deal). Below, creators like the shop's best creator so far.
 * D7: its APIs are deals APIs, called only while deals are OPEN.
 */
export function RecommendedCreators() {
  const { t } = useSession();
  const { me } = useShop();
  if (!me) return null;
  if (!featureOpen(me, 'deals')) {
    return (
      <Card>
        <EmptyState title={t('net.empty.deals')} hint={t('net.empty.dealsHint')} />
      </Card>
    );
  }
  return <Recommended />;
}

function Recommended() {
  const { t, locale } = useSession();
  const { can } = useShop();
  const listings = useApi<{ items: ListingView[] }>('/market/listings');
  const live = (listings.data?.items ?? []).filter((item) => item.status === 'ACTIVE');
  const [chosen, setChosen] = useState<string | null>(null);
  const listingId = chosen ?? live[0]?.id ?? null;
  const recommended = useApi<{ items: RecommendedCreator[] }>(
    listingId ? '/discovery/creators/recommended' : null,
    listingId ? { listing_id: listingId } : undefined,
  );
  const lookalike = useApi<{ seed: RecommendedCreator | null; items: RecommendedCreator[] }>('/discovery/creators/lookalike');
  const [invited, setInvited] = useState<Set<string>>(new Set());
  const [result, setResult] = useState<InviteTopResult | null>(null);
  const [needsPlan, setNeedsPlan] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const manage = can('market.manage');

  async function invite(handle: string) {
    if (!listingId) return;
    setError(null);
    setBusy(true);
    try {
      await api.post('/market/invites', { listing_id: listingId, handle });
      setInvited((current) => new Set(current).add(handle));
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  async function inviteTop() {
    if (!listingId) return;
    setError(null);
    setNeedsPlan(false);
    setBusy(true);
    try {
      const sent = await api.post<InviteTopResult>('/discovery/creators/invite-top', { listing_id: listingId, count: TOP });
      setResult(sent);
      setInvited((current) => {
        const next = new Set(current);
        for (const item of sent.items) if (item.ok) next.add(item.handle);
        return next;
      });
      recommended.reload();
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 402) {
        setNeedsPlan(true);
      } else {
        setError(caught);
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="form" data-testid="creators-recommended">
      {listings.error ? <ErrorState error={listings.error} onRetry={listings.reload} /> : null}
      {error ? <ErrorState error={error} /> : null}
      {listings.data && live.length === 0 ? (
        <Card>
          <EmptyState title={t('disc.seller.none')} />
        </Card>
      ) : null}
      {live.length ? (
        <Card>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
            <label style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
              <span>{t('disc.seller.pickDeal')}</span>
              <select
                className="input"
                value={listingId ?? ''}
                onChange={(event) => {
                  setChosen(event.target.value);
                  setResult(null);
                }}
              >
                {live.map((item) => (
                  <option key={item.id} value={item.id}>
                    {(locale === 'bn' ? item.title_bn : null) ?? item.title_en}
                  </option>
                ))}
              </select>
            </label>
            {manage ? (
              <button type="button" className="btn btn--primary" disabled={busy || !recommended.data?.items.length} onClick={() => void inviteTop()}>
                {t('disc.seller.inviteTop', { count: TOP })}
              </button>
            ) : null}
            {result ? (
              <span className="card__hint">{t('disc.seller.sent', { count: result.sent, left: result.remaining_today })}</span>
            ) : null}
          </div>
          {needsPlan ? <p className="card__hint">{t('disc.seller.needsPlan')}</p> : null}
        </Card>
      ) : null}
      {recommended.error ? <ErrorState error={recommended.error} onRetry={recommended.reload} /> : null}
      {recommended.data && recommended.data.items.length === 0 ? (
        <Card>
          <EmptyState title={t('disc.seller.none')} />
        </Card>
      ) : null}
      <div className="grid2">
        {(recommended.data?.items ?? []).map((creator) => (
          <CreatorCard
            key={creator.handle}
            creator={creator}
            invited={invited.has(creator.handle)}
            onInvite={manage && !creator.invite_capped ? () => void invite(creator.handle) : undefined}
            busy={busy}
          />
        ))}
      </div>
      <Card
        title={t('disc.seller.lookalike')}
        hint={lookalike.data?.seed ? `@${lookalike.data.seed.handle}` : t('disc.seller.lookalikeNone')}
      >
        {lookalike.error ? <ErrorState error={lookalike.error} onRetry={lookalike.reload} /> : null}
        <div className="grid2">
          {(lookalike.data?.items ?? []).map((creator) => (
            <CreatorCard
              key={creator.handle}
              creator={creator}
              invited={invited.has(creator.handle)}
              onInvite={manage && listingId && !creator.invite_capped ? () => void invite(creator.handle) : undefined}
              busy={busy}
            />
          ))}
        </div>
      </Card>
    </div>
  );
}

function CreatorCard({
  creator,
  invited,
  onInvite,
  busy,
}: {
  creator: RecommendedCreator;
  invited: boolean;
  onInvite?: () => void;
  busy: boolean;
}) {
  const { t, locale } = useSession();
  return (
    <Card
      title={creator.name || `@${creator.handle}`}
      hint={`@${creator.handle} · ${t('disc.seller.level', { level: creator.level })}`}
      actions={creator.invite_capped ? <Chip label={t('disc.seller.capped')} tone="warn" /> : null}
    >
      {creator.reason_chips.length ? (
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 8 }}>
          {creator.reason_chips.map((chip) => (
            <Chip key={chip.code} label={chipText(chip, locale)} tone="good" />
          ))}
        </div>
      ) : null}
      {creator.niches.length ? <p className="card__hint">{creator.niches.join(' · ')}</p> : null}
      {invited ? (
        <Chip label={t('deal.state.PENDING')} tone="neutral" />
      ) : onInvite ? (
        <button type="button" className="btn btn--sm" disabled={busy} onClick={onInvite}>
          {t('disc.seller.inviteOne')}
        </button>
      ) : null}
    </Card>
  );
}
