import { DealVideo } from '@/components/market/DealVideo';
import { copy, fill, type NetLocale, type Storefront } from '@/lib/network';

import styles from './network.module.css';

/** A creator's intro video under the top of their public page; nothing without one. */
export function Meet({ store, locale }: { store: Storefront; locale: NetLocale }) {
  if (!store.intro) return null;
  const title = fill(copy[locale].meet, { name: store.display_name });
  return (
    <section className={styles.meet}>
      <h2>{title}</h2>
      <DealVideo src={store.intro.url} poster={store.avatar_urls[0]} className={styles.meetVideo} label={title} testId="creator-intro" />
    </section>
  );
}
