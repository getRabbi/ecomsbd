'use client';

import { useSyncExternalStore } from 'react';

import type { siteCopy } from '@/lib/site-copy';

import s from './site.module.css';

/**
 * The hero card stack's cards (see `HeroStack`). Drawn in the browser, and only
 * where the stack shows (561 px and up): in the HTML they pushed the Bangla home
 * page past the first network round trip, and phone LCP rose from 3.07 to 3.23 s
 * (Lighthouse, slow 4G). The stack's box keeps its size while empty, so nothing
 * moves when the cards arrive.
 */

export type StackCopy = (typeof siteCopy)['en']['hero']['stack'];
export type StackAmounts = { pay: string; earn: string; bkash: string };

const WIDE = '(min-width: 561px)';

function subscribeWide(change: () => void) {
  const query = matchMedia(WIDE);
  query.addEventListener('change', change);
  return () => query.removeEventListener('change', change);
}

function readWide() {
  return matchMedia(WIDE).matches;
}

export function HeroStackCards({
  t,
  amounts,
}: {
  t: StackCopy;
  amounts: StackAmounts;
}) {
  const desktop = useSyncExternalStore(subscribeWide, readWide, () => false);
  return (
    <div className={s.stack} aria-hidden="true">
      {desktop ? (
        <>
          <div className={`${s.stackPair} ${s.forSeller}`}>
            <div className={`${s.stackCard} ${s.stackMain}`}>
              <div className={s.stackHead}>
                <b>{t.seller.title}</b>
                <span className={`${s.stackChip} ${s.stackChipBrand}`}>
                  {t.seller.badge}
                </span>
              </div>
              {t.seller.creators.map(([initial, name, line], index) => (
                <div key={name} className={s.stackRow}>
                  <span className={s.stackAvatar} data-tone={index}>
                    {initial}
                  </span>
                  <span className={s.stackWho}>
                    <b>{name}</b>
                    <span>{line}</span>
                  </span>
                  <span className={s.stackInvite}>{t.seller.invite}</span>
                </div>
              ))}
            </div>
            <div className={`${s.stackCard} ${s.stackSide}`}>
              <span className={s.stackMuted}>{t.seller.order}</span>
              <span className={`${s.stackChip} ${s.stackChipGood}`}>
                {t.seller.delivered}
              </span>
              <span className={s.stackLine}>
                <span>{t.seller.pay}</span>
                <b className={s.num}>{amounts.pay}</b>
              </span>
              <span className={s.stackNote}>{t.seller.returned}</span>
            </div>
          </div>
          <div className={`${s.stackPair} ${s.forCreator}`}>
            <div className={`${s.stackCard} ${s.stackMain} ${s.stackDeal}`}>
              <div className={s.stackArt}>
                <span className={s.stackTag}>{t.creator.tag}</span>
              </div>
              <div className={s.stackBody}>
                <div className={s.stackHead}>
                  <b>{t.creator.shop}</b>
                  <span className={s.stackVerified}>{t.creator.verified}</span>
                </div>
                <div className={s.stackEarn}>
                  <span className={s.num}>{amounts.earn}</span>
                  <span>{t.creator.earn}</span>
                </div>
                <div className={s.stackChips}>
                  {t.creator.chips.map((chip, index) => (
                    <span
                      key={chip}
                      className={`${s.stackChip} ${index === 0 ? s.stackChipViolet : ''}`}
                    >
                      {chip}
                    </span>
                  ))}
                </div>
                <span className={s.stackTake}>{t.creator.take}</span>
              </div>
            </div>
            <div className={`${s.stackCard} ${s.stackSide}`}>
              <span className={s.stackMuted}>{t.creator.link}</span>
              <b className={s.stackUrl}>{t.creator.url}</b>
              <span className={s.stackLine}>
                <span>{t.creator.week}</span>
                <b className={s.num}>{t.creator.weekCount}</b>
              </span>
              <span className={s.stackLine}>
                <span>{t.creator.bkash}</span>
                <b className={`${s.num} ${s.stackGood}`}>{amounts.bkash}</b>
              </span>
            </div>
          </div>
        </>
      ) : null}
    </div>
  );
}
