'use client';

import { Placements } from '@/components/site/Placements';
import { money } from '@/lib/network';
import { placementCopy, PLACEMENT_FORMATS, PLACEMENTS, SCENES } from '@/lib/placements';
import { useSession } from '@/lib/session';

import { PlacementFacts, SAMPLE_PRICE_PAISA } from './AdPlacement';

/** Fees P1: every ad format in tabs, for the Creators hub (loaded when it is opened). */
export function AdPlacementGuide() {
  const { locale } = useSession();
  const c = placementCopy[locale];
  return (
    <Placements
      scenes={SCENES}
      items={c.scenes}
      label={c.tabs}
      copy={c.frame}
      price={money(SAMPLE_PRICE_PAISA, locale)}
      detail={(scene) => (
        <PlacementFacts format={PLACEMENT_FORMATS.find((code) => PLACEMENTS[code]?.scene === scene) ?? ''} />
      )}
    />
  );
}
