'use client';

import { useEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type ReactNode } from 'react';

import type { FrameCopy, PlacementScene } from '@/lib/placements';

import s from './placement.module.css';
import { PlacementFrame } from './PlacementFrame';

/**
 * The signature visual (WP-S1, WP-S2 PlacementStage; fees P1): a video frame
 * showing where each paid placement sits, one tab per scene. Flat shapes only;
 * the overlays slide in on a tab change and stay still under
 * `prefers-reduced-motion` (CSS). `scroll` (the public site): where scroll-driven
 * animations exist and motion is welcome, the frame holds still while the page
 * scrolls and the scenes appear in turn: one marker per scene in the tall track
 * picks the tab as it crosses the middle of the screen. The tabs keep working
 * for click and keyboard either way; the workspace has only the tabs.
 */

/** From here on every scene is listed, the tabs become short rows. */
const DENSE = 7;

export function Placements({
  scenes,
  items,
  label,
  copy,
  price,
  time,
  segment,
  scroll = false,
  head,
  className = '',
  detail,
}: {
  scenes: readonly PlacementScene[];
  items: Partial<Record<PlacementScene, { name: string; body: string }>>;
  label: string;
  copy: FrameCopy;
  price: string;
  time?: { at: string; total: string };
  segment?: string;
  scroll?: boolean;
  head?: ReactNode;
  /** The page's width wrapper (the site's `.wrap`). */
  className?: string;
  /** More about the open scene, under its line (the workspace: seconds and platforms). */
  detail?: (scene: PlacementScene) => ReactNode;
}) {
  const [active, setActive] = useState<PlacementScene>(scenes[0] ?? 'midroll');
  const buttons = useRef<(HTMLButtonElement | null)[]>([]);
  const track = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const root = track.current;
    // The same condition as the CSS that holds the stage on screen (placement.module.css).
    const scrolled =
      scroll &&
      typeof CSS !== 'undefined' &&
      CSS.supports('animation-timeline: view()') &&
      matchMedia(
        '(prefers-reduced-motion: no-preference) and (min-width: 1100px) and (min-height: 760px) and (max-height: 1000px)',
      ).matches;
    if (!root || !scrolled) return;
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          const key = entry.target.getAttribute('data-step') as PlacementScene | null;
          if (entry.isIntersecting && key) setActive(key);
        }
      },
      { rootMargin: '-50% 0px -50% 0px' },
    );
    root.querySelectorAll('[data-step]').forEach((node) => observer.observe(node));
    return () => observer.disconnect();
  }, [scroll]);

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const moves: Record<string, number> = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 };
    const move = moves[event.key];
    if (move === undefined) return;
    event.preventDefault();
    const next = (scenes.indexOf(active) + move + scenes.length) % scenes.length;
    setActive(scenes[next] ?? active);
    buttons.current[next]?.focus();
  }

  return (
    <div
      className={s.place}
      ref={track}
      data-scroll={scroll}
      data-tone={scroll ? 'site' : 'workspace'}
      data-dense={scenes.length >= DENSE}
      style={{ '--n': scenes.length } as CSSProperties}
    >
      {scroll
        ? scenes.map((key, index) => (
            <span
              className={s.placeMarker}
              data-step={key}
              key={key}
              aria-hidden="true"
              style={{ '--i': index } as CSSProperties}
            />
          ))
        : null}
      <div className={s.placeSticky}>
        <div className={`${className} ${s.placeGrid}`}>
          {head ? <div className={s.placeHead}>{head}</div> : null}
          <div className={s.placeCopy}>
            <div
              role="tablist"
              aria-label={label}
              aria-orientation={scroll ? 'vertical' : 'horizontal'}
              className={s.placeTabs}
              onKeyDown={onKeyDown}
            >
              {scenes.map((key, index) => (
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
                  <strong>{items[key]?.name}</strong>
                  <span>{items[key]?.body}</span>
                </button>
              ))}
            </div>
          </div>
          <div className={s.placeStage}>
            <div className={s.frameStage} role="tabpanel" id="placement-frame" aria-labelledby={`placement-tab-${active}`}>
              <PlacementFrame scene={active} copy={copy} price={price} time={time} segment={segment} />
            </div>
            <p className={s.placeCurrent} aria-live="polite">
              <strong>{items[active]?.name}</strong> · {items[active]?.body}
            </p>
            {detail?.(active)}
          </div>
        </div>
      </div>
    </div>
  );
}
