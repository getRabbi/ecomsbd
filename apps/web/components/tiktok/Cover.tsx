'use client';

import { useState } from 'react';

import { lengthLine, safeUrl } from '@/lib/tiktok';

import styles from './tiktok.module.css';

/** TikTok's own picture of a video. The link ends after a few hours: then a plain tile. */
export function Cover({ url, seconds }: { url: string | null; seconds?: number | null }) {
  const [broken, setBroken] = useState<string | null>(null);
  const src = safeUrl(url);
  const length = lengthLine(seconds ?? null);
  return (
    <span className={styles.cover}>
      {src && broken !== src ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={src} alt="" loading="lazy" referrerPolicy="no-referrer" onError={() => setBroken(src)} />
      ) : (
        <span aria-hidden="true">TikTok</span>
      )}
      {length ? <span className={styles.length}>{length}</span> : null}
    </span>
  );
}
