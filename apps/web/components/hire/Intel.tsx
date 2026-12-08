'use client';

import { Row } from '@/components/ui';
import { count } from '@/lib/channel';
import { exposurePercent, predictionBar, type PredictionView } from '@/lib/hire-intel';
import { useSession } from '@/lib/session';

/** V6 Phase H5 on the web: predictions, advice, Value Score, team and recommendations. */

export function PredictionLine({ prediction }: { prediction: PredictionView }) {
  const { t, locale } = useSession();
  const bar = predictionBar(prediction);
  const share = exposurePercent(prediction);
  return (
    <div>
      <Row
        label={t('hire.i.views')}
        value={`${count(prediction.median, locale)} · ${t('hire.i.range', {
          low: count(prediction.p10, locale),
          high: count(prediction.p90, locale),
        })}`}
      />
      <div className="range" role="img" aria-label={t('hire.i.range', {
        low: count(prediction.p10, locale),
        high: count(prediction.p90, locale),
      })}>
        <span className="range__core" style={{ left: `${bar.p25}%`, width: `${Math.max(1, bar.median - bar.p25)}%` }} />
        <span className="range__mid" style={{ left: `calc(${bar.median}% - 1px)` }} />
      </div>
      <p className="muted">
        {t('hire.i.basis', { n: prediction.videos })}
        {share !== null ? ` · ${t('hire.i.exposure', { pct: share })}` : ''}
        {prediction.learned ? ` · ${t('hire.i.learned')}` : ''}
      </p>
    </div>
  );
}
