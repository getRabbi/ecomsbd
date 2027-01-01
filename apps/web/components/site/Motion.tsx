'use client';

import { useEffect } from 'react';

import { KIND_COOKIE } from '@/lib/kind-cookie';

/**
 * The small things a page does once it runs: loops (`data-loop`) pause while they are off
 * screen, a visitor who asked their browser to save data gets the final, still states, and the
 * menu bar follows the login in another tab.
 */

const MEMBER = new RegExp(`(?:^|; )${KIND_COOKIE}=(seller|creator)(?:;|$)`);

/** The same look at the cookie before the first paint, so the buttons never change places. */
export const MEMBER_BOOT = `(function(){try{var m=document.cookie.match(/(?:^|; )${KIND_COOKIE}=(seller|creator)(?:;|$)/);if(m)document.currentScript.parentElement.setAttribute('data-member',m[1])}catch(e){}})()`;

export function Motion() {
  useEffect(() => {
    const site = document.querySelector('[data-site]');
    const member = () => {
      const kind = MEMBER.exec(document.cookie)?.[1];
      if (kind) site?.setAttribute('data-member', kind);
      else site?.removeAttribute('data-member');
    };
    member();
    window.addEventListener('pageshow', member);
    document.addEventListener('visibilitychange', member);
    const connection = (navigator as Navigator & { connection?: { saveData?: boolean } }).connection;
    if (connection?.saveData) site?.setAttribute('data-save-data', '');
    const observer = new IntersectionObserver((entries) => {
      for (const entry of entries) entry.target.toggleAttribute('data-paused', !entry.isIntersecting);
    });
    document.querySelectorAll('[data-loop]').forEach((node) => observer.observe(node));
    return () => {
      observer.disconnect();
      window.removeEventListener('pageshow', member);
      document.removeEventListener('visibilitychange', member);
    };
  }, []);
  return null;
}
