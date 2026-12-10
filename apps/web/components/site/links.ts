import { signupHref } from '@/lib/site-config';

/** Where each role lands after sign-up: Seller Home, or the creator Studio. */
export const SELLER_SIGNUP = signupHref('seller', '/home');
export const CREATOR_SIGNUP = signupHref('creator', '/studio');
