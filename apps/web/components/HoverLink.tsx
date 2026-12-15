'use client';

import Link from 'next/link';
import { type ComponentProps, useState } from 'react';

/**
 * P3: a `next/link` that prefetches only when the pointer or focus reaches it.
 *
 * The default prefetches every link in view, and the shell renders the same nav
 * in more than one place (sidebar, collapsed rail, phone drawer, menus), so a
 * page load fetched each sidebar route's RSC payload three or four times while
 * the page's own API calls were waiting. Here a route is fetched once, when the
 * person shows they may open it; Next keeps that answer for the click.
 */
export default function HoverLink({
  prefetch,
  onMouseEnter,
  onFocus,
  onTouchStart,
  ...rest
}: ComponentProps<typeof Link>) {
  const [hot, setHot] = useState(false);
  return (
    <Link
      {...rest}
      prefetch={prefetch === false ? false : hot ? prefetch ?? null : false}
      onMouseEnter={(event) => {
        setHot(true);
        onMouseEnter?.(event);
      }}
      onFocus={(event) => {
        setHot(true);
        onFocus?.(event);
      }}
      onTouchStart={(event) => {
        setHot(true);
        onTouchStart?.(event);
      }}
    />
  );
}
