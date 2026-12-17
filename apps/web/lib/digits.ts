/** Bangla digits for a number already written out: "12.5%" becomes "১২.৫%". */
export function toBnDigits(text: string): string {
  return text.replace(/[0-9]/g, (d) => '০১২৩৪৫৬৭৮৯'[Number(d)] ?? d);
}
