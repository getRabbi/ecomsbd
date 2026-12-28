import { readCount } from './numbers.ts';

/** What the public order form takes for one product (the API's own limit is the same 1 to 20). */
export const ORDER_QUANTITY = { min: 1, max: 20 } as const;

/** The quantity exactly as typed, in Bangla or English digits, or `null` when it is not one of 1 to 20. */
export function orderQuantity(text: string): number | null {
  return readCount(text, ORDER_QUANTITY.min, ORDER_QUANTITY.max);
}

export interface OrderFields {
  name: string;
  phone: string;
  address: string;
  district: string;
  quantity: string;
  note: string;
  /** The hidden field only a bot fills. */
  website: string;
}

/** `?view=preview`: the seller looks at their own order page. The form then sends nothing (QA-08). */
export const isBuyerPreview = (search: { get(name: string): string | null } | null | undefined): boolean => search?.get('view') === 'preview';

/** The body the order form sends, or `null` when the quantity cannot be read: then nothing is sent. */
export function orderBody(form: OrderFields, code: string | null) {
  const quantity = orderQuantity(form.quantity);
  if (quantity === null) return null;
  return {
    link_code: code,
    name: form.name.trim(),
    phone: form.phone.trim(),
    address: form.address.trim(),
    district: form.district,
    items: [{ quantity }],
    note: form.note.trim() || null,
    hp: form.website || null,
  };
}
