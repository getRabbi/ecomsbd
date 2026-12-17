/**
 * Q-1 item 4: importing this module (for its side effect) adds the Network
 * screens' strings to the dictionary. Imported by each component that uses them,
 * so the strings are there before it renders and stay out of other pages' bundles.
 */
import { registerStrings } from './i18n';
import { networkScreenBn, networkScreenEn } from './network-screen-strings';

registerStrings(networkScreenEn, networkScreenBn);
