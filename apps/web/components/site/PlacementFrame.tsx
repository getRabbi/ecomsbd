import type { CSSProperties } from 'react';

import type { FrameCopy, PlacementPosition, PlacementScene } from '@/lib/placements';

import s from './placement.module.css';

/**
 * One ad placement, drawn flat: a video frame (or a vertical one, or the shop's
 * own ad) with the seller's part on it. The words come in as props, so a page
 * ships one language. `position` moves a mid-roll segment along the timeline.
 */

// A fixed 7×7 pattern with the three finder corners: decorative, not a code.
const QR = ['1110111', '1010101', '1110111', '0001000', '1110101', '1010011', '1110110'];

/** Where the segment starts, per cent of the video; unset draws it where the site always has. */
const STARTS: Record<PlacementPosition, string> = { FIRST_THIRD: '12%', MIDDLE: '45%', END: '84%' };

const VERTICAL: ReadonlySet<PlacementScene> = new Set(['short', 'story']);
/** Scenes that show the player's title and timeline. */
const PLAYER: ReadonlySet<PlacementScene> = new Set([
  'midroll', 'dedicated', 'lowerThird', 'corner', 'topBanner', 'endCard', 'giveaway',
]);
/** Scenes with the creator and the product on the table behind them. */
const STAGED: ReadonlySet<PlacementScene> = new Set([...PLAYER, 'short', 'pinned', 'story', 'live']);

function Qr() {
  return (
    <span className={s.qr} aria-hidden="true">
      {QR.join('').split('').map((bit, index) => (
        <span key={index} data-on={bit === '1'} />
      ))}
    </span>
  );
}

function ProductCard({ name, price, order }: { name: string; price: string; order: string }) {
  return (
    <span className={s.endInner}>
      <span className={s.swatch} />
      <strong>{name}</strong>
      <span>{price}</span>
      <span className={s.miniButton}>{order}</span>
    </span>
  );
}

function Overlay({ scene, copy, price }: { scene: PlacementScene; copy: FrameCopy; price: string }) {
  switch (scene) {
    case 'midroll':
      return (
        <span className={`${s.sponsorTag} ${s.overlay}`}>
          {copy.sponsored} · {copy.shop}
        </span>
      );
    case 'dedicated':
      return (
        <>
          <span className={`${s.swatch} ${s.bigProduct} ${s.overlay}`} />
          <span className={`${s.sponsorTag} ${s.overlay}`}>
            {copy.sponsored} · {copy.shop}
          </span>
        </>
      );
    case 'lowerThird':
      return (
        <span className={`${s.lowerThird} ${s.overlay}`}>
          <strong>{copy.shop}</strong>
          <span>{copy.offer}</span>
        </span>
      );
    case 'corner':
      return (
        <span className={`${s.corner} ${s.overlay}`}>
          <Qr />
          <span>{copy.shop}</span>
        </span>
      );
    case 'topBanner':
      return (
        <span className={`${s.topBanner} ${s.overlay}`}>
          {copy.shop} · {copy.offer}
        </span>
      );
    case 'endCard':
      return (
        <span className={`${s.endCard} ${s.overlay}`}>
          <ProductCard name={copy.shop} price={price} order={copy.order} />
        </span>
      );
    case 'giveaway':
      return (
        <span className={`${s.endCard} ${s.overlay}`}>
          <ProductCard name={copy.win} price={copy.shop} order={copy.sponsored} />
        </span>
      );
    case 'short':
      return (
        <span className={s.overlay}>
          <span className={s.shortRail} aria-hidden="true">
            <span />
            <span />
            <span />
          </span>
          <span className={s.shortCaption}>
            <strong>{copy.channel}</strong>
            <span className={s.shortText}>{copy.caption}</span>
            <span className={s.shortLink}>{copy.order}</span>
          </span>
        </span>
      );
    case 'pinned':
      return (
        <span className={`${s.comments} ${s.overlay}`}>
          <span className={s.pinnedRow}>
            <small>{copy.pinned}</small>
            <strong>{copy.offer}</strong>
            <span className={s.shortLink}>{`ecomsbd.com/go/${copy.code}`}</span>
          </span>
          <span className={s.ghostRow}>
            <span />
          </span>
          <span className={s.ghostRow}>
            <span />
          </span>
        </span>
      );
    case 'story':
      return (
        <span className={s.overlay}>
          <span className={s.storyBars} aria-hidden="true">
            <span />
            <span />
            <span />
            <span />
          </span>
          <span className={s.storyName}>{copy.channel}</span>
          <span className={s.sticker}>
            <strong>{copy.shop}</strong>
            <span className={s.shortLink}>{copy.order}</span>
          </span>
        </span>
      );
    case 'live':
      return (
        <span className={s.overlay}>
          <span className={s.liveBadge}>{copy.live}</span>
          <span className={s.bubbles}>
            <span>{copy.ask}</span>
            <span>{copy.answer}</span>
          </span>
          <span className={s.liveProduct}>
            <span className={s.swatch} />
            <strong>{copy.shop}</strong>
            <span>{price}</span>
          </span>
        </span>
      );
    case 'ugc':
      return (
        <span className={`${s.adCard} ${s.overlay}`}>
          <span className={s.adTop}>
            <strong>{copy.shop}</strong>
            <small>{copy.sponsored}</small>
          </span>
          <span className={`${s.swatch} ${s.adMedia}`} />
          <span className={s.adBottom}>
            <span>{price}</span>
            <span className={s.miniButton}>{copy.order}</span>
          </span>
        </span>
      );
    case 'bundle':
      return (
        <span className={`${s.pieces} ${s.overlay}`}>
          {[copy.video, copy.reel, copy.story].map((name) => (
            <span className={s.piece} key={name}>
              <span className={s.swatch} />
              <span>{name}</span>
            </span>
          ))}
        </span>
      );
  }
}

