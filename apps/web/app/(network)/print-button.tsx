'use client';

/** The browser's own print dialog: "Save as PDF" is the media kit's PDF. */
export function PrintButton({ label }: { label: string }) {
  return (
    <button type="button" onClick={() => window.print()}>
      {label}
    </button>
  );
}
