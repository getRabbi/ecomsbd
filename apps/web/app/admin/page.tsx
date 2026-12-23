'use client';

import { useRouter } from 'next/navigation';
import { useEffect } from 'react';

import { useAdmin } from '@/components/admin/AdminConsole';

/** The panel's own address: a role that sees money starts at the payments, the others at support. */
export default function AdminHome() {
  const router = useRouter();
  const { can, href } = useAdmin();
  const first = href(can('admin.billing_read') ? '/payments' : '/support');
  useEffect(() => router.replace(first), [router, first]);
  return null;
}
