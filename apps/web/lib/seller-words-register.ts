/** Importing this module adds a shop's own words for shared sentences (see `seller-words.ts`). */
import { registerShopWords } from './i18n';
import { sellerWordsBn, sellerWordsEn } from './seller-words';

registerShopWords(sellerWordsEn, sellerWordsBn);
