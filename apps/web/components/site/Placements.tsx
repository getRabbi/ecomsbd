'use client';

import { useRef, useState, type KeyboardEvent, type ReactNode } from 'react';

import s from './site.module.css';

/**
 * The signature visual (WP-S1): a 16:9 video frame showing where each paid
 * placement sits. Flat shapes only; the overlays slide in on a tab change and
 * stay still under `prefers-reduced-motion` (CSS).
 */

export type PlacementKey = 'midroll' | 'lowerThird' | 'corner' | 'topBanner' | 'endCard' | 'short';

export const PLACEMENT_KEYS: PlacementKey[] = ['midroll', 'lowerThird', 'corner', 'topBanner', 'endCard', 'short'];

interface FrameCopy {
  title: string;
  channel: string;
  sponsored: string;
  offer: string;
  segment: string;
  order: string;
  caption: string;
}

// A fixed 7×7 pattern with the three finder corners: decorative, not a code.
const QR = [
  '1110111',
  '1010101',
  '1110111',
  '0001000',
  '1110101',
  '1010011',
  '1110110',
];

function Qr() {
  return (
    <span className={s.qr} aria-hidden="true">
      {QR.join('').split('').map((bit, index) => (
        <span key={index} data-on={bit === '1'} />
      ))}
    </span>
  );
}

function Overlay({ kind, frame, shop, price }: { kind: PlacementKey; frame: FrameCopy; shop: string; price: string }) {
  switch (kind) {
    case 'midroll':
      return (
        <span className={`${s.sponsorTag} ${s.overlay}`} key={kind}>
          {frame.sponsored} · {shop}
        </span>
      );
    case 'lowerThird':
      return (
        <span className={`${s.lowerThird} ${s.overlay}`} key={kind}>
          <strong>{shop}</strong>
          <span>{frame.offer}</span>
        </span>
      );
    case 'corner':
      return (
        <span className={`${s.corner} ${s.overlay}`} key={kind}>
          <Qr />
          <span>{shop}</span>
        </span>
      );
    case 'topBanner':
      return (
        <span className={`${s.topBanner} ${s.overlay}`} key={kind}>
          {shop} · {frame.offer}
        </span>
      );
    case 'endCard':
      return (
        <span className={`${s.endCard} ${s.overlay}`} key={kind}>
          <span className={s.endInner}>
            <span className={s.swatch} />
            <strong>{shop}</strong>
            <span className={s.num}>{price}</span>
            <span className={s.miniButton}>{frame.order}</span>
          </span>
        </span>
      );
    case 'short':
      return (
        <span className={s.overlay} key={kind}>
          <span className={s.shortRail} aria-hidden="true">
            <span />
            <span />
            <span />
          </span>
          <span className={s.shortCaption}>
            <strong>{frame.channel}</strong>
            <span>{frame.caption}</span>
            <span className={s.shortLink}>ecomsbd.com/go/MITU10</span>
          </span>
        </span>
      );
  }
}

export function Placements({
  head,
  label,
  items,
  frame,
  shop,
  price,
  time,
  segment,
}: {
  label: string;
  items: Record<PlacementKey, { name: string; body: string }>;
  frame: FrameCopy;
  shop: string;
  price: string;
  time: { at: string; total: string };
  segment: string;
  head: ReactNode;
}) {
  const [active, setActive] = useState<PlacementKey>('midroll');
  const buttons = useRef<(HTMLButtonElement | null)[]>([]);
  const short = active === 'short';

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const index = PLACEMENT_KEYS.indexOf(active);
    const moves: Record<string, number> = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 };
    const move = moves[event.key];
    if (move === undefined) return;
    event.preventDefault();
    const next = (index + move + PLACEMENT_KEYS.length) % PLACEMENT_KEYS.length;
    setActive(PLACEMENT_KEYS[next] ?? 'midroll');
    buttons.current[next]?.focus();
  }

  return (
    <div className={s.placeGrid}>
      <div className={s.placeHead}>{head}</div>
      <div className={s.placeCopy}>
        <div role="tablist" aria-label={label} aria-orientation="vertical" className={s.placeTabs} onKeyDown={onKeyDown}>
          {PLACEMENT_KEYS.map((key, index) => (
            <button
              key={key}
              ref={(node) => {
                buttons.current[index] = node;
              }}
              type="button"
              role="tab"
              id={`placement-tab-${key}`}
              aria-controls="placement-frame"
              aria-selected={active === key}
              tabIndex={active === key ? 0 : -1}
              className={s.placeTab}
              onClick={() => setActive(key)}
            >
              <strong>{items[key].name}</strong>
              <span>{items[key].body}</span>
            </button>
          ))}
        </div>
        <p className={s.placeCurrent} aria-live="polite">
          {items[active].body}
        </p>
      </div>
      <div className={s.placeStage}>
        <div
          className={s.frameStage}
          role="tabpanel"
          id="placement-frame"
          aria-labelledby={`placement-tab-${active}`}
        >
          <div className={s.frame} data-short={short}>
            <span className={s.sceneTable} />
            <span className={s.sceneBody} />
            <span className={s.sceneHead} />
            <span className={s.sceneStack} aria-hidden="true">
              <span />
              <span />
              <span />
            </span>
            {!short ? (
              <>
                <span className={s.chromeTop} style={active === 'topBanner' ? { top: 34 } : undefined}>
                  <span className={s.chromeAvatar} />
                  <span>
                    {frame.title} · {frame.channel}
                  </span>
                </span>
                <span className={s.chromeBottom}>
                  <span className={s.track}>
                    <span className={s.played} />
                    {active === 'midroll' ? (
                      <>
                        <span className={`${s.segment} ${s.overlay}`} />
                        <span className={`${s.segmentLabel} ${s.overlay}`}>
                          {frame.segment} {segment}
                        </span>
                      </>
                    ) : null}
                    <span className={s.playhead} />
                  </span>
                  <span className={s.time}>
                    <span>{time.at}</span>
                    <span>{time.total}</span>
                  </span>
                </span>
              </>
            ) : null}
            <Overlay kind={active} frame={frame} shop={shop} price={price} />
          </div>
        </div>
      </div>
    </div>
  );
}
