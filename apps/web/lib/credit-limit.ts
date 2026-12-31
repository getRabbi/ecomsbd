/** A 402 about SMS or calls: the Workstation page says what is left and sells packs. */
export function creditLimit(details: Record<string, unknown> | null | undefined): boolean {
  // Plans (Q3): every SMS / call limit error carries `top_up: true` and the packs on sale.
  return details?.top_up === true || details?.entitlement === 'sms_segments_monthly' || details?.entitlement === 'voice_calls_monthly';
}

export const creditCopy = { en: 'Top up', bn: 'টপ আপ' };

/** Where a limit error's button goes: the pack list on the workstation page. */
export const CREDIT_HREF = '/creators/plan#top-up';
