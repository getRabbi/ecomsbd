'use client';

import { TERM_FIELDS } from '@/lib/hire';
import type { StringKey } from '@/lib/i18n';
import { useSession } from '@/lib/session';

export interface TermsDraft {
  model: string;
  amounts: Record<string, string>;
}

/** V6: a price model and its taka amounts (bid sheet, counter, fixed price). */
export function TermsFields({
  models,
  value,
  onChange,
}: {
  models: string[];
  value: TermsDraft;
  onChange: (next: TermsDraft) => void;
}) {
  const { t } = useSession();
  const usable = models.filter((m) => m in TERM_FIELDS);
  return (
    <div className="grid2">
      <label className="field">
        <span className="field__label">{t('hire.rc.model')}</span>
        <select value={value.model} onChange={(e) => onChange({ model: e.target.value, amounts: {} })}>
          {usable.map((m) => (
            <option key={m} value={m}>
              {t(`hire.model.${m}` as StringKey)}
            </option>
          ))}
        </select>
      </label>
      {(TERM_FIELDS[value.model] ?? []).map((field) => (
        <label key={field} className="field">
          <span className="field__label">{t(`hire.term.${field}` as StringKey)}</span>
          <input
            inputMode="decimal"
            value={value.amounts[field] ?? ''}
            onChange={(e) => onChange({ ...value, amounts: { ...value.amounts, [field]: e.target.value } })}
          />
        </label>
      ))}
    </div>
  );
}
