/* eslint-disable @next/next/no-img-element -- signed storage links, a few KB each */

/** Calm, dark niche colours: white words on them keep a contrast of 4.5:1 (D11). */
const TONES: Record<string, string> = {
  'womens-fashion': '#7a2f57',
  'mens-fashion': '#2c4a78',
  kids: '#7a4a12',
  'beauty-skincare': '#8a3352',
  'health-personal-care': '#1f5f56',
  'gadgets-accessories': '#23476b',
  'home-kitchen': '#6a4527',
  'food-groceries': '#7d3a1c',
  'books-stationery': '#4b3f78',
  'sports-fitness': '#255c38',
  'jewellery-watches': '#6b4a14',
  'crafts-local': '#5d3f2a',
};

const initial = (name: string) => (name.trim()[0] ?? '?').toUpperCase();
const tone = (niche: string | null | undefined) => TONES[niche ?? ''] ?? '#0c2744';

/**
 * Fills its box with the creator's photo. Without one: a quiet card in the niche's colour
 * with the first letter of the name, never a sample photo (D11).
 */
export function Photo({ name, url, niche, eager = false }: { name: string; url: string | null; niche?: string | null; eager?: boolean }) {
  if (url) return <img className="mv-photo" src={url} alt="" loading={eager ? 'eager' : 'lazy'} />;
  return (
    <span className="mv-photo mv-photo--none" style={{ background: `linear-gradient(160deg, ${tone(niche)} 0%, #0c2744 130%)` }} aria-hidden="true">
      {initial(name)}
    </span>
  );
}

/** The small round face. */
export function Face({ name, url, niche, size }: { name: string; url: string | null; niche?: string | null; size: number }) {
  const box = { width: size, height: size };
  if (url) return <img className="mv-face" src={url} alt="" loading="lazy" style={box} />;
  return (
    <span className="mv-face mv-face--none" style={{ ...box, fontSize: Math.round(size * 0.42), background: tone(niche) }} aria-hidden="true">
      {initial(name)}
    </span>
  );
}
