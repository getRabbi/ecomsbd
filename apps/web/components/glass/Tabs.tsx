'use client';

import { useMediaQuery } from '@/lib/prefs';

import { useKit } from './runtime';

export type TabOption<T extends string> = { value: T; label: string };

/**
 * P6: a choice of 5 options or fewer. Lite: the segmented control (same box);
 * full: the kit's GlassTabs (the selection travels as a lens).
 */
export function Tabs<T extends string>({ options, value, onChange, label, testId }: { options: readonly TabOption<T>[]; value: T; onChange: (value: T) => void; label: string; testId?: string }) {
  const kit = useKit();
  // S2: on a phone the segmented control (44 px targets); the kit's lens on wider screens.
  const phone = useMediaQuery('(max-width: 899px)');
  if (kit && !phone) {
    return (
      <div data-glass-host="" data-testid={testId}>
        <kit.GlassTabs options={options} value={value} onValueChange={onChange} size="md" aria-label={label} />
      </div>
    );
  }
  return (
    <div className="segmented" role="tablist" aria-label={label} data-testid={testId}>
      {options.map((option) => (
        <button key={option.value} type="button" role="tab" aria-selected={option.value === value} onClick={() => onChange(option.value)}>
          {option.label}
        </button>
      ))}
    </div>
  );
}
