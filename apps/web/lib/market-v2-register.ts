/**
 * Marketplace V2: importing this module adds the `mv.*` strings to the dictionary, as
 * `network-screen-register.ts` does for the Network screens. Every file that uses one of
 * those keys imports it, so they load with these components and with nothing else.
 */
import { registerStrings } from './i18n';
import { marketV2Bn, marketV2En } from './market-v2-strings';

registerStrings(marketV2En, marketV2Bn);
