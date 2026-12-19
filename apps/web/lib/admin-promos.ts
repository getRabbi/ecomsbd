/**
 * Fees program P5: what the admin pages compute themselves. Money is typed in taka and
 * percent, and sent in paisa and basis points. The promotion math itself comes from the API
 * (`/admin/promotions/simulate`), so the console and the server can never disagree.
 *
 * Self-contained (no value imports) so `npm test` can load it with Node's type stripping.
 */

/** "1,250.5" → 125050. Null when it is not an amount of at most two decimals. */
export function takaToPaisa(text: string): number | null {
  const clean = text.replace(/[৳,\s]/g, '');
  if (!/^\d+(\.\d{1,2})?$/.test(clean)) return null;
  const [whole, part = ''] = clean.split('.');
  const paisa = Number(whole) * 100 + Number(part.padEnd(2, '0'));
  return Number.isSafeInteger(paisa) ? paisa : null;
}

export function paisaToTaka(paisa: number): string {
  return paisa % 100 === 0 ? String(paisa / 100) : (paisa / 100).toFixed(2);
}

/** "12.5" percent → 1250 basis points. The same two decimals, so the same arithmetic. */
export const percentToBps = (text: string): number | null => takaToPaisa(text.replace('%', ''));
export const bpsToPercent = (bps: number): string => String(bps / 100);

export function taka(paisa: number | null | undefined): string {
  if (paisa == null) return '—';
  const text = (Math.abs(paisa) / 100).toLocaleString('en-US', { maximumFractionDigits: 2 });
  return `${paisa < 0 ? '−' : ''}৳${text}`;
}

export const percent = (bps: number): string => `${bpsToPercent(bps)} %`;

export function count(text: string): number | null {
  const clean = text.replace(/[,\s]/g, '');
  return /^\d{1,9}$/.test(clean) ? Number(clean) : null;
}

/** `datetime-local` fields show Dhaka time, whatever the computer's clock says. */
export function toDhakaInput(iso: string): string {
  return new Date(new Date(iso).getTime() + 6 * 3_600_000).toISOString().slice(0, 16);
}

export const fromDhakaInput = (value: string): string | null =>
  /^\d{4}-\d\d-\d\dT\d\d:\d\d$/.test(value) ? `${value}:00+06:00` : null;

export function when(value: string | null | undefined): string {
  if (!value) return '—';
  return new Date(value).toLocaleString('en-GB', { timeZone: 'Asia/Dhaka', dateStyle: 'medium', timeStyle: 'short' });
}

