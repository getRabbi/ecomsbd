'use client';

import { useEffect } from 'react';

import { cellNames } from '@/lib/phone-tables';

/**
 * M4: a shop's phone shows no table. The style sheet turns a row into a list item; this
 * gives every value the name of its column, and marks the ones that say nothing.
 */
export function PhoneTables() {
  useEffect(() => {
    const phone = window.matchMedia('(max-width: 767px)');
    let asked = 0;
    const name = () => {
      asked = 0;
      if (!phone.matches) return;
      for (const table of document.querySelectorAll<HTMLTableElement>('.shell table.table')) {
        const heads = [...(table.tHead?.rows[0]?.cells ?? [])].map((cell) => ({ text: cell.innerText.trim() || (cell.textContent ?? '').trim(), span: cell.colSpan }));
        if (!heads.length) continue;
        for (const body of table.tBodies) {
          for (const row of body.rows) {
            const names = cellNames(heads, [...row.cells].map((cell) => cell.colSpan));
            [...row.cells].forEach((cell, at) => {
              if (names[at] && cell.dataset.label !== names[at]) cell.dataset.label = names[at];
              const says = (cell.textContent ?? '').trim();
              cell.toggleAttribute('data-empty', (says === '' || says === '—') && !cell.querySelector('input, button, a, img, svg, select, [aria-busy]'));
            });
          }
        }
      }
    };
    const ask = () => {
      if (!asked) asked = requestAnimationFrame(name);
    };
    const seen = new MutationObserver(ask);
    seen.observe(document.body, { childList: true, subtree: true, characterData: true });
    phone.addEventListener('change', ask);
    ask();
    return () => {
      seen.disconnect();
      phone.removeEventListener('change', ask);
      cancelAnimationFrame(asked);
    };
  }, []);
  return null;
}