export function PlacementFrame({
  scene,
  copy,
  price,
  time,
  segment,
  position = null,
}: {
  scene: PlacementScene;
  copy: FrameCopy;
  price: string;
  /** The player's clock; left out where the position is what matters. */
  time?: { at: string; total: string };
  /** The segment's times, beside its label. */
  segment?: string;
  position?: PlacementPosition | null;
}) {
  const vertical = VERTICAL.has(scene);
  const at = position ? ({ '--at': STARTS[position] } as CSSProperties) : undefined;
  return (
    <div className={s.frame} data-short={vertical} data-scene={scene} style={at}>
      {STAGED.has(scene) ? (
        <>
          <span className={s.sceneTable} />
          <span className={s.sceneBody} />
          <span className={s.sceneHead} />
          <span className={s.sceneStack} aria-hidden="true">
            <span />
            <span />
            <span />
          </span>
        </>
      ) : null}
      {PLAYER.has(scene) ? (
        <>
          <span className={s.chromeTop} data-banner={scene === 'topBanner'}>
            <span className={s.chromeAvatar} />
            <span>
              {copy.title} · {copy.channel}
            </span>
          </span>
          <span className={s.chromeBottom}>
            <span className={s.track}>
              <span className={s.played} />
              {scene === 'midroll' ? (
                <>
                  <span className={`${s.segment} ${s.overlay}`} />
                  <span className={`${s.segmentLabel} ${s.overlay}`} data-end={position === 'END'}>
                    {copy.segment}
                    {segment ? ` ${segment}` : ''}
                  </span>
                </>
              ) : null}
              {scene === 'dedicated' ? <span className={`${s.segment} ${s.segmentAll} ${s.overlay}`} /> : null}
              <span className={s.playhead} />
            </span>
            {time ? (
              <span className={s.time}>
                <span>{time.at}</span>
                <span>{time.total}</span>
              </span>
            ) : null}
          </span>
        </>
      ) : null}
      <Overlay key={scene} scene={scene} copy={copy} price={price} />
    </div>
  );
}
