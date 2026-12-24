'use client';

import { dateLine } from '@/lib/channel';
import type { HiringState } from '@/lib/hire-work';
import type { StringKey } from '@/lib/i18n';
import { useSession } from '@/lib/session';

/** Said before a brief goes out: this shop cannot hire for paid work yet, why, and from when it can. */
export function HiringNotice({ hiring }: { hiring: HiringState | null }) {
  const { t, locale } = useSession();
  if (!hiring?.problem) return null;
  return (
    <p className="notice notice--warn" data-testid="hiring-notice">
      <span>
        <strong>{t('hire.w.notYet')}</strong> {t(`hire.w.problem.${hiring.problem}` as StringKey)}{' '}
        {hiring.hire_from ? `${t('hire.w.notYetFrom', { date: dateLine(hiring.hire_from, locale) })} ` : ''}
        {t('hire.w.notYetCommission')}
      </span>
    </p>
  );
}
