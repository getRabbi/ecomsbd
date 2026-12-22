'use client';

import { useKit } from './runtime';

/** P6: an on/off setting. Lite: a CSS switch (role="switch"); full: the kit's Switch. */
export function Switch({ checked, onChange, label, description, disabled, testId }: { checked: boolean; onChange: (checked: boolean) => void; label: string; description?: string; disabled?: boolean; testId?: string }) {
  const kit = useKit();
  if (kit) {
    return (
      <div className="switchkit" data-glass-host="" data-testid={testId}>
        <kit.Switch labelSide="left" checked={checked} onChange={onChange} label={label} description={description} disabled={disabled} />
      </div>
    );
  }
  return (
    <label className="switchrow" data-testid={testId}>
      <span className="switchrow__text">
        <strong>{label}</strong>
        {description ? <span className="card__hint">{description}</span> : null}
      </span>
      <button type="button" role="switch" aria-checked={checked} className="switch" disabled={disabled} onClick={() => onChange(!checked)}>
        <span className="switch__knob" />
      </button>
    </label>
  );
}
