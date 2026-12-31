'use client';

import '@/lib/market-v2-register';
import './market-v2.css';

import { formatName } from '@/lib/channel';
import type { StringKey } from '@/lib/i18n';
import { monthText } from '@/lib/market-trust';
import { TILE_FORMATS, type CreatorModel, type ReviewLine } from '@/lib/market-v2';
import type { NetLocale } from '@/lib/network';
import { useSession } from '@/lib/session';
import { categoryText } from '@/lib/words';

import type { CreatorActions, Subject } from './actions';
import { Bookmark } from './icons';

export const creatorHref = (handle: string, packageId?: string) =>
  `/creators/profile?handle=${encodeURIComponent(handle)}${packageId ? `&package=${encodeURIComponent(packageId)}` : ''}`;

/** The short name of a format ("Reel"); the rest keep the rate card's own name. */
export function useFormatLabel(): (code: string) => string {
  const { t, locale } = useSession();
  return (code) =>
    (TILE_FORMATS as readonly string[]).includes(code) ? t(`mv.fmt.${code}` as StringKey) : formatName(code, locale as NetLocale);
}

/** "Electronics shop, Dec 2026": what a reader may know about who wrote it. */
export function useReviewer(): (review: Pick<ReviewLine, 'author_kind' | 'month'>) => string {
  const { t, locale } = useSession();
  return ({ author_kind: kind, month }) => {
    const by =
      kind.side === 'CREATOR'
        ? kind.category
          ? t('trust.by.creatorOf', { category: categoryText(kind.category, locale) })
          : t('trust.by.creator')
        : kind.category && kind.category !== 'OTHER'
          ? t('mv.shopOf', { category: t(`onb.category.${kind.category}` as StringKey) })
          : t('mv.shop');
    return `${by}, ${monthText(month, locale)}`;
  };
}

/** "Women's fashion · audience in Dhaka". */
export function useWhere(): (creator: Pick<CreatorModel, 'niches' | 'districts'>) => string {
  const { t, locale } = useSession();
  return (creator) =>
    [
      creator.niches[0] ? categoryText(creator.niches[0], locale) : '',
      creator.districts[0] ? t('mv.audience', { place: creator.districts[0] }) : '',
    ]
      .filter(Boolean)
      .join(' · ');
}

export function SaveButton({ subject, actions, className }: { subject: Subject; actions: CreatorActions; className: string }) {
  const { t } = useSession();
  const saved = actions.isSaved(subject);
  return (
    <button
      type="button"
      className={className}
      aria-pressed={saved}
      aria-label={
        subject.list
          ? t('mv.l.removeName', { name: subject.creator.name, list: subject.list.name })
          : t(saved ? 'mv.savedName' : 'mv.saveName', { name: subject.creator.name })
      }
      onClick={() => void actions.toggleSave(subject)}
    >
      <Bookmark on={saved} />
    </button>
  );
}
