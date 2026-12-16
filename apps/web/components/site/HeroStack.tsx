import { money } from '@/lib/network';
import { siteCopy, type SiteLocale } from '@/lib/site-copy';

import { HeroStackCards } from './HeroStackCards';

/**
 * Speed run 2 (HomeDesktop.dc.html): the homepage hero's card stack, in place of
 * the phone illustration. A seller sees creators matched to a product and a
 * delivered order; a creator sees a deal card and their link's week. The role
 * switch shows one (`forSeller` / `forCreator`, set before first paint).
 *
 * Decorative and `aria-hidden`, no image. Hidden below 561 px (the phone hero has
 * no illustration); the cards are drawn in the browser on wider screens only
 * (`HeroStackCards`), so phones get just the copy in the page data. Role names,
 * not people or shops, so it carries no sample-data label (the same rule as
 * `HeroObject`).
 */

const EARN_PAISA = 26_500;
const PAY_PAISA = 18_000;
const BKASH_PAISA = 238_500;

export function HeroStack({ locale }: { locale: SiteLocale }) {
  const amounts = {
    pay: money(PAY_PAISA, locale),
    earn: money(EARN_PAISA, locale),
    bkash: money(BKASH_PAISA, locale),
  };
  return <HeroStackCards t={siteCopy[locale].hero.stack} amounts={amounts} />;
}
