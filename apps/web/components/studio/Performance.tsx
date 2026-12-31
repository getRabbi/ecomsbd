'use client';

import { useState } from 'react';

import { ErrorState } from '@/components/ui';
import { changeOf, RANGES, splitOf, type EarnRange, type EarningsSeries } from '@/lib/earnings-chart';
import { SHOWN, useApi } from '@/lib/useApi';

import { EarningsChart, EarningsTable, type ChartView } from './EarningsChart';
import { Holding, Nothing, Panel, Switch, Thumb, useSums, useTitle } from './parts';

/** The period moves the chart, the split and the best links together (D17). */
export function Performance({ range, onRange, onLinks }: { range: EarnRange; onRange: (range: EarnRange) => void; onLinks: () => void }) {
  const { t } = useSums();
  const answer = useApi<EarningsSeries>('/market/earnings/series', { range }, SHOWN);
  const [view, setView] = useState<ChartView>('total');
  // The last answer stays while the next period is on its way, so the page does not jump.
  const series = answer.data;
  return (
    <section className="sf-block" data-testid="performance">
      <div className="sf-head">
        <h2 className="sf-title">{t('se.performance')}</h2>
        <Switch label={t('se.period')} options={RANGES.map((value) => ({ value, label: t(`se.range.${value}`) }))} value={range} onChange={onRange} testId="earn-period" />
      </div>
      {answer.error && !series ? <ErrorState error={answer.error} onRetry={answer.reload} /> : null}
      {!series && !answer.error ? (
        <div className="sf-pair sf-pair--chart">
          <Holding height={440} />
          <Holding height={440} />
        </div>
      ) : null}
      {series ? (
        <div className="sf-pair sf-pair--chart" data-busy={series.range !== range || undefined}>
          <Earned series={series} view={view} onView={setView} />
          <Sources series={series} onLinks={onLinks} />
        </div>
      ) : null}
    </section>
  );
}

function Earned({ series, view, onView }: { series: EarningsSeries; view: ChartView; onView: (view: ChartView) => void }) {
  const { t, money, num, monthYear } = useSums();
  const { totals, previous } = series;
  const title = series.range === 'all' ? (series.from ? t('se.earned.all', { month: monthYear(series.from) }) : t('se.earned.allPlain')) : t(`se.earned.${series.range}`);
  const change = changeOf(series);
  const empty = !series.points.length || series.points.every((point) => !point.campaign_paisa && !point.commission_paisa);
  const label = t('se.chartAria', { title, total: money(totals.total_paisa), campaigns: money(totals.campaign_paisa), commission: money(totals.commission_paisa) });
  return (
    <Panel className="sf-earned">
      <div className="sf-head sf-head--top">
        <div>
          <h3 className="sf-soft">{title}</h3>
          <b className="sf-big">{money(totals.total_paisa)}</b>
          {previous && !(change === null && empty) ? (
            <p className="sf-soft">
              {change === null ? null : (
                <b data-change={change > 0 ? 'up' : change < 0 ? 'down' : undefined}>{`${change > 0 ? '+' : change < 0 ? '−' : ''}${num(Math.abs(change))}%`} </b>
              )}
              {t('se.versus', { amount: money(previous.totals.total_paisa) })}
            </p>
          ) : null}
        </div>
        {empty ? null : (
          <Switch
            label={t('se.view')}
            options={[
              { value: 'total', label: t('se.view.total') },
              { value: 'bars', label: t(`se.view.${series.bucket}`) },
              { value: 'table', label: t('se.view.table') },
            ]}
            value={view}
            onChange={onView}
            testId="earn-view"
          />
        )}
      </div>
      {empty ? (
        <Nothing title={t('se.chartNone')} hint={t('se.chartNoneHint')} />
      ) : view === 'table' ? (
        <EarningsTable series={series} label={title} />
      ) : (
        <>
          <div className="sf-legend" aria-hidden="true">
            {view === 'total' ? (
              <>
                <span>
                  <i className="sf-key" />
                  {t('se.thisPeriod')}
                </span>
                {previous && previous.points.length > 1 ? (
                  <span>
                    <i className="sf-key sf-key--before" />
                    {t('se.before')}
                  </span>
                ) : null}
              </>
            ) : (
              <>
                <span>
                  <i className="sf-dot" />
                  {t('se.campaigns')}
                </span>
                <span>
                  <i className="sf-dot sf-dot--teal" />
                  {t('se.commission')}
                </span>
              </>
            )}
          </div>
          <EarningsChart key={`${series.range}-${view}`} series={series} view={view} label={label} />
        </>
      )}
    </Panel>
  );
}

function Sources({ series, onLinks }: { series: EarningsSeries; onLinks: () => void }) {
  const { t, money, num } = useSums();
  const titleOf = useTitle();
  const split = splitOf(series.totals);
  const most = Math.max(1, ...series.top_links.map((row) => row.earned_paisa));
  return (
    <Panel title={t('se.from')} testId="earn-sources">
      <div className="sf-split" aria-hidden="true">
        {split?.campaign ? <span style={{ flexGrow: split.campaign }} /> : null}
        {split?.commission ? <span data-teal="" style={{ flexGrow: split.commission }} /> : null}
      </div>
      <dl className="sf-splitwords">
        <div>
          <dt>
            <i className="sf-dot" aria-hidden="true" />
            {t('se.campaigns')} {split ? `${num(split.campaign)}%` : ''}
          </dt>
          <dd>{money(series.totals.campaign_paisa)}</dd>
        </div>
        <div>
          <dt>
            <i className="sf-dot sf-dot--teal" aria-hidden="true" />
            {t('se.commission')} {split ? `${num(split.commission)}%` : ''}
          </dt>
          <dd>{money(series.totals.commission_paisa)}</dd>
        </div>
      </dl>
      <h3>{t('se.best')}</h3>
      {series.top_links.length ? (
        <ul className="sf-best">
          {series.top_links.map((row) => (
            <li key={row.contract_id}>
              <Thumb url={row.image_url} name={titleOf(row)} size={32} />
              <span className="sf-grow">
                <b>{titleOf(row)}</b>
                <span className="sf-soft">{t('se.delivered', { n: row.delivered })}</span>
              </span>
              <b>{money(row.earned_paisa)}</b>
              <span className="sf-bar" aria-hidden="true">
                <span style={{ width: `${Math.max(2, Math.round((row.earned_paisa / most) * 100))}%` }} />
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="sf-soft">{t('se.bestNone')}</p>
      )}
      <button type="button" className="sf-link" onClick={onLinks}>
        {t('se.everyLink')}
      </button>
    </Panel>
  );
}
