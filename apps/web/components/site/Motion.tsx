'use client';

import { useEffect } from 'react';

/**
 * WP-S2: the site's one motion script (a few hundred bytes). Loops (`data-loop`)
 * pause while they are off screen, and a visitor who asked their browser to
 * save data gets the final, still states (CSS reads `data-save-data`).
 * Everything else that moves is CSS.
 */
export function Motion() {
  useEffect(() => {
    const site = document.querySelector('[data-site]');
    const connection = (navigator as Navigator & { connection?: { saveData?: boolean } }).connection;
    if (connection?.saveData) site?.setAttribute('data-save-data', '');
    const observer = new IntersectionObserver((entries) => {
      for (const entry of entries) entry.target.toggleAttribute('data-paused', !entry.isIntersecting);
    });
    document.querySelectorAll('[data-loop]').forEach((node) => observer.observe(node));
    return () => observer.disconnect();
  }, []);
  return null;
}
