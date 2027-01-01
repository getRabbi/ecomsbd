/**
 * Staff words for creators' withdrawals that a person sends. No value imports, so `npm test`
 * can load it.
 */

/** `GET /admin/withdrawals`: the number is masked; the full one is a call of its own. */
export interface StaffWithdrawal {
  id: string;
  tenant_id: string;
  name: string | null;
  handle: string | null;
  status: 'REQUESTED' | 'PROCESSING' | 'SUCCEEDED' | 'FAILED';
  amount_paisa: number;
  fee_paisa: number;
  send_paisa: number;
  method: 'BKASH' | 'NAGAD' | 'BANK' | null;
  destination: string | null;
  name_check: 'MATCH' | 'DIFFERENT' | 'NOT_SAVED';
  sent_before: number;
  method_changed_at: string | null;
  created_at: string;
  completed_at: string | null;
  reference: string | null;
  note: string | null;
}

export interface WithdrawalDesk {
  /** The rail that a person works is the one in use. */
  open: boolean;
  paused: boolean;
  /** The person who asks may send. A shared key only looks. */
  can_send: boolean;
  waiting: number;
  oldest_at: string | null;
  to_send_paisa: number;
  owed_paisa: number;
  partner: { amount_paisa: number; at: string; by: string; covers: boolean } | null;
}

export type Check = { tone: 'good' | 'warn' | 'neutral'; text: string };

/** What to look at before the money goes out. */
export function checksOf(row: Pick<StaffWithdrawal, 'name_check' | 'sent_before' | 'method_changed_at' | 'method'>): Check[] {
  const name: Check =
    row.name_check === 'MATCH'
      ? { tone: 'good', text: 'Name matches' }
      : row.name_check === 'DIFFERENT'
        ? { tone: 'warn', text: 'Name is different' }
        : { tone: 'neutral', text: 'No name saved' };
  const checks: Check[] = [name, { tone: 'neutral', text: row.sent_before === 0 ? 'First withdrawal' : `${row.sent_before} sent before` }];
  if (row.method_changed_at) checks.push({ tone: 'warn', text: 'Number changed lately' });
  return checks;
}

/** The full number as the panel shows it; for a bank, all that a transfer needs. */
export function fullNumber(method: Record<string, string>): string {
  return [method.number ?? method.account_number, method.account_name, method.bank_name, method.branch].filter(Boolean).join(', ');
}
