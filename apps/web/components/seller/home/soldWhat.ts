import type { SellerHomeAnswer } from '@/lib/seller-home';
import { categoryText } from '@/lib/words';

/** What the shown creators sell, said only when it is true of every one of them. */
export function soldWhat({ category, creators }: Pick<SellerHomeAnswer, 'category' | 'creators'>, locale: string): string | null {
  if (!category || !creators.length || !creators.every((card) => card.niches.includes(category))) return null;
  const words = categoryText(category, locale);
  return locale === 'bn' ? words : words.charAt(0).toLowerCase() + words.slice(1);
}
