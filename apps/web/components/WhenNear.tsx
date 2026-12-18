'use client';

import { useEffect, useRef, useState, type ReactNode } from 'react';

/** Start this far before the block scrolls into view, so it is usually there on arrival. */
const NEAR = '300px 0px';

/**
 * Mounts its children (and so starts their reads) once the block is near the screen
 * and `ready`: the reads at the top of a page go first instead of sharing one slow
 * server with twelve others (Q-8). Once shown it stays. `onShow` must be stable.
 */
export function WhenNear({
  ready = true,
  fallback = null,
  onShow,
  children,
}: {
  ready?: boolean;
  fallback?: ReactNode;
  onShow?: (shown: true) => void;
  children: ReactNode;
}) {
  const [shown, setShown] = useState(false);
  const place = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const node = place.current;
    if (shown || !ready || !node) return undefined;
    const observer = new IntersectionObserver(
      (entries) => {
        if (!entries.some((entry) => entry.isIntersecting)) return;
        setShown(true);
        onShow?.(true);
      },
      { rootMargin: NEAR },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [shown, ready, onShow]);

  return shown ? children : <div ref={place}>{fallback}</div>;
}
