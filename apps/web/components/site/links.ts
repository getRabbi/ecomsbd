import { signupHref, type SiteLang } from '@/lib/site-config';

/** Where each role lands after sign-up: Seller Home, or the creator Studio. */
export const sellerSignup = (lang: SiteLang) => signupHref('seller', lang, '/home');
export const creatorSignup = (lang: SiteLang) => signupHref('creator', lang, '/studio');
