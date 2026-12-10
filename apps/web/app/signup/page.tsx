import { redirect } from 'next/navigation';

import { signupRedirect } from '@/lib/signup';

/**
 * WP-S4: `app.ecomsbd.com/signup?as=seller|creator&next=…`, the public site's
 * sign-up link. The form itself stays on `/sign-in` (the address Supabase
 * allows for email confirmation), opened in sign-up mode with the role picked.
 */
export default async function SignupPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  redirect(signupRedirect(await searchParams));
}
