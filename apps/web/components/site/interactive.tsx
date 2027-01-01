'use client';

import {
  useEffect,
  useId,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from 'react';

/**
 * The site's only scripts besides the placement frame: a disclosure menu and a
 * tab set. Both render complete HTML on the server (a native `<details>`; the
 * first tab's panel), so the page reads and works before this loads.
 */

/** A `<details>` menu that also closes on Escape, an outside click, or a followed link. */
export function Disclosure({
  className,
  summaryClassName,
  summaryHere,
  summary,
  label,
  name,
  children,
}: {
  className?: string;
  summaryClassName?: string;
  /** Marks the button while the page is one of the menu's own. */
  summaryHere?: string;
  summary: ReactNode;
  label?: string;
  /** Of the menus with one name only one is open at a time, also with the keyboard. */
  name?: string;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDetailsElement>(null);

  useEffect(() => {
    function onPointer(event: PointerEvent) {
      const menu = ref.current;
      if (menu?.open && !menu.contains(event.target as Node)) menu.removeAttribute('open');
    }
    // On the page, not on the menu: a mouse click does not put the focus into it everywhere.
    function onKey(event: globalThis.KeyboardEvent) {
      const menu = ref.current;
      if (event.key === 'Escape' && menu?.open) {
        menu.removeAttribute('open');
        menu.querySelector('summary')?.focus();
      }
    }
    document.addEventListener('pointerdown', onPointer);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('pointerdown', onPointer);
      document.removeEventListener('keydown', onKey);
    };
  }, []);

  return (
    <details
      ref={ref}
      name={name}
      className={className}
      onClick={(event) => {
        if ((event.target as HTMLElement).closest('a')) ref.current?.removeAttribute('open');
      }}
    >
      <summary className={summaryClassName} aria-label={label} data-here={summaryHere}>
        {summary}
      </summary>
      {children}
    </details>
  );
}

/** WAI-ARIA tabs with arrow-key movement; panels are server-rendered children. */
export function Tabs({
  label,
  tabs,
  listClassName,
  tabClassName,
  headClassName,
  head,
}: {
  label: string;
  tabs: { key: string; label: string; panel: ReactNode }[];
  listClassName?: string;
  tabClassName?: string;
  headClassName?: string;
  head?: ReactNode;
}) {
  const [active, setActive] = useState(0);
  const base = useId();
  const buttons = useRef<(HTMLButtonElement | null)[]>([]);

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const moves: Record<string, number> = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 };
    let next: number | null = null;
    const move = moves[event.key];
    if (move !== undefined) next = (active + move + tabs.length) % tabs.length;
    if (event.key === 'Home') next = 0;
    if (event.key === 'End') next = tabs.length - 1;
    if (next === null) return;
    event.preventDefault();
    setActive(next);
    buttons.current[next]?.focus();
  }

  const list = (
    <div role="tablist" aria-label={label} className={listClassName} onKeyDown={onKeyDown}>
      {tabs.map((tab, index) => (
        <button
          key={tab.key}
          ref={(node) => {
            buttons.current[index] = node;
          }}
          type="button"
          role="tab"
          id={`${base}-tab-${tab.key}`}
          aria-controls={`${base}-panel-${tab.key}`}
          aria-selected={index === active}
          tabIndex={index === active ? 0 : -1}
          className={tabClassName}
          onClick={() => setActive(index)}
        >
          {tab.label}
        </button>
      ))}
    </div>
  );

  return (
    <>
      {head ? (
        <div className={headClassName}>
          {head}
          {list}
        </div>
      ) : (
        list
      )}
      {tabs.map((tab, index) => (
        <div
          key={tab.key}
          role="tabpanel"
          id={`${base}-panel-${tab.key}`}
          aria-labelledby={`${base}-tab-${tab.key}`}
          hidden={index !== active}
          tabIndex={0}
        >
          {tab.panel}
        </div>
      ))}
    </>
  );
}
