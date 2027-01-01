/** Importing this module adds the setup line's, Earnings' and withdrawals' words to the dictionary. */
import { registerStrings } from './i18n';
import { studioFinalBn, studioFinalEn } from './studio-final-strings';
import { withdrawBn, withdrawEn } from './withdraw-strings';

registerStrings(studioFinalEn, studioFinalBn);
registerStrings(withdrawEn, withdrawBn);
