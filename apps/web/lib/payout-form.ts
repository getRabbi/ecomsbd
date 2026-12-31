/**
 * The payout method's form, apart from React so that it can be tested: what a number looks
 * like, what is still missing, and whether two names are the same person's. The rules are the
 * API's own (`backend/app/creators/receive.py`), so nothing is refused after Save that was
 * fine in the form.
 */
import { plainDigits } from './digits.ts';

export type PayKind = 'BKASH' | 'NAGAD' | 'BANK';
export const PAY_KINDS: PayKind[] = ['BKASH', 'NAGAD', 'BANK'];

export interface PayForm {
  kind: PayKind;
  number: string;
  account_name: string;
  bank_name: string;
  branch: string;
  account_number: string;
}

export type PayField = 'number' | 'account_name' | 'bank_name' | 'account_number';

export const EMPTY_PAY: PayForm = { kind: 'BKASH', number: '', account_name: '', bank_name: '', branch: '', account_number: '' };

/** A Bangladeshi mobile number as 01XXXXXXXXX, however it was typed; `null` when it is none. */
export function mobileOf(text: string): string | null {
  const digits = plainDigits(text).replace(/[\s().-]/g, '').replace(/^(\+?88)(?=01)/, '');
  return /^01[3-9]\d{8}$/.test(digits) ? digits : null;
}

/** A bank account's number: 6 to 20 digits, spaces and dashes do not count. */
export function accountOf(text: string): string | null {
  const digits = plainDigits(text).replace(/[\s-]/g, '');
  return /^\d{6,20}$/.test(digits) ? digits : null;
}

/** The fields that are not right yet, in the order they stand on the page. */
export function payProblems(form: PayForm): PayField[] {
  const named = form.account_name.trim() !== '';
  if (form.kind !== 'BANK') return [...(mobileOf(form.number) ? [] : (['number'] as const)), ...(named ? [] : (['account_name'] as const))];
  return [
    ...(form.bank_name.trim() ? [] : (['bank_name'] as const)),
    ...(accountOf(form.account_number) ? [] : (['account_number'] as const)),
    ...(named ? [] : (['account_name'] as const)),
  ];
}

/** What is sent: only the fields of the chosen kind, numbers in plain digits. */
export function payBody(form: PayForm): Record<string, string | null> {
  const account_name = form.account_name.trim();
  if (form.kind !== 'BANK') return { kind: form.kind, number: mobileOf(form.number), account_name };
  return { kind: 'BANK', bank_name: form.bank_name.trim(), branch: form.branch.trim() || null, account_name, account_number: accountOf(form.account_number) };
}

/** Two names of one person: capitals, spaces and dots do not count (`same_name` in the API). */
export function sameName(one: string, other: string): boolean {
  const plain = (name: string) => name.normalize('NFKC').toLowerCase().replace(/[\s.]/g, '');
  return plain(one) !== '' && plain(one) === plain(other);
}
