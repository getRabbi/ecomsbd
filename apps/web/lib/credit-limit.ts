/** A 402 about SMS or calls: the Workstation page says what is left and sells packs. */
export function creditLimit(details: Record<string, unknown> | null | undefined): boolean {
  return details?.entitlement === 'sms_segments_monthly' || details?.entitlement === 'voice_calls_monthly';
}

export const creditCopy = { en: 'See what is left', bn: 'কত বাকি দেখুন' };
