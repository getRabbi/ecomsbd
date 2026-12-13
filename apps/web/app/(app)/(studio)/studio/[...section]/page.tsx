'use client';

import { use } from 'react';

import { StudioPlaceholder } from '@/components/market/StudioPlaceholder';

export default function StudioSectionPage({ params }: { params: Promise<{ section: string[] }> }) {
  const { section } = use(params);
  return <StudioPlaceholder section={section} />;
}
