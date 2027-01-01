/** Importing this module adds the seller's final words to the dictionary (see `seller-strings.ts`). */
import './seller-words-register';
import { registerStrings } from './i18n';
import { sellerBn, sellerEn } from './seller-strings';

registerStrings(sellerEn, sellerBn);
