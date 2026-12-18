'use client';

import Link from 'next/link';

import { Card } from '@/components/ui';
import { formatPaisa } from '@/lib/money';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

interface Today {
  orders_today: number;
  delivered_today: number;
  cod_outstanding_paisa: number;
}

/**
 * D2: the only Workstation part on the Network's Home, "Today in your Workstation",
 * shown only when the shop uses the Workstation (`/me.workstation_used`). It reads
 * `/analytics/today` (money permission); everything else stays in the Workstation.
 */
export function WorkstationStrip() {
  const { t, locale } = useSession();
  const { me, can } = useShop();
  const show = me?.workstation_used === true && can('money.view');
  const today = useApi<Today>(show ? '/analytics/today' : null);
  if (!show || !today.data) return null;
  const d = today.data;
  return (
    <Card
      title={t('ws.todayTitle')}
      actions={
        <Link href="/dashboard" className="btn btn--sm" data-testid="ws-strip-open">
          {t('ws.open')}
        </Link>
      }
    >
      <div className="minitiles" data-testid="ws-strip">
        <div className="mini">
          <span className="tile__label">{t('ws.ordersToday')}</span>
          <span className="mini__value">{d.orders_today.toLocaleString(locale === 'bn' ? 'bn-BD' : 'en-US')}</span>
        </div>
        <div className="mini">
          <span className="tile__label">{t('ws.deliveredToday')}</span>
          <span className="mini__value">{d.delivered_today.toLocaleString(locale === 'bn' ? 'bn-BD' : 'en-US')}</span>
        </div>
        <div className="mini">
          <span className="tile__label">{t('ws.codOutstanding')}</span>
          <span className="mini__value">{formatPaisa(d.cod_outstanding_paisa, { locale })}</span>
        </div>
      </div>
    </Card>
  );
}
