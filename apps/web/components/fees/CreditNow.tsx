'use client';

import { count, feesCopy, fillFee, taka, type Credit } from '@/lib/fees';
import { formatDate } from '@/lib/money';
import { useSession } from '@/lib/session';
import { parseSiteConfig } from '@/lib/site-config';
import { useApi } from '@/lib/useApi';

/** Days before a change that costs more may start (the Pricing Book's notice rule). */
const NOTICE_DAYS = 7;

/** SMS and calls this month: used, left, each pack with its last day, and the bonus rule. */
export function CreditNow({ credit }: { credit: Credit[] }) {
  const { locale } = useSession();
  const c = feesCopy[locale];
  const site = useApi<unknown>('/public/site-config');
  const pricing = site.data ? parseSiteConfig(site.data).pricing : null;
  const n = (value: number) => count(value, locale);
  const metered = credit.some((row) => row.metered);
  return (
    <>
      <div className="statgrid" data-testid="credit">
        {credit.map((row) => (
          <div className="stat" key={row.kind} style={{ alignContent: 'start' }}>
            <span className="card__hint">{row.kind === 'SMS' ? c.sms : c.calls}</span>
            <span>
              <span className="stat__value">{n(row.used)}</span> {c.used}
            </span>
            {row.metered && row.included !== null ? (
              <>
                <span className="meter" aria-hidden="true">
                  <span className="meter__fill" style={{ width: `${Math.min(100, (100 * row.used) / Math.max(1, row.included))}%` }} />
                </span>
                <span className="card__hint">{fillFee(c.leftOf, { left: n(row.remaining ?? 0), all: n(row.included) })}</span>
              </>
            ) : null}
            {row.extra_remaining > 0 ? <strong>{fillFee(c.extra, { n: n(row.extra_remaining) })}</strong> : null}
            {row.packs.map((pack, index) => (
              <span className="card__hint" key={index}>
                {c.source[pack.source] ?? ''}: {fillFee(c.expires, { left: n(pack.remaining), all: n(pack.units), date: formatDate(pack.expires_at, { locale }) })}
              </span>
            ))}
          </div>
        ))}
      </div>
      {metered ? null : <p>{c.freeNow}</p>}
      {pricing && !metered ? (
        <p className="card__hint">
          {fillFee(c.later, { days: n(NOTICE_DAYS), sms: n(pricing.benefits.sms_segments), calls: n(pricing.benefits.auto_calls) })}
        </p>
      ) : null}
      {pricing && metered ? (
        <>
          <h3 className="card__title" style={{ marginTop: 14 }}>{c.bonusTitle}</h3>
          <p className="card__hint">
            {fillFee(c.bonus, {
              amount: taka(100_000, locale),
              sms: n(pricing.ad_bonus.sms_per_1000),
              calls: n(pricing.ad_bonus.calls_per_1000),
              smsCap: n(pricing.ad_bonus.sms_cap),
              callsCap: n(pricing.ad_bonus.calls_cap),
            })}
          </p>
        </>
      ) : null}
    </>
  );
}
