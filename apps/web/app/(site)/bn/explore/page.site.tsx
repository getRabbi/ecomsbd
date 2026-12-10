// WP "Static public site": this path in the static export (`SITE_BUILD=static`, `*.site.tsx`).
import { ExplorePage } from '@/components/site/ExplorePage';

export { metadata } from './page';

/** The directory's closed state: the public market's pages come with SSR (a paid-plan trigger). */
export default function Page() {
  return <ExplorePage locale="bn" search={{}} />;
}
