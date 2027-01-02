'use client';

import '@/lib/studio-final-register';
import './studio.css';
import Link from 'next/link';

import type { NetworkAccess } from '@/lib/personas';
import { nextStand, notShown, SHOWN_HREF, standing, type MatchKey, type ShownKey, type Stand } from '@/lib/standing';
import type { CreatorProfileView } from '@/lib/market';

import { Done, Panel, useSums } from './parts';

/** "a photo and a channel" in words of the part it is about. */
function useMissing() {
  const { t } = useSums();
  return (kind: 'shown' | 'match', keys: string[]) => keys.map((key) => (kind === 'shown' ? t(`sd.shown.${key as ShownKey}`) : t(`sd.match.${key as MatchKey}`))).join(', ');
}

/**
 * The four answers about a creator's account, each on its own line with its own unit, and one
 * strong button: the thing to do next (`lib/standing.ts`).
 */
export function Standing({ access, next }: { access: NetworkAccess; next: CreatorProfileView['next_step'] }) {
  const { t } = useSums();
  const missing = useMissing();
  const rows = standing(access, next);
  const main = nextStand(rows);
  const ticked = access.status === 'APPROVED';

  function line(row: Stand): string {
    if (row.key === 'start') return row.done ? t('sd.start.done') : t('sd.start.at', { n: row.n });
    if (row.key === 'profile') return row.done ? t('sd.profile.done') : t('sd.profile.at', { n: row.n });
    if (row.key === 'match') return row.done ? t('sd.match.done') : `${t('sd.match.at', { n: row.n, of: row.of })} ${t('sd.missing', { what: missing('match', row.missing) })}`;
    if (row.done) return t('sd.shown.done');
    if (!row.href) return t('sd.shown.waiting');
    return `${t(ticked ? 'sd.shown.ticked' : 'sd.shown.no')} ${t('sd.missing', { what: missing('shown', row.missing) })}`;
  }

  return (
    <Panel title={t('sd.title')} testId="standing">
      <ul className="sf-checks" id="standing">
        {rows.map((row) => (
          <li key={row.key} data-stand={row.key} data-done={row.done}>
            <Done done={row.done} />
            <span className="sf-grow">
              <b>{t(`sd.${row.key}`)}</b>
              <span className="sf-soft">{line(row)}</span>
            </span>
            {row.done || !row.href ? null : (
              <Link className={`sf-btn ${row.key === main ? 'sf-btn--main' : 'sf-btn--soft'}`} href={row.href} aria-label={`${t('sd.go')}: ${t(`sd.${row.key}`)}`}>
                {t('sd.go')}
              </Link>
            )}
          </li>
        ))}
      </ul>
    </Panel>
  );
}

/**
 * Why shops do not find this creator yet, with the way to fix the first thing. Nothing while
 * they do, or while an older API does not say.
 */
export function NotShown({ access }: { access: NetworkAccess | null }) {
  const { t } = useSums();
  const missing = useMissing();
  const keys = notShown(access);
  const first = keys[0];
  if (!access || !first) return null;
  const waits = first === 'blue_tick' && access.status === 'REQUESTED';
  return (
    <div className="notice" role="note" data-testid="not-shown">
      <div>
        <b>{t(access.status === 'APPROVED' ? 'sd.shown.ticked' : 'sd.shown.no')}</b>
        <p>{waits ? t('sd.shown.waiting') : t('sd.missing', { what: missing('shown', keys) })}</p>
      </div>
      {waits ? null : (
        <Link className="sf-btn sf-btn--soft" href={SHOWN_HREF[first]}>
          {t('sd.go')}
        </Link>
      )}
    </div>
  );
}
