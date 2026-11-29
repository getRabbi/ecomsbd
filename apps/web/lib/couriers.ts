/**
 * Courier names as a seller knows them.
 *
 * Names stay English in both languages, as they do on mobile. One this build
 * has not met falls through to its own identifier rather than being hidden: an
 * unknown courier on a parcel is something support needs to see.
 */
export const LIVE_COURIERS = ['steadfast', 'pathao', 'redx'] as const;

export function courierName(provider: string | null | undefined, manualLabel = 'Manual'): string {
  switch (provider) {
    case 'steadfast':
      return 'Steadfast';
    case 'pathao':
      return 'Pathao';
    case 'redx':
      return 'RedX';
    case 'carrybee':
      return 'Carrybee';
    case 'manual':
      return manualLabel;
    case null:
    case undefined:
    case '':
      return '—';
    default:
      return provider;
  }
}

/**
 * Couriers a shop can pick as its default: the three long-standing ones, any
 * other courier the server reports switched on for this shop (V4 WP7.2:
 * Carrybee behind `carrybee_enabled`), and the saved value even when it is no
 * longer offered, so a saved choice is always shown rather than lost.
 */
export function defaultCourierOptions(
  providers: readonly Pick<ProviderInfo, 'provider' | 'enabled' | 'connect_form'>[] | null | undefined,
  current: string | null | undefined,
): string[] {
  const options: string[] = [...LIVE_COURIERS];
  for (const row of providers ?? []) {
    if (row.enabled && row.connect_form && row.provider !== 'manual' && !options.includes(row.provider)) {
      options.push(row.provider);
    }
  }
  if (current && !options.includes(current)) options.push(current);
  return options;
}

/**
 * Couriers a workflow's BOOK_COURIER step can name: the shop's connected ones
 * (Carrybee among them once connected), else the long-standing three, plus the
 * step's saved value so it is never silently swapped.
 */
export function bookingCouriers(connected: readonly string[] | null | undefined, current: string): string[] {
  const live = (connected ?? []).filter((c) => c !== 'manual');
  const options = live.length ? [...live] : [...LIVE_COURIERS];
  if (current && !options.includes(current)) options.push(current);
  return options;
}

/** A field on a provider's connect form, exactly as `GET /couriers/providers` declares it. */
export interface ConnectField {
  name: string;
  label_en: string;
  label_bn: string;
  secret: boolean;
  required: boolean;
  help_en: string | null;
  help_bn: string | null;
  input_type: string;
}

export interface ConnectForm {
  provider: string;
  display_name: string;
  fields: ConnectField[];
  supports_sandbox: boolean;
  requires_store: boolean;
  supports_store: boolean;
  requires_delivery_area: boolean;
  uses_webhook: boolean;
  webhook_secret_generated: boolean;
  supports_delivery_type: boolean;
  webhook_help_en: string | null;
  webhook_help_bn: string | null;
}

export interface ProviderInfo {
  provider: string;
  display_name: string;
  capabilities: Record<string, string>;
  enabled: boolean;
  fully_unverified: boolean;
  manual_fallback: string | null;
  verified_at: string | null;
  unknowns?: Record<string, string>;
  connect_form: ConnectForm | null;
}

export interface CourierAccount {
  id: string;
  provider: string;
  label: string | null;
  status: string;
  connected: boolean;
  needs_reconnect: boolean;
  /** `****abcd`. The only credential-derived value any client ever receives. */
  masked_identifier: string | null;
  last_verified_at: string | null;
  last_validation_result: string | null;
  last_validation_message: string | null;
  capabilities: Record<string, string>;
  reported_balance_paisa: number | null;
  reported_balance_at: string | null;
  config: Record<string, unknown>;
  webhook_configured: boolean;
  /**
   * Why a connected account still cannot book. `CREATE_NOT_PERMITTED`: the
   * courier accepts the saved key but refuses to create parcels (credentials
   * stay saved; this is not "reconnect"). Absent on older API builds.
   */
  status_reason?: string | null;
  status_reason_since?: string | null;
  /** False until the seller presses Check again (or reconnects) after the latest refusal. */
  book_again_allowed?: boolean;
  status_reason_message?: string | null;
  status_reason_message_bn?: string | null;
  /** One line on where that courier keeps the API setting in its own panel. */
  panel_hint?: string | null;
  panel_hint_bn?: string | null;
}

export const CREATE_NOT_PERMITTED = 'CREATE_NOT_PERMITTED';

