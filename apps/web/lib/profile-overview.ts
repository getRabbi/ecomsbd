/** Profile's channel and price lines, apart from React so that they can be tested. */
import type { HireTerms } from './channel.ts';
import type { PlatformStatus, SocialChannelView } from './hire.ts';
import type { ChannelView } from './market.ts';
import type { TikTokAccount } from './tiktok.ts';

export const PLATFORMS = ['instagram', 'facebook', 'youtube', 'tiktok'] as const;
export type Platform = (typeof PLATFORMS)[number];

export interface ChannelRow {
  platform: Platform;
  /** The account's name, or the link the creator wrote; `null` when there is nothing. */
  name: string | null;
  followers: number | null;
  /** `connected` by signing in, `checked` by a code on the page, `link` only written down. */
  state: 'connected' | 'checked' | 'test' | 'waiting' | 'link' | 'expired' | 'none';
}

/**
 * One line per platform, the strongest proof first: signed in, checked, waiting for its
 * proof, a link. A platform where nothing can be connected yet and nothing is written is
 * left out (no button that leads nowhere).
 */
export function channelRows(social: SocialChannelView[], tiktok: TikTokAccount[], links: ChannelView[], platforms: PlatformStatus[]): ChannelRow[] {
  return PLATFORMS.flatMap((platform): ChannelRow[] => {
    const account = platform === 'tiktok' ? (tiktok.find((row) => row.status === 'LIVE') ?? tiktok[0]) : undefined;
    if (account) {
      const who = account.profile;
      const name = who?.username ? `@${who.username}` : (who?.display_name ?? null);
      return [{ platform, name, followers: who?.followers ?? null, state: account.status === 'EXPIRED' ? 'expired' : account.sandbox ? 'test' : 'connected' }];
    }
    const mine = social.filter((row) => row.platform.toLowerCase() === platform);
    const channel = mine.find((row) => row.status === 'VERIFIED') ?? mine[0];
    if (channel) {
      const name = channel.handle ? `@${channel.handle.replace(/^@/, '')}` : (channel.title ?? channel.url);
      return [{ platform, name, followers: channel.followers, state: channel.status !== 'VERIFIED' ? 'waiting' : channel.verified_level === 'L2' ? 'connected' : 'checked' }];
    }
    // FACEBOOK_PAGE and FACEBOOK_PROFILE are both Facebook.
    const link = links.find((row) => row.platform.toLowerCase().startsWith(platform));
    if (link) return [{ platform, name: link.url.replace(/^https?:\/\/(www\.)?/, ''), followers: (link.followers_verified ?? link.followers_declared) || null, state: link.verified ? 'checked' : 'link' }];
    const known = platforms.find((row) => row.code === platform);
    return known && !known.available ? [] : [{ platform, name: null, followers: null, state: 'none' }];
  });
}

/** The lowest price of a package: its fixed part, or what a thousand views or a click pay. */
export function fromPaisa(terms: HireTerms): number | null {
  for (const key of ['price_paisa', 'base_paisa', 'rate_per_1000_paisa', 'rate_per_click_paisa']) {
    const value = terms[key];
    if (typeof value === 'number') return value;
  }
  return null;
}
