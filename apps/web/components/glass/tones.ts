// Tint classes live here so Tailwind (which scans only components/glass and the kit) generates them.
export const TONE = {
  brand: 'bg-[var(--brand)] text-[var(--ink)]',
  ink: 'bg-[var(--ink)] text-white',
  good: 'bg-[var(--good)] text-white',
  bad: 'bg-[var(--bad)] text-white',
} as const;
export type Tone = keyof typeof TONE;
