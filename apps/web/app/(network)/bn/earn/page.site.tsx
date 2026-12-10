// WP "Static public site": this path in the static export (`SITE_BUILD=static`, `*.site.tsx`).
import { EarnPage } from '@/components/site/RolePages';

export { metadata } from './page';

/** A creator's invite (`?ref=`) is read in the browser (`EarnRef` in `components/site/live.tsx`). */
export default function Page() {
  return <EarnPage locale="bn" refCode={null} />;
}
