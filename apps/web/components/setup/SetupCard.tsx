'use client';

import Link from 'next/link';

import { Card } from '@/components/ui';
import type { CreatorProfileView } from '@/lib/market';
import { setupStep } from '@/lib/setup';

import { useSetupWords } from './parts';

/** On the Studio's home until the four steps are done: where somebody stopped, and back in. */
export function SetupCard({ next }: { next: CreatorProfileView['next_step'] }) {
  const { t, digits, fill } = useSetupWords();
  return (
    <Card title={t.resume.title}>
      <div className="form" data-testid="studio-onboarding">
        <p className="card__hint">{fill(t.resume.line, { n: digits((setupStep(next) ?? 3) + 1) })}</p>
        <div>
          <Link href="/studio/setup" className="btn btn--primary">
            {t.resume.go}
          </Link>
        </div>
      </div>
    </Card>
  );
}
