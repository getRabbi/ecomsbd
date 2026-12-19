'use client';

import type { ReactNode } from 'react';

import { PlacementFrame } from '@/components/site/PlacementFrame';
import s from '@/components/site/placement.module.css';
import { Chip } from '@/components/ui';
import { formatName, platformName } from '@/lib/channel';
import { money } from '@/lib/network';
import { placementCopy, PLACEMENTS, secondsLine, type PlacementPosition } from '@/lib/placements';
import { useSession } from '@/lib/session';

export const SAMPLE_PRICE_PAISA = 185_000;

/** Seconds on screen and the platforms a format runs on. */
export function PlacementFacts({ format }: { format: string }) {
  const { locale } = useSession();
  const entry = PLACEMENTS[format];
  if (!entry) return null;
  const seconds = secondsLine(format, locale);
  return (
    <span className={s.agreedChips}>
      {seconds ? <Chip label={seconds} /> : null}
      {entry.platforms.length ? (
        entry.platforms.map((p) => <Chip key={p} label={platformName(p)} />)
      ) : (
        <Chip label={placementCopy[locale].anywhere} />
      )}
    </span>
  );
}

/**
 * Fees P1: one format, read only, drawn as the buyer sees it: the wizard's
 * chosen format, a sponsored offer's placement, a hire's. `facts` adds the
 * seconds and platforms (while choosing); `children` adds lines of its own.
 */
export function AdPlacement({
  format,
  position = null,
  facts = false,
  children,
}: {
  format: string;
  position?: PlacementPosition | null;
  facts?: boolean;
  children?: ReactNode;
}) {
  const { locale } = useSession();
  const entry = PLACEMENTS[format];
  if (!entry) return null;
  const c = placementCopy[locale];
  return (
    <figure className={s.agreed} data-testid="ad-placement" data-format={format}>
      <div className={s.frameStage} aria-hidden="true">
        <PlacementFrame scene={entry.scene} copy={c.frame} price={money(SAMPLE_PRICE_PAISA, locale)} position={position} />
      </div>
      <figcaption>
        <strong>
          {formatName(format, locale)}
          {position ? ` · ${c.positions[position]}` : ''}
        </strong>
        <span className="muted">{c.scenes[entry.scene].body}</span>
        {facts ? <PlacementFacts format={format} /> : null}
        {children}
      </figcaption>
    </figure>
  );
}

/** "Where in the video", for the formats that let the two sides choose. */
export function PositionField({
  format,
  value,
  onChange,
}: {
  format: string;
  value: string;
  onChange: (position: string) => void;
}) {
  const { locale } = useSession();
  const positions = PLACEMENTS[format]?.positions ?? [];
  if (!positions.length) return null;
  const c = placementCopy[locale];
  return (
    <label className="field">
      <span className="field__label">{c.position}</span>
      <select className="select" value={value} data-testid="placement-position" onChange={(e) => onChange(e.target.value)}>
        <option value="">{c.anyPosition}</option>
        {positions.map((p) => (
          <option key={p} value={p}>
            {c.positions[p]}
          </option>
        ))}
      </select>
    </label>
  );
}
