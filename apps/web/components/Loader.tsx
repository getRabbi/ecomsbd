'use client';

import { useEffect, useState, useSyncExternalStore } from 'react';

import { holdLoader, LOGO_SRC, setMarksOnPage } from '@/lib/logo-loader';

/** The brand mark hopping over moving ground: the one loading picture (styles: `.logorun`). */
export function LogoRun({ size = 56 }: { size?: number }) {
  return (
    <span className="logorun" style={{ width: size, height: size }} aria-hidden="true">
      <i className="logorun__shadow" />
      {/* A 96 px PNG the header already loaded; no image optimiser on this plan. */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img className="logorun__mark" src={LOGO_SRC} alt="" />
      <i className="logorun__ground" />
    </span>
  );
}

// One logo at a time: of five loading cards only the topmost draws it, and it moves down
// to the next as each one fills. While any is on the page, the card over it stays away.
let marks: HTMLElement[] = [];
const listeners = new Set<() => void>();

function changeMarks(next: HTMLElement[]): void {
  marks = next.sort((a, b) => (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1));
  setMarksOnPage(marks.length);
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** Whether another loading spot, higher on the page, already shows the logo. */
function useMark(): [(element: HTMLElement | null) => void, boolean] {
  const [element, setElement] = useState<HTMLElement | null>(null);
  const first = useSyncExternalStore(subscribe, () => marks[0] ?? null, () => null);
  useEffect(() => {
    if (!element) return;
    changeMarks([...marks, element]);
    return () => changeMarks(marks.filter((mark) => mark !== element));
  }, [element]);
  return [setElement, first !== null && first !== element];
}

/** Put inside a placeholder (position: relative): the running logo over its grey bars. */
export function LoadingMark() {
  const [ref, elsewhere] = useMark();
  return (
    <span ref={ref} className="loadmark">
      {elsewhere ? null : <LogoRun size={48} />}
    </span>
  );
}

/** The running mark with its words. `screen`: alone on a page that has nothing else yet. */
export function LogoLoader({ label, screen = false }: { label: string; screen?: boolean }) {
  const [ref, elsewhere] = useMark();
  return (
    <span ref={ref} className={screen ? 'logoloader logoloader--screen' : 'logoloader'} role="status">
      {elsewhere ? null : <LogoRun size={screen ? 84 : 28} />}
      <span>{label}</span>
    </span>
  );
}

/** Show the running logo while `busy`, for work that does not go through `lib/api`. */
export function useLoaderWhile(busy: boolean): void {
  useEffect(() => (busy ? holdLoader() : undefined), [busy]);
}
