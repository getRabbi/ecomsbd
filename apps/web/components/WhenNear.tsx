'use client';

import { useEffect, useRef, useState, type ReactNode } from 'react';

/** Start this far before the block scrolls into view, so it is usually there on arrival. */
const NEAR = '300px 0px';

/**
 * Mounts its children (and so starts their reads) once the block is near the screen.
 * They need not wait for the top of the page: the API answers one person's reads in the
 * order they were sent, a few at a time. Once shown it stays. `onShow` must be stable.
 */
export function WhenNear({
  fallback = null,
  margin = NEAR,
  onShow,
  children,
}: {
  fallback?: ReactNode;
  /** How far before the screen it starts; `0px`: only once it is on the screen. */
  margin?: string;
  onShow?: (shown: true) => void;
  children: ReactNode;
}) {
  const [shown, setShown] = useState(false);
  const place = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const node = place.current;
    if (shown || !node) return undefined;
    const observer = new IntersectionObserver(
      (entries) => {
        if (!entries.some((entry) => entry.isIntersecting)) return;
        setShown(true);
        onShow?.(true);
      },
      { rootMargin: margin },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [shown, onShow, margin]);

  return shown ? children : <div ref={place}>{fallback}</div>;
}
