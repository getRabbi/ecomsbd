'use client';

import Link from 'next/link';
import { useState, type ReactNode } from 'react';

import { toast } from '@/components/glass/toast';
import { Badges } from '@/components/hire/Growth';
import { RatingBadge } from '@/components/market/TrustViews';
import { Card, Chip, ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import { availabilityLine, count, money, platformName, word } from '@/lib/channel';
import { leadStat, type ExploreCard } from '@/lib/hire-explore';
import type { StringKey } from '@/lib/i18n';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';
import { categoryText } from '@/lib/words';

/**
 * WP "Two personas" (B3): creators as channel-style cards. Avatar, name,
 * niches, each platform with its follower count (✓ when ecomsbd read it from
 * the platform), median views, "from ৳", rating and availability. Every card
 * is a real approved creator; nothing here is a sample.
 */

export function profileHref(handle: string): string {
  return `/creators/profile?handle=${encodeURIComponent(handle)}`;
}

export function NetAvatar({ name, url, large = false }: { name: string; url?: string | null; large?: boolean }) {
  return (
    <span className={large ? 'netavatar netavatar--lg' : 'netavatar'} aria-hidden="true">
      {url ? <img src={url} alt="" loading="lazy" /> : (name.trim()[0] ?? '?').toUpperCase()}
    </span>
  );
}

export function PlatformChips({ stats }: { stats: ExploreCard['stats'] }) {
  const { locale } = useSession();
  return (
    <div className="netcard__meta">
      {stats.map((stat) => (
        <span key={`${stat.platform}:${stat.url}`} className="platform" title={word(stat.source, locale)}>
          {platformName(stat.platform)}
          {stat.followers !== null ? ` · ${count(stat.followers, locale)}` : ''}
          {stat.source === 'L1' || stat.source === 'L2' ? ' ✓' : ''}
        </span>
      ))}
    </div>
  );
}

export function ChannelCard({
  card,
  saved,
  onSave,
  onOpen,
  extra,
}: {
  card: ExploreCard;
  saved?: boolean;
  onSave?: () => void;
  onOpen?: () => void;
  extra?: ReactNode;
}) {
  const { t, locale } = useSession();
  const lead = leadStat(card.stats);
  const availability = availabilityLine(card.availability, locale);
  return (
    <article className="netcard" data-testid="creator-card" data-handle={card.handle}>
      <div className="netcard__head">
        <NetAvatar name={card.display_name} url={card.avatar_urls[0]} />
        <span className="netcard__title">
          <strong>{card.display_name}</strong>
          <span className="table__sub">
            @{card.handle} · {t('net.p.level', { n: card.level })}
          </span>
        </span>
      </div>
      {card.niches.length ? (
        <div className="netcard__meta">
          {card.niches.slice(0, 3).map((niche) => (
            <Chip key={niche} label={categoryText(niche, locale)} />
          ))}
        </div>
      ) : null}
      {card.stats.length ? <PlatformChips stats={card.stats} /> : null}
      <div className="netcard__meta">
        {lead?.median_views != null ? (
          <span>
            {count(lead.median_views, locale)} {word('median', locale)}
          </span>
        ) : null}
        <RatingBadge rating_avg={card.rating_avg} reviews={card.reviews} />
        {card.rate_from_paisa !== null ? (
          <strong>{t('net.card.from', { price: money(card.rate_from_paisa, locale) })}</strong>
        ) : null}
        {availability ? <span>{availability}</span> : null}
      </div>
      {card.badges?.length || card.reasons?.length ? (
        <div className="netcard__meta">
          <Badges codes={card.badges} />
          {(card.reasons ?? []).map((reason) => (
            <Chip key={reason} label={t(`hire.ex.reason.${reason}` as StringKey)} tone="good" />
          ))}
        </div>
      ) : null}
      <div className="netcard__actions">
        <Link href={profileHref(card.handle)} className="btn btn--sm btn--primary" onClick={onOpen} data-testid="creator-card-open">
          {t('net.card.open')}
        </Link>
        {onSave ? (
          <button className="btn btn--sm" type="button" disabled={saved} onClick={onSave} data-testid="creator-card-save">
            {t(saved ? 'net.p.saved' : 'net.p.save')}
          </button>
        ) : null}
        {extra}
      </div>
    </article>
  );
}

interface Founding {
  approved_creators: number;
  invite_panel: boolean;
  items: ExploreCard[];
}

/** The "Founding creators" rail, and below six approved creators the invite panel. */
export function FoundingRail({ showInvite = true }: { showInvite?: boolean }) {
  const { t } = useSession();
  const founding = useApi<Founding>('/network/founding');
  if (!founding.data) return null;
  return (
    <>
      {founding.data.items.length ? (
        <Card title={t('net.founding')} hint={t('net.foundingHint')}>
          <div className="rail" data-testid="founding-rail">
            {founding.data.items.map((card) => (
              <ChannelCard key={card.handle} card={{ ...card, reasons: [] }} />
            ))}
          </div>
        </Card>
      ) : null}
      {showInvite && founding.data.invite_panel ? <InvitePanel /> : null}
    </>
  );
}

/** A shop's personal invite link: a creator who joins from it is fast-tracked. */
export function InvitePanel() {
  const { t } = useSession();
  const [url, setUrl] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function make() {
    setError(null);
    try {
      const link = await api.post<{ url: string }>('/network/invite-link', {});
      setUrl(link.url);
    } catch (caught) {
      setError(caught);
    }
  }

  async function copy() {
    if (!url) return;
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
      toast(t('net.invite.copied'));
    } catch {
      setCopied(false);
    }
  }

  return (
    <Card title={t('net.invite.title')}>
      <div className="form" data-testid="invite-panel">
        <p className="card__hint">{t('net.invite.body')}</p>
        {error ? <ErrorState error={error} /> : null}
        {url ? (
          <div className="toolbar">
            <input className="input" readOnly value={url} onFocus={(event) => event.currentTarget.select()} data-testid="invite-link" />
            <button type="button" className="btn btn--sm" onClick={() => void copy()}>
              {t(copied ? 'net.invite.copied' : 'net.invite.copy')}
            </button>
          </div>
        ) : (
          <div>
            <button type="button" className="btn btn--primary btn--sm" onClick={() => void make()} data-testid="invite-make">
              {t('net.invite.make')}
            </button>
          </div>
        )}
      </div>
    </Card>
  );
}
