import { platformKey, type PlatformKey } from '@/lib/market-v2';

/** The design's own drawings (`docs/design/marketplace-v2`), all on a 24 × 24 field. */

const PLATFORM: Record<Exclude<PlatformKey, 'other'>, { color: string; path: string }> = {
  facebook: {
    color: '#1877f2',
    path: 'M13.5 21v-8h2.7l.4-3.1h-3.1V7.9c0-.9.3-1.5 1.6-1.5h1.6V3.6c-.3 0-1.3-.1-2.4-.1-2.4 0-4 1.5-4 4.1v2.3H7.6V13h2.7v8z',
  },
  youtube: { color: '#ff0000', path: 'M8.5 6.5l10 5.5-10 5.5z' },
  tiktok: {
    color: '#0b0b0b',
    path: 'M13 4h3c.2 2 1.5 3.4 3.5 3.6v3c-1.3 0-2.5-.4-3.5-1.1V15a5.2 5.2 0 1 1-5.2-5.2c.3 0 .6 0 .9.1v3.1a2.2 2.2 0 1 0 1.3 2z',
  },
  instagram: {
    color: '#d62976',
    path: 'M8 5h8a3 3 0 0 1 3 3v8a3 3 0 0 1-3 3H8a3 3 0 0 1-3-3V8a3 3 0 0 1 3-3zm4 4a3 3 0 1 0 0 6 3 3 0 0 0 0-6z',
  },
};

export function PlatformMark({ code, size = 20 }: { code: string | null | undefined; size?: number }) {
  const key = platformKey(code);
  if (key === 'other') return null;
  const { color, path } = PLATFORM[key];
  return (
    <span className="mv-platform" style={{ width: size, height: size, borderRadius: Math.round(size * 0.29), background: color }} aria-hidden="true">
      <svg width={Math.round(size * 0.78)} height={Math.round(size * 0.78)} viewBox="0 0 24 24" fill="#fff" fillRule="evenodd">
        <path d={path} />
      </svg>
    </span>
  );
}

const FORMAT: Record<string, string> = {
  SHORT_VIDEO: 'M7 3h10v18H7zM11 9.5l3.5 2.5-3.5 2.5z',
  DEDICATED_VIDEO: 'M3 6h18v12H3zM10.5 9.5l4 2.5-4 2.5z',
  STORY_SET: 'M8 4h8v16H8zM4 7v10M20 7v10',
  LIVE_SELLING: 'M9 12a3 3 0 1 0 6 0 3 3 0 1 0-6 0M6 6.5a8 8 0 0 0 0 11M18 6.5a8 8 0 0 1 0 11',
  BY_VIEWS: 'M8 5l12 7-12 7z',
  COMMISSION_ONLY:
    'M6 18L18 6M7.5 9a1.8 1.8 0 1 0 0-3.6 1.8 1.8 0 0 0 0 3.6zM16.5 18.6a1.8 1.8 0 1 0 0-3.6 1.8 1.8 0 0 0 0 3.6z',
};

export function FormatIcon({ format, size = 22 }: { format: string; size?: number }) {
  return <Line d={FORMAT[format] ?? FORMAT.DEDICATED_VIDEO ?? ''} size={size} width={2} />;
}

/** A stroked drawing in the text's colour. */
export function Line({ d, size = 20, width = 2.2 }: { d: string; size?: number; width?: number }) {
  return (
    <svg className="mv-line" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={width} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}

export const TICK = 'M5 12.5l4.5 4.5L19 7.5';
export const CROSS = 'M6 6l12 12M18 6L6 18';
export const LEFT = 'M15 5l-7 7 7 7';
export const RIGHT = 'M9 5l7 7-7 7';
export const PLUS = 'M12 5v14M5 12h14';
export const CLOCK = 'M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM12 8v4.5l3 2';
export const SHARE = 'M12 15V4M8 8l4-4 4 4M5 13v7h14v-7';
export const OPEN = 'M9 5H5v14h14v-4M13 5h6v6M19 5l-9 9';
export const SHIELD = 'M12 3l8 3v6c0 5-3.5 7.5-8 9-4.5-1.5-8-4-8-9V6zM8.5 12l2.5 2.5 4.5-5';
export const SLIDERS = 'M4 7h10M18 7h2M14 4.5v5M4 17h2M10 17h10M8 14.5v5';

/** The blue mark of a channel ecomsbd read itself. */
export function VerifiedMark({ label, size = 19 }: { label: string; size?: number }) {
  return (
    <svg className="mv-line" role="img" aria-label={label} width={size} height={size} viewBox="0 0 24 24">
      <path d="M12 1.5l2.7 2 3.3-.2 1 3.2 2.8 1.9-1.1 3.1 1.1 3.1-2.8 1.9-1 3.2-3.3-.2-2.7 2-2.7-2-3.3.2-1-3.2-2.8-1.9 1.1-3.1L2.2 8.4 5 6.5l1-3.2 3.3.2z" fill="#2f8bf5" />
      <path d="M8 11.8l2.8 2.7L16 9.2" fill="none" stroke="#fff" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function Star({ size = 14, on = true }: { size?: number; on?: boolean }) {
  return (
    <svg className="mv-line" width={size} height={size} viewBox="0 0 24 24" fill={on ? '#e08a00' : '#d5dce4'} aria-hidden="true">
      <path d="M12 2.5l2.9 6 6.6.9-4.8 4.6 1.2 6.5L12 17.3l-5.9 3.2 1.2-6.5L2.5 9.4l6.6-.9z" />
    </svg>
  );
}

export function Bookmark({ on, size = 19 }: { on: boolean; size?: number }) {
  return (
    <svg className="mv-line" width={size} height={size} viewBox="0 0 24 24" fill={on ? 'var(--brand)' : 'none'} stroke={on ? 'var(--brand)' : 'currentColor'} strokeWidth="2.2" strokeLinejoin="round" aria-hidden="true">
      <path d="M6 4h12v17l-6-4.5L6 21z" />
    </svg>
  );
}

export function Play({ size = 16 }: { size?: number }) {
  return (
    <svg className="mv-line" width={size} height={size} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
      <path d="M8 5l12 7-12 7z" />
    </svg>
  );
}