/** A sheet for Excel: text a person typed may never run as a formula. */
export function toCsv(rows: Record<string, unknown>[], columns: string[]): string {
  const cell = (value: unknown) => {
    let text = value == null ? '' : typeof value === 'object' ? JSON.stringify(value) : String(value);
    if (typeof value === 'string' && /^[=+\-@\t\r]/.test(text)) text = `'${text}`;
    return /[",\n\r]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
  };
  return [columns.join(','), ...rows.map((row) => columns.map((name) => cell(row[name])).join(','))].join('\r\n');
}

// ------------------------------------------------------------- promotions ---

export type PromotionStatus = 'DRAFT' | 'ACTIVE' | 'PAUSED' | 'ENDED' | 'EXHAUSTED';
export type PromotionType = 'WELCOME_DEAL' | 'FEE_HOLIDAY' | 'COUPON' | 'REFERRAL';
export type BenefitKind = 'FEE_SET_BPS' | 'FEE_PERCENT_OFF' | 'CREDIT_GRANT' | 'PACK_PERCENT_OFF';
export type AudienceKind = 'ALL' | 'NEW_SHOPS' | 'NO_DEAL_YET' | 'SHOPS' | 'DISTRICTS' | 'CATEGORIES';

export interface PromotionBody {
  type: PromotionType;
  name_en: string;
  name_bn: string;
  rule_en: string;
  rule_bn: string;
  audience: { kind: AudienceKind; signup_days?: number | null; shops?: string[]; districts?: string[]; categories?: string[] };
  benefit: { kind: BenefitKind; bps?: number; percent?: number; cap_paisa?: number; sms?: number; calls?: number; valid_days?: number };
  conditions: {
    min_deal_paisa: number;
    first_deal_only: boolean;
    deal_types: string[];
    days_after_signup: number | null;
    shop_cap_paisa: number | null;
    trigger_min_paisa: number | null;
  };
  valid_from: string;
  valid_to: string;
  max_redemptions: number;
  per_shop_limit: number;
  budget_paisa: number;
  advertised: boolean;
  holdout_bps: number;
  channel: string | null;
}

export interface PromotionRow extends PromotionBody {
  id: string;
  status: PromotionStatus;
  used_paisa: number;
  redemption_count: number;
  created_by: string;
  created_at: string;
  activated_at: string | null;
}

export interface Economics {
  cost_per_use_paisa: number;
  break_even_paisa: number | null;
  worst_case_paisa: number;
  tau: number;
  median_deal_paisa: number | null;
  settled_deals: number;
  estimate: boolean;
}

export interface Lift {
  treated_shops: number;
  holdout_shops: number;
  enough_data: boolean;
  treated_rate?: number;
  holdout_rate?: number;
  lift?: number;
  low?: number;
  high?: number;
}

type Side = { deals: number; deals_paisa: number; shops: number };

export interface PromotionStats {
  uses: number;
  redeemers: number;
  held: number;
  waived_paisa: number;
  credit_cost_paisa: number;
  cost_paisa: number;
  reserved_paisa: number;
  return_90d_paisa: number;
  roi_90d: number | null;
  payback_day: number | null;
  activation_rate: number | null;
  curve_paisa: number[];
  lift: Lift | null;
  before_after: { days_after: number; before: Side; after: Side } | null;
}

export interface PromotionUse {
  id: string;
  promotion_id: string;
  tenant_id: string;
  shop_name: string | null;
  creator_name: string | null;
  deal_type: string;
  deal_id: string;
  state: string;
  reserved_paisa: number;
  consumed_paisa: number;
  credited_paisa: number;
  settled_amount_paisa: number | null;
  flags: Record<string, number>;
  decided_by: string | null;
  decision_reason: string | null;
  created_at: string;
}

export interface CodeRow {
  id: string;
  promotion_id: string;
  promotion_name: string;
  promotion_status: PromotionStatus;
  code: string;
  single_use: boolean;
  used_count: number;
  channel: string | null;
  created_at: string;
}

/** Days the rest of the budget lasts at the speed it has been used so far. */
export function runwayDays(row: Pick<PromotionRow, 'budget_paisa' | 'used_paisa' | 'activated_at'>, now: number): number | null {
  if (!row.activated_at || row.used_paisa <= 0) return null;
  const days = Math.max(1, (now - new Date(row.activated_at).getTime()) / 86_400_000);
  return Math.floor((row.budget_paisa - row.used_paisa) / (row.used_paisa / days));
}

export interface MathLine {
  label: string;
  value: string;
  hint: string;
}

/** The live panel: what one use costs, what it must bring back, the worst case. */
export function mathLines(e: Economics, runway: number | null = null): MathLine[] {
  return [
    {
      label: 'One use costs (C)',
      value: taka(e.cost_per_use_paisa),
      hint: e.estimate
        ? 'Estimate, no deals yet: the cap. It needs 30 settled deals to know the usual size.'
        : e.median_deal_paisa
          ? `At the usual deal of ${taka(e.median_deal_paisa)} (${e.settled_deals} settled in 90 days).`
          : 'The most it can cost.',
    },
    {
      label: 'It pays back at (X = C ÷ τ)',
      value: e.break_even_paisa == null ? 'never' : taka(e.break_even_paisa),
      hint: `Extra creator deals one shop must make. We keep ${(e.tau * 100).toFixed(2)} % of a deal after VAT and collection.`,
    },
    { label: 'Worst case', value: taka(e.worst_case_paisa), hint: 'Every use taken, never more than the budget.' },
    ...(runway == null ? [] : [{ label: 'Budget lasts', value: `${runway} days`, hint: 'At the speed it is used now.' }]),
  ];
}

/** What fired when a use was held, in words. */
export function flagText(flags: Record<string, number>): string[] {
  return Object.entries(flags).map(([name, value]) =>
    name === 'creator_young_shop_deals'
      ? `The creator already had ${value} promoted deals with shops under 30 days old, in 30 days`
      : `${name.replaceAll('_', ' ')}: ${value}`,
  );
}

export const LINK_TEXT: Record<string, string> = {
  OWNER: 'the same person is in both',
  PHONE: 'the same phone or payout number',
  EMAIL: 'the same mailbox',
  DEVICE: 'the same phone app',
  NETWORK: 'the same internet connection',
};

// ------------------------------------------------------------------- form ---

/** The form as typed: texts, so a half-typed amount is never lost. */
export interface PromotionForm {
  type: PromotionType;
  name_en: string;
  name_bn: string;
  rule_en: string;
  rule_bn: string;
  audience: AudienceKind;
  signup_days: string;
  list: string;
  benefit: BenefitKind;
  fee_percent: string;
  percent_off: string;
  cap: string;
  sms: string;
  calls: string;
  valid_days: string;
  min_deal: string;
  first_deal_only: boolean;
  deal_types: string[];
  days_after_signup: string;
  shop_cap: string;
  trigger_min: string;
  valid_from: string;
  valid_to: string;
  max_redemptions: string;
  per_shop_limit: string;
  budget: string;
  advertised: boolean;
  holdout: string;
  channel: string;
}

export const DEAL_TYPES = ['COMMISSION', 'SPONSOR', 'HIRE'];

const BLANK: Omit<PromotionForm, 'valid_from' | 'valid_to'> = {
  type: 'COUPON',
  name_en: '',
  name_bn: '',
  rule_en: '',
  rule_bn: '',
  audience: 'ALL',
  signup_days: '30',
  list: '',
  benefit: 'FEE_SET_BPS',
  fee_percent: '0',
  percent_off: '50',
  cap: '300',
  sms: '100',
  calls: '0',
  valid_days: '30',
  min_deal: '0',
  first_deal_only: false,
  deal_types: DEAL_TYPES,
  days_after_signup: '',
  shop_cap: '',
  trigger_min: '',
  max_redemptions: '100',
  per_shop_limit: '1',
  budget: '10000',
  advertised: false,
  holdout: '0',
  channel: '',
};

export const TEMPLATES: { name: string; days: number; values: Partial<PromotionForm> }[] = [
  {
    name: 'First deal 0 %',
    days: 90,
    values: {
      type: 'WELCOME_DEAL',
      name_en: 'Welcome offer',
      name_bn: 'স্বাগতম অফার',
      rule_en: 'Your first deal is free of the ecomsbd fee, up to ৳500.',
      rule_bn: 'আপনার প্রথম ডিলে ecomsbd ফি নেই, ৳৫০০ পর্যন্ত।',
      audience: 'NEW_SHOPS',
      cap: '500',
      min_deal: '300',
      max_redemptions: '1000',
      budget: '50000',
      advertised: true,
    },
  },
  {
    name: '7 days free',
    days: 90,
    values: {
      type: 'FEE_HOLIDAY',
      name_en: '7 days free',
      name_bn: '৭ দিন ফ্রি',
      rule_en: 'No ecomsbd fee on deals made in your first 7 days, up to ৳1,000.',
      rule_bn: 'প্রথম ৭ দিনের ডিলে ecomsbd ফি নেই, ৳১,০০০ পর্যন্ত।',
      audience: 'NEW_SHOPS',
      signup_days: '7',
      days_after_signup: '7',
      cap: '1000',
      shop_cap: '1000',
      per_shop_limit: '20',
      max_redemptions: '1000',
      budget: '30000',
    },
  },
  {
    name: 'Eid week 50 % off fee',
    days: 7,
    values: {
      type: 'FEE_HOLIDAY',
      name_en: 'Eid week: half the fee',
      name_bn: 'ঈদ সপ্তাহে অর্ধেক ফি',
      rule_en: 'Half the ecomsbd fee on every deal this week, up to ৳1,000.',
      rule_bn: 'এই সপ্তাহের সব ডিলে অর্ধেক ecomsbd ফি, ৳১,০০০ পর্যন্ত ছাড়।',
      benefit: 'FEE_PERCENT_OFF',
      percent_off: '50',
      cap: '500',
      shop_cap: '1000',
      per_shop_limit: '10',
      max_redemptions: '1000',
      budget: '30000',
      advertised: true,
    },
  },
  {
    name: 'Influencer code',
    days: 30,
    values: {
      name_en: 'A code from a creator',
      name_bn: 'ক্রিয়েটরের কোড',
      rule_en: 'One deal without the ecomsbd fee, up to ৳300.',
      rule_bn: 'একটি ডিলে ecomsbd ফি নেই, ৳৩০০ পর্যন্ত।',
      max_redemptions: '200',
      budget: '20000',
    },
  },
  {
    name: '100 free SMS',
    days: 30,
    values: {
      name_en: '100 free SMS',
      name_bn: '১০০টি ফ্রি এসএমএস',
      rule_en: '100 SMS for your shop, good for 30 days.',
      rule_bn: 'আপনার দোকানের জন্য ১০০টি এসএমএস, ৩০ দিন চলবে।',
      benefit: 'CREDIT_GRANT',
      max_redemptions: '200',
      budget: '10000',
    },
  },
];

export function newForm(now: number, template?: string): PromotionForm {
  const found = TEMPLATES.find((item) => item.name === template);
  const at = (days: number) => toDhakaInput(new Date(now + days * 86_400_000).toISOString());
  return { ...BLANK, valid_from: at(0), valid_to: at(found?.days ?? 30), ...found?.values };
}

export function formOf(row: PromotionBody): PromotionForm {
  const { audience, benefit, conditions } = row;
  const money = (paisa: number | null | undefined, none = '') => (paisa == null ? none : paisaToTaka(paisa));
  return {
    ...BLANK,
    type: row.type,
    name_en: row.name_en,
    name_bn: row.name_bn,
    rule_en: row.rule_en,
    rule_bn: row.rule_bn,
    audience: audience.kind,
    signup_days: String(audience.signup_days ?? BLANK.signup_days),
    list: [...(audience.shops ?? []), ...(audience.districts ?? []), ...(audience.categories ?? [])].join(', '),
    benefit: benefit.kind,
    fee_percent: benefit.bps == null ? BLANK.fee_percent : bpsToPercent(benefit.bps),
    percent_off: String(benefit.percent ?? BLANK.percent_off),
    cap: money(benefit.cap_paisa, BLANK.cap),
    sms: String(benefit.sms ?? BLANK.sms),
    calls: String(benefit.calls ?? BLANK.calls),
    valid_days: String(benefit.valid_days ?? BLANK.valid_days),
    min_deal: money(conditions.min_deal_paisa),
    first_deal_only: conditions.first_deal_only,
    deal_types: conditions.deal_types,
    days_after_signup: conditions.days_after_signup == null ? '' : String(conditions.days_after_signup),
    shop_cap: money(conditions.shop_cap_paisa),
    trigger_min: money(conditions.trigger_min_paisa),
    valid_from: toDhakaInput(row.valid_from),
    valid_to: toDhakaInput(row.valid_to),
    max_redemptions: String(row.max_redemptions),
    per_shop_limit: String(row.per_shop_limit),
    budget: money(row.budget_paisa),
    advertised: row.advertised,
    holdout: bpsToPercent(row.holdout_bps),
    channel: row.channel ?? '',
  };
}

/** What goes to the API, or the first field that cannot be read. The API checks the rules. */
export function bodyOf(form: PromotionForm): { body: PromotionBody } | { field: string } {
  let bad: string | null = null;
  function need<T>(field: string, value: T | null): T {
    if (value === null && bad === null) bad = field;
    return value as T;
  }
  const money = (field: string, text: string) => need(field, takaToPaisa(text));
  const maybe = (field: string, text: string) => (text.trim() ? money(field, text) : null);
  const list = form.list.split(/[,\n]/).map((item) => item.trim()).filter(Boolean);
  const benefit: PromotionBody['benefit'] = { kind: form.benefit };
  if (form.benefit === 'CREDIT_GRANT') {
    benefit.sms = need('SMS', count(form.sms));
    benefit.calls = need('Calls', count(form.calls));
    benefit.valid_days = need('Days the credit lasts', count(form.valid_days));
  } else {
    if (form.benefit === 'FEE_SET_BPS') benefit.bps = need('New fee', percentToBps(form.fee_percent));
    else benefit.percent = need('Percent off', count(form.percent_off));
    benefit.cap_paisa = money('Most one use saves', form.cap);
  }
  const body: PromotionBody = {
    type: form.type,
    name_en: form.name_en.trim(),
    name_bn: form.name_bn.trim(),
    rule_en: form.rule_en.trim(),
    rule_bn: form.rule_bn.trim(),
    audience: {
      kind: form.audience,
      signup_days: form.audience === 'NEW_SHOPS' ? need('Days since signup', count(form.signup_days)) : null,
      shops: form.audience === 'SHOPS' ? list : [],
      districts: form.audience === 'DISTRICTS' ? list : [],
      categories: form.audience === 'CATEGORIES' ? list : [],
    },
    benefit,
    conditions: {
      min_deal_paisa: money('Smallest deal', form.min_deal || '0'),
      first_deal_only: form.first_deal_only,
      deal_types: form.deal_types,
      days_after_signup:
        form.type === 'FEE_HOLIDAY' && form.days_after_signup.trim() ? need('Days after signup', count(form.days_after_signup)) : null,
      shop_cap_paisa: maybe('Most one shop saves', form.shop_cap),
      trigger_min_paisa: form.type === 'REFERRAL' ? maybe('Deal that earns it', form.trigger_min) : null,
    },
    valid_from: need('Starts', fromDhakaInput(form.valid_from)),
    valid_to: need('Ends', fromDhakaInput(form.valid_to)),
    max_redemptions: need('Uses in all', count(form.max_redemptions)),
    per_shop_limit: need('Uses per shop', count(form.per_shop_limit)),
    budget_paisa: money('Budget', form.budget),
    advertised: form.advertised,
    holdout_bps: form.advertised ? 0 : need('Comparison group', percentToBps(form.holdout)),
    channel: form.channel.trim() || null,
  };
  return bad === null ? { body } : { field: bad };
}

// ---------------------------------------------------------------- pricing ---

export interface Pack {
  code: string;
  kind: 'SMS' | 'CALLS';
  name_en: string;
  name_bn: string;
  units: number;
  price_paisa: number;
}

export interface PriceBody {
  seller_fee_bps: number;
  creator_fee_bps: number;
  vat_bps: number;
  benefits: Record<string, number | boolean>;
  ad_bonus: Record<string, number>;
  packs: Pack[];
  fair_use: Record<string, number>;
  cost_basis: Record<string, number>;
}

export interface PricingVersion {
  id: string;
  number: number;
  state: 'DRAFT' | 'SCHEDULED' | 'ACTIVE' | 'RETIRED';
  effective_from: string | null;
  body: PriceBody;
  reason: string | null;
  created_by: string;
  published_by: string | null;
  published_at: string | null;
}

type Unit = 'percent' | 'taka' | 'count';

/** Every number of the book but the packs: where it sits, how it is typed, its bounds. */
export const PRICE_FIELDS: { group: string; path: string; label: string; unit: Unit; max: number }[] = [
  { group: 'Fees', path: 'seller_fee_bps', label: 'Seller fee, VAT included', unit: 'percent', max: 2500 },
  { group: 'Fees', path: 'creator_fee_bps', label: 'Creator fee (hires only)', unit: 'percent', max: 2000 },
  { group: 'Fees', path: 'vat_bps', label: 'VAT rate inside the fee', unit: 'percent', max: 2500 },
  { group: 'Benefits', path: 'benefits.sms_segments', label: 'Free SMS a month', unit: 'count', max: 10_000 },
  { group: 'Benefits', path: 'benefits.auto_calls', label: 'Free calls a month', unit: 'count', max: 10_000 },
  { group: 'Ad bonus', path: 'ad_bonus.sms_per_1000', label: 'SMS per ৳1,000 of deals', unit: 'count', max: 1000 },
  { group: 'Ad bonus', path: 'ad_bonus.calls_per_1000', label: 'Calls per ৳1,000 of deals', unit: 'count', max: 1000 },
  { group: 'Ad bonus', path: 'ad_bonus.sms_cap', label: 'Most SMS a month', unit: 'count', max: 100_000 },
  { group: 'Ad bonus', path: 'ad_bonus.calls_cap', label: 'Most calls a month', unit: 'count', max: 100_000 },
  { group: 'Fair use', path: 'fair_use.risk_checks_daily', label: 'Risk checks a day', unit: 'count', max: 100_000 },
  { group: 'Fair use', path: 'fair_use.ai_parse_monthly', label: 'AI order reading a month', unit: 'count', max: 100_000 },
  { group: 'Fair use', path: 'fair_use.ai_helpers_monthly', label: 'AI helpers a month', unit: 'count', max: 100_000 },
  { group: 'Cost basis', path: 'cost_basis.sms_paisa', label: 'One SMS costs us', unit: 'taka', max: 10_000 },
  { group: 'Cost basis', path: 'cost_basis.call_paisa', label: 'One call costs us', unit: 'taka', max: 10_000 },
  { group: 'Cost basis', path: 'cost_basis.collection_bps', label: 'Collecting a fee costs', unit: 'percent', max: 10_000 },
];

export const PRICE_GROUPS = ['Fees', 'Benefits', 'Ad bonus', 'Fair use', 'Cost basis'];

export type PackForm = Omit<Pack, 'units' | 'price_paisa'> & { units: string; price: string };
export interface PriceForm {
  values: Record<string, string>;
  metered: boolean;
  packs: PackForm[];
}

function at(body: PriceBody, path: string): number {
  return path.split('.').reduce<unknown>((value, key) => (value as Record<string, unknown>)[key], body) as number;
}

const READ: Record<Unit, (text: string) => number | null> = { percent: percentToBps, taka: takaToPaisa, count };
const SHOW: Record<Unit, (value: number) => string> = { percent: bpsToPercent, taka: paisaToTaka, count: String };

export const bound = (unit: Unit, max: number): string =>
  unit === 'percent' ? `0 to ${bpsToPercent(max)} %` : unit === 'taka' ? `up to ৳${paisaToTaka(max)}` : `up to ${max.toLocaleString('en-US')}`;

export function priceForm(body: PriceBody): PriceForm {
  return {
    values: Object.fromEntries(PRICE_FIELDS.map((field) => [field.path, SHOW[field.unit](at(body, field.path))])),
    metered: Boolean(body.benefits.metered),
    packs: body.packs.map(({ units, price_paisa, ...pack }) => ({ ...pack, units: String(units), price: paisaToTaka(price_paisa) })),
  };
}

export function priceBody(form: PriceForm): { body: PriceBody } | { field: string } {
  const body: Record<string, unknown> = { benefits: { metered: form.metered }, ad_bonus: {}, fair_use: {}, cost_basis: {} };
  for (const field of PRICE_FIELDS) {
    const value = READ[field.unit](form.values[field.path] ?? '');
    if (value === null || value > field.max) return { field: field.label };
    const [group, key] = field.path.split('.');
    if (key) (body[group!] as Record<string, unknown>)[key] = value;
    else body[group!] = value;
  }
  const packs: Pack[] = [];
  for (const { price, units, ...pack } of form.packs) {
    const [paid, size] = [takaToPaisa(price), count(units)];
    if (!paid || !size || !pack.name_en.trim() || !pack.name_bn.trim()) return { field: `Pack ${pack.code || '(no code)'}` };
    packs.push({ ...pack, code: pack.code.trim().toUpperCase(), units: size, price_paisa: paid });
  }
  return { body: { ...body, packs } as unknown as PriceBody };
}

/** "seller_fee_bps 2000 → 1000" in words an admin reads. */
export function changeText(change: { key: string; old: unknown; new: unknown }): { label: string; old: string; new: string } {
  const field = PRICE_FIELDS.find((item) => item.path === change.key);
  const show = (value: unknown): string => {
    if (value == null) return 'none';
    if (typeof value === 'boolean') return value ? 'on' : 'off';
    if (field && typeof value === 'number') return field.unit === 'percent' ? percent(value) : field.unit === 'taka' ? taka(value) : value.toLocaleString('en-US');
    if (typeof value === 'object') {
      const pack = value as Pack;
      return `${pack.units.toLocaleString('en-US')} ${pack.kind === 'SMS' ? 'SMS' : 'calls'} for ${taka(pack.price_paisa)}`;
    }
    return String(value);
  };
  const label = field?.label ?? (change.key === 'benefits.metered' ? 'Count SMS and calls' : change.key.replace('packs.', 'Pack '));
  return { label, old: show(change.old), new: show(change.new) };
}

/** What differs between two versions, for the history. */
export function priceDiff(old: PriceBody, next: PriceBody): { key: string; old: unknown; new: unknown }[] {
  const out: { key: string; old: unknown; new: unknown }[] = [];
  const add = (key: string, before: unknown, after: unknown) => {
    if (JSON.stringify(before) !== JSON.stringify(after)) out.push({ key, old: before, new: after });
  };
  for (const { path } of PRICE_FIELDS) add(path, at(old, path), at(next, path));
  add('benefits.metered', old.benefits.metered, next.benefits.metered);
  const part = (pack?: Pack) => (pack ? { kind: pack.kind, units: pack.units, price_paisa: pack.price_paisa } : null);
  const codes = new Set([...old.packs, ...next.packs].map((pack) => pack.code));
  for (const code of codes) {
    add(`packs.${code}`, part(old.packs.find((p) => p.code === code)), part(next.packs.find((p) => p.code === code)));
  }
  return out;
}
