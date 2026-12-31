'use client';

import { use } from 'react';

import { JobPage } from '@/components/seller/work/JobPage';
import { useShellParam } from '@/lib/use-shell-param';

/** Seller app final: one paid job of the shop. */
export default function HirePage({ params }: { params: Promise<{ id: string }> }) {
  const id = useShellParam(use(params).id, '/creators/hires');
  return id ? <JobPage key={id} id={id} /> : null;
}
