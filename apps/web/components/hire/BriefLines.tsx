'use client';

import type { BriefText } from '@/lib/hire-work';
import { useSession } from '@/lib/session';

/** What the shop asked for: on a brief before the bid, and on the hire for both sides. */
export function BriefLines({ brief }: { brief: BriefText }) {
  const { t } = useSession();
  const lists = [
    ['hire.w.briefDo', brief.dos],
    ['hire.w.briefDont', brief.donts],
  ] as const;
  return (
    <div className="stack breakall" data-testid="hire-brief">
      {brief.lines.map((line, index) => (
        <p key={index}>{line}</p>
      ))}
      {lists.map(([label, items]) =>
        items.length ? (
          <div key={label}>
            <strong>{t(label)}</strong>
            <ul>
              {items.map((item, index) => (
                <li key={index}>{item}</li>
              ))}
            </ul>
          </div>
        ) : null,
      )}
      {brief.references.length ? (
        <div>
          <strong>{t('hire.w.briefRefs')}</strong>
          <ul>
            {brief.references.map((url) => (
              <li key={url}>
                <a href={url} target="_blank" rel="noreferrer">{url}</a>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}
