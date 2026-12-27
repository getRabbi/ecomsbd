'use client';

// Q-1 item 4: this screen's strings load with it.
import '@/lib/network-screen-register';
import Link from 'next/link';

import type { Page } from '@/lib/api';
import { featureOpen } from '@/lib/features';
import { activityItems, hrefFor, type AppNotification } from '@/lib/notifications';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

/** What Studio Home had before Marketplace V2 and keeps at its end; the rest is `market-v2/StudioHome`. */

/** "On your deals right now" from the creator's market notifications. */
export function StudioActivity() {
  const { t, locale } = useSession();
  const list = useApi<Page<AppNotification>>('/notifications', { limit: 8, category: 'MARKET', lang: locale });
  const items = activityItems(list.data?.items);
  return (
    <section className="card card__body homeblock" data-testid="studio-activity">
      <h2 className="card__title">{t('sh.activityTitle')}</h2>
      {list.data && !items.length ? <p className="card__hint">{t('st.activityEmpty')}</p> : null}
      <ul className="linklist">
        {items.map((item) => {
          const href = hrefFor(item, 'studio');
          return (
            <li key={item.id} className="homestep homestep--row">
              <span className="homestep__text">
                <strong>{item.title}</strong>
                <span className="table__sub">{item.body}</span>
              </span>
              {href ? (
                <Link href={href} className="btn btn--sm btn--ghost">
                  {t('acct.open')}
                </Link>
              ) : null}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** Paid briefs while campaigns are early access: "Make my rate card" meanwhile. */
export function PaidBriefsCard() {
  const { t } = useSession();
  const { me } = useShop();
  if (featureOpen(me, 'campaigns')) return null;
  return (
    <section className="card card__body homeblock" data-testid="studio-briefs-early">
      <div className="homeblock__head">
        <h2 className="card__title">{t('st.briefsTitle')}</h2>
        <span className="statuschip statuschip--soon">{t('ea.state.early')}</span>
      </div>
      <p className="card__hint">{t('ea.c.promise')}</p>
      <div>
        <Link href="/studio/rate-card" className="btn btn--sm btn--primary">
          {t('st.rateCard')}
        </Link>
      </div>
    </section>
  );
}
