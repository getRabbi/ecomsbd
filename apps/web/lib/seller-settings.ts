/** One Settings page for the seller's app and the Workstation, in six groups (seller final, D22). */
export const SETTINGS_GROUPS = ['work', 'plan', 'orders', 'alerts', 'people', 'account'] as const;
export type SettingsGroup = (typeof SETTINGS_GROUPS)[number];

/** What opens beside the page. */
export const SETTINGS_PANELS = ['shop', 'page', 'me', 'verify', 'security', 'data'] as const;
export type SettingsPanel = (typeof SETTINGS_PANELS)[number];

/** `?s=` of the page before this one (e-mails, notices and bookmarks have it). */
const OLD_SECTIONS: Record<string, SettingsGroup> = {
  deals: 'work',
  paying: 'work',
  notifications: 'alerts',
  team: 'people',
  verification: 'account',
  language: 'account',
  privacy: 'account',
  display: 'account',
  workstation: 'orders',
};
const OPENS: Record<string, SettingsPanel> = { verification: 'verify', privacy: 'data' };

export function groupOf(section: string | null): SettingsGroup | null {
  if (!section) return null;
  return SETTINGS_GROUPS.find((group) => group === section) ?? OLD_SECTIONS[section] ?? null;
}

/** The panel an address asks for: `?edit=`, or an old section that is a panel now. */
export function panelOf(edit: string | null, section: string | null): SettingsPanel | null {
  return SETTINGS_PANELS.find((panel) => panel === edit) ?? OPENS[section ?? ''] ?? null;
}

/** Quiet at night: what turning it on starts with. */
export const NIGHT = { quiet_hours_start: 22, quiet_hours_end: 8 } as const;

export const isQuiet = (start: number | null, end: number | null): boolean => start !== null && end !== null;

/** The categories that stay off after one switch. */
export function mutedAfter(muted: readonly string[], category: string, on: boolean): string[] {
  const rest = muted.filter((one) => one !== category);
  return on ? rest : [...rest, category];
}

/** "14:00" in the clock people read here: 2 PM. */
export function hourOf(hour: number): { hour: number; part: 'night' | 'morning' | 'noon' | 'afternoon' | 'evening' } {
  const part = hour < 5 || hour >= 20 ? 'night' : hour < 12 ? 'morning' : hour < 16 ? 'noon' : hour < 18 ? 'afternoon' : 'evening';
  return { hour: hour % 12 || 12, part };
}
