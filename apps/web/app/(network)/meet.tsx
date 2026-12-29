import { YouTubeVideo } from '@/components/market/YouTubeVideo';
import { copy, fill, type NetLocale, type Storefront } from '@/lib/network';

import styles from './network.module.css';

/** A creator's intro video under the top of their public page; nothing without one. */
export function Meet({ store, locale }: { store: Storefront; locale: NetLocale }) {
  if (!store.intro?.youtube_id) return null;
  const title = fill(copy[locale].meet, { name: store.display_name });
  return (
    <section className={styles.meet} data-testid="creator-intro">
      <h2>{title}</h2>
      <YouTubeVideo id={store.intro.youtube_id} title={title} locale={locale} />
    </section>
  );
}
