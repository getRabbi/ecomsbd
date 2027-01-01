/** Bangla digits for a number already written out: "12.5%" becomes "১২.৫%". */
export function toBnDigits(text: string): string {
  return text.replace(/[0-9]/g, (d) => '০১২৩৪৫৬৭৮৯'[Number(d)] ?? d);
}

/** A count or a written-out number in the digits of the page's language. */
export function inDigits(value: string | number, locale: string): string {
  return locale === 'bn' ? toBnDigits(String(value)) : String(value);
}

/** The other way: what a person typed in Bangla digits, in plain ones. */
export function plainDigits(text: string): string {
  return text.replace(/[০-৯]/g, (d) => String('০১২৩৪৫৬৭৮৯'.indexOf(d)));
}