/** Whether the courier refuses creates for this account although its key reads. */
export function createNotPermitted(account: CourierAccount | undefined | null): boolean {
  return account?.status_reason === CREATE_NOT_PERMITTED;
}

/** The account's reason copy and panel line, in the seller's language. */
export function accountReasonCopy(account: CourierAccount, locale: 'en' | 'bn'): { message: string; hint: string } {
  const bn = locale === 'bn';
  return {
    message: (bn ? account.status_reason_message_bn : null) ?? account.status_reason_message ?? '',
    hint: (bn ? account.panel_hint_bn : null) ?? account.panel_hint ?? '',
  };
}

/**
 * Booking codes whose fix is on the Couriers page (a refused key, or a courier
 * that refuses creates): the result offers a "Courier settings" button.
 */
export const COURIER_SETTINGS_CODES: readonly string[] = ['COURIER_CREATE_REFUSED', 'INVALID_COURIER_CREDENTIALS'];

export function needsCourierSettings(code: string | null | undefined): boolean {
  return code ? COURIER_SETTINGS_CODES.includes(code) : false;
}

export interface BookableCourier {
  provider: string;
  display_name: string;
  bookable: boolean;
  reason: string | null;
  requires_store: boolean;
  store_name: string | null;
  supports_delivery_type: boolean;
  requires_delivery_area: boolean;
}

export interface Quote {
  provider: string;
  available: boolean;
  delivery_fee_paisa: number | null;
  cod_fee_paisa: number | null;
  reason: string | null;
}

export interface BookingReport {
  provider: string;
  batch_id: string | null;
  booked: number;
  ambiguous: number;
  failed: number;
  items: {
    order_id: string;
    consignment_id: string | null;
    merchant_reference: string;
    outcome: string;
    tracking_code: string | null;
    error_code: string | null;
    message: string | null;
    /** Bangla copy of `message` where the server has seller copy for the code. */
    message_bn?: string | null;
  }[];
}

/**
 * What one failed booking line says, in the seller's language: the server's
 * Bangla copy when it sent one (e.g. a key that is refused vs an account that
 * may not create parcels), else its message, else the code.
 */
export function bookingItemMessage(item: BookingReport['items'][number], locale: 'en' | 'bn'): string {
  if (locale === 'bn' && item.message_bn) return item.message_bn;
  return item.message ?? item.error_code ?? item.outcome;
}

export interface Tracking {
  attempts: {
    id: string;
    attempt_number: number;
    state: string;
    merchant_reference: string;
    provider_consignment_id: string | null;
    tracking_code: string | null;
    error_code: string | null;
    recovery_attempts: number;
    recovery_note: string | null;
    started_at: string;
    completed_at: string | null;
  }[];
  events: {
    kind: string;
    source: string;
    raw_status: string | null;
    normalized_status: string | null;
    status_undocumented: boolean;
    observed_at: string;
    last_seen_at: string;
    observation_count: number;
  }[];
}

/**
 * The capabilities a courier has actually been verified to support.
 *
 * Only `"true"` counts. `"unknown"` means the provider's documentation is
 * silent, which is not the same as supported.
 */
export function verifiedCapabilities(capabilities: Record<string, string>): string[] {
  return Object.entries(capabilities)
    .filter(([, value]) => value === 'true')
    .map(([key]) => key);
}

/**
 * Every reason `GET /v1/couriers/bookable` gives for a courier that cannot
 * take a booking (`BookableReason` in `app/couriers/accounts.py`). The API
 * sends the code; the seller must see words, in their language.
 */
export const BOOKABLE_REASONS = [
  'NOT_ENABLED',
  'NO_VERIFIED_CREATE',
  'NOT_CONNECTED',
  'NEEDS_RECONNECT',
  'NEEDS_PICKUP_STORE',
  'CREATE_NOT_PERMITTED',
  'PROVIDER_UNAVAILABLE',
] as const;
export type BookableReason = (typeof BOOKABLE_REASONS)[number];
export type BookableReasonKey = `cour.why.${BookableReason}` | 'cour.why.UNKNOWN';

/** The string key that explains `reason`; a code this build does not know reads as "not available right now". */
export function bookableReasonKey(reason: string | null): BookableReasonKey {
  if (reason === null) return 'cour.why.NOT_CONNECTED';
  return (BOOKABLE_REASONS as readonly string[]).includes(reason)
    ? (`cour.why.${reason}` as BookableReasonKey)
    : 'cour.why.UNKNOWN';
}
