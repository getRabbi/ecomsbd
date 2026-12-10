'use client';

import { useEffect } from 'react';

/**
 * WP-S2: the site's one motion script (a few hundred bytes). Loops (`data-loop`)
 * pause while they are off screen, and a visitor who asked their browser to
 * save data gets the final, still states (CSS reads `data-save-data`).
 * Everything else that moves is CSS. Pilot prep: while a dark section
 * (`data-dark`) is under the sticky header, the header gets `data-over-dark`
 * and CSS makes it solid white instead of a grey blur of the dark below.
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

    const header = document.querySelector('[data-site-header]');
    const under = new Set<Element>();
    let strip: IntersectionObserver | null = null;
    const watch = () => {
      strip?.disconnect();
      under.clear();
      header?.removeAttribute('data-over-dark');
      if (!header) return;
      // The root shrinks to the header's strip at the top of the viewport.
      const bottom = Math.max(0, window.innerHeight - header.getBoundingClientRect().height);
      strip = new IntersectionObserver(
        (entries) => {
          for (const entry of entries) {
            if (entry.isIntersecting) under.add(entry.target);
            else under.delete(entry.target);
          }
          header.toggleAttribute('data-over-dark', under.size > 0);
        },
        { rootMargin: `0px 0px -${bottom}px 0px` },
      );
      document.querySelectorAll('[data-dark]').forEach((node) => strip?.observe(node));
    };
    watch();
    window.addEventListener('resize', watch);
    return () => {
      observer.disconnect();
      strip?.disconnect();
      window.removeEventListener('resize', watch);
    };
  }, []);
  return null;
}
