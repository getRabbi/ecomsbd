'use client';

import './market-v2.css';
import { useEffect, useState } from 'react';

/** Jumps to the parts of the page; the one being read is dark. */
export function SectionNav({ sections, label }: { sections: [id: string, label: string][]; label: string }) {
  const [at, setAt] = useState(sections[0]?.[0]);
  const ids = sections.map(([id]) => id).join();
  useEffect(() => {
    const onScreen = () => {
      const passed = ids.split(',').filter((id) => (document.getElementById(id)?.getBoundingClientRect().top ?? Infinity) < window.innerHeight * 0.4);
      const last = passed.at(-1);
      if (last) setAt(last);
    };
    window.addEventListener('scroll', onScreen, { passive: true });
    return () => window.removeEventListener('scroll', onScreen);
  }, [ids]);
  return (
    <nav className="mv-nav" aria-label={label}>
      {sections.map(([id, text]) => (
        <a key={id} href={`#${id}`} aria-current={at === id ? 'true' : undefined} onClick={() => setAt(id)}>
          {text}
        </a>
      ))}
    </nav>
  );
}
