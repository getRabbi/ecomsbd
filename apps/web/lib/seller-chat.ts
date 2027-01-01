import type { JobNow } from './seller-jobs.ts';

/** The short answers that fit a chat (Messages.dc.html): by what the two do together now. */
export const QUICK = { watch: 3, making: 3, sells: 3, new: 3 } as const;
export type QuickSet = keyof typeof QUICK;

export function quickFor(stand: Pick<JobNow, 'line' | 'at'> | null, sells: boolean): QuickSet {
  if (stand?.line === 'review') return 'watch';
  if (stand && stand.at !== null && stand.at < 4) return 'making';
  return sells ? 'sells' : 'new';
}

interface ChatRow {
  id: string;
  subject?: string | null;
  listing: { title_en?: string | null; title_bn?: string | null };
  counterpart: { name?: string; handle?: string | null };
  last_message: { body: string | null } | null;
}

/** Chats by a creator's name, handle, what it is about or the last words. */
export function findChats<T extends ChatRow>(rows: readonly T[], text: string): T[] {
  const want = text.trim().toLowerCase().replace(/^@/, '');
  if (!want) return [...rows];
  return rows.filter((row) => [row.counterpart.name, row.counterpart.handle, row.subject, row.listing.title_en, row.listing.title_bn, row.last_message?.body].some((part) => part?.toLowerCase().includes(want)));
}

/** The chat to open: the one in the address, or the newest with that creator (`?with=`). */
export function openChat<T extends ChatRow>(rows: readonly T[], thread: string | null, handle: string | null): string | null {
  if (thread) return thread;
  const want = handle?.replace(/^@/, '').toLowerCase();
  return want ? (rows.find((row) => row.counterpart.handle?.toLowerCase() === want)?.id ?? null) : null;
}
