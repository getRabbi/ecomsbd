'use client';

import { useEffect, useRef, useState, useSyncExternalStore } from 'react';

import { useKit } from './runtime';

/**
 * Transient "saved / sent / copied" messages (P6). `toast()` works from anywhere;
 * the one `<Toaster />` in the workspace layout shows them: a lite stack until the
 * kit loads, then the kit's GlassToaster. Errors that must stay on screen remain
 * `.notice`. No kit code on first load: the kit arrives through `kit-entry`.
 */
type Action = { label: string; onAction: () => void };
type Item = { id: number; message: string; action?: Action };

const ACTION_MS = 10_000;

let items: Item[] = [];
let next = 1;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());

/** `action` is a button on the message, like Undo; the message then stays long enough to press it. */
export function toast(message: string, action?: Action): void {
  const item = { id: next++, message, action };
  items = [...items, item].slice(-3);
  emit();
  setTimeout(() => {
    items = items.filter((row) => row.id !== item.id);
    emit();
  }, action ? ACTION_MS : 3200);
}

function useItems(): Item[] {
  return useSyncExternalStore(
    (l) => (listeners.add(l), () => listeners.delete(l)),
    () => items,
    () => items,
  );
}

export function Toaster() {
  const kit = useKit();
  const list = useItems();
  const sent = useRef(new Set<number>());
  // Rendered only after the session loads (never in prerendered HTML), so the saved choice is readable here.
  const [glass] = useState<'full' | 'lite'>(() => {
    try {
      return localStorage.getItem('glass:lite') === '1' ? 'lite' : 'full';
    } catch {
      return 'full';
    }
  });

  // "Kom effect": html[data-glass] follows the saved choice on every page.
  useEffect(() => {
    document.documentElement.dataset.glass = glass;
  }, [glass]);

  useEffect(() => {
    if (!kit) return;
    for (const item of list) {
      if (sent.current.has(item.id)) continue;
      sent.current.add(item.id);
      if (item.action) kit.toast(item.message, { action: item.action, duration: ACTION_MS });
      else kit.toast(item.message);
    }
  }, [kit, list]);

  if (kit && glass === 'full') return <kit.GlassToaster side="bottom" align="center" />;
  return (
    <div className="toaster" role="status" aria-live="polite" data-testid="toaster">
      {list.map((item) => (
        <div key={item.id} className="toaster__item glass-lite">
          {item.message}
          {item.action ? (
            <button
              type="button"
              className="toaster__action"
              onClick={() => {
                items = items.filter((row) => row.id !== item.id);
                emit();
                item.action?.onAction();
              }}
            >
              {item.action.label}
            </button>
          ) : null}
        </div>
      ))}
    </div>
  );
}
