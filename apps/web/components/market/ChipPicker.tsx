'use client';

/** Pick several from a list (niches, districts): onboarding and the profile page share it. */
export function ChipPicker({
  legend,
  options,
  picked,
  onChange,
}: {
  legend: string;
  options: readonly { value: string; label: string }[];
  picked: readonly string[];
  onChange: (next: string[]) => void;
}) {
  return (
    <fieldset style={{ border: 0, margin: 0, padding: 0, minWidth: 0, display: 'flex', flexWrap: 'wrap', gap: 8 }}>
      <legend style={{ marginBottom: 8 }}>{legend}</legend>
      {options.map(({ value, label }) => {
        const on = picked.includes(value);
        return (
          <button
            key={value}
            type="button"
            className={`btn btn--sm${on ? ' btn--primary' : ''}`}
            aria-pressed={on}
            onClick={() => onChange(on ? picked.filter((item) => item !== value) : [...picked, value])}
          >
            {label}
          </button>
        );
      })}
    </fieldset>
  );
}
