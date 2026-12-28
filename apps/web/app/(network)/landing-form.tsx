'use client';

import { useRef, useState, type FormEvent } from 'react';

import { DISTRICTS } from '@/lib/market';
import { copy, fill, money, number, type NetLocale } from '@/lib/network';
import { ORDER_QUANTITY, orderBody, orderQuantity } from '@/lib/order-form';

import styles from './network.module.css';

/**
 * The one-screen order form (V5 §5.2 `/o/{slug}?r={code}`, WP-M3.1). It posts
 * to this site's `/o/{slug}/order` route, which signs it with the visitor's
 * address and passes it to the public API (WP-M7.1 follow-up D3); the API
 * records one Intake capture in the seller's shop and the seller calls to
 * confirm. A hidden field catches bots. No sign-in.
 *
 * The quantity goes out exactly as typed or not at all (QA-01): an amount the
 * form cannot read is said beside the field, never turned into another number.
 */
export function LandingForm({
  slug,
  code,
  locale,
  pricePaisa,
  preview = false,
}: {
  slug: string;
  code: string | null;
  locale: NetLocale;
  pricePaisa: number;
  /** The seller's Buyer preview: the same form, and it sends nothing (QA-08). */
  preview?: boolean;
}) {
  const c = copy[locale];
  const [form, setForm] = useState({ name: '', phone: '', address: '', district: 'Dhaka', quantity: '1', note: '', website: '' });
  const [state, setState] = useState<'idle' | 'sending' | 'done' | 'failed'>('idle');
  //: A blank field is an error only once the shopper has left it or tried to send.
  const [left, setLeft] = useState(false);
  const quantityInput = useRef<HTMLInputElement>(null);
  const quantity = orderQuantity(form.quantity);
  const quantityWrong = quantity === null && (left || form.quantity.trim() !== '');

  async function submit(event: FormEvent) {
    event.preventDefault();
    const body = orderBody(form, code);
    if (!body) {
      setLeft(true);
      quantityInput.current?.focus();
      return;
    }
    if (preview) {
      setState('done');
      return;
    }
    setState('sending');
    try {
      const response = await fetch(`/o/${encodeURIComponent(slug)}/order`, {
        method: 'POST',
        headers: { 'content-type': 'application/json', accept: 'application/json' },
        body: JSON.stringify(body),
      });
      if (!response.ok) throw new Error(`landing ${response.status}`);
      setState('done');
    } catch {
      setState('failed');
    }
  }

  if (state === 'done') {
    return (
      // The long form is gone: bring its answer into view, or a phone shows only the footer.
      <p className={styles.earn} role="status" ref={(answer) => answer?.scrollIntoView({ block: 'center' })}>
        {preview ? c.orderPreviewDone : c.orderDone}
      </p>
    );
  }
  const field = (key: 'name' | 'phone' | 'address' | 'note', label: string, extra: Record<string, unknown> = {}) => (
    <label style={{ display: 'grid', gap: 4 }}>
      <span>{label}</span>
      <input
        className={styles.input}
        value={form[key]}
        onChange={(event) => setForm({ ...form, [key]: event.target.value })}
        {...extra}
      />
    </label>
  );
  return (
    <form onSubmit={(event) => void submit(event)} style={{ display: 'grid', gap: 10, maxWidth: 460 }}>
      {field('name', c.orderName, { required: true, minLength: 2, maxLength: 80, autoComplete: 'name' })}
      {field('phone', c.orderPhone, { required: true, inputMode: 'tel', maxLength: 20, autoComplete: 'tel' })}
      {field('address', c.orderAddress, { required: true, minLength: 8, maxLength: 300, autoComplete: 'street-address' })}
      <label style={{ display: 'grid', gap: 4 }}>
        <span>{c.orderDistrict}</span>
        <select className={styles.input} value={form.district} onChange={(event) => setForm({ ...form, district: event.target.value })}>
          {DISTRICTS.map((district) => (
            <option key={district} value={district}>
              {district}
            </option>
          ))}
        </select>
      </label>
      <label style={{ display: 'grid', gap: 4 }}>
        <span>{c.orderQty}</span>
        <input
          ref={quantityInput}
          className={styles.input}
          inputMode="numeric"
          autoComplete="off"
          name="quantity"
          value={form.quantity}
          onChange={(event) => setForm({ ...form, quantity: event.target.value })}
          onBlur={() => setLeft(true)}
          aria-invalid={quantityWrong || undefined}
          aria-describedby="order-quantity-help"
        />
      </label>
      <p id="order-quantity-help" className={quantityWrong ? styles.fieldError : styles.muted} aria-live="polite">
        {quantity !== null
          ? fill(c.orderSummary, {
              qty: number(quantity, locale),
              price: money(pricePaisa, locale),
              total: money(pricePaisa * quantity, locale),
            })
          : quantityWrong
            ? fill(c.orderQtyWrong, { min: number(ORDER_QUANTITY.min, locale), max: number(ORDER_QUANTITY.max, locale) })
            : null}
      </p>
      {field('note', c.orderNote, { maxLength: 300 })}
      {/* Honeypot: hidden from people, filled by bots. */}
      <input
        tabIndex={-1}
        autoComplete="off"
        aria-hidden="true"
        value={form.website}
        onChange={(event) => setForm({ ...form, website: event.target.value })}
        style={{ position: 'absolute', left: '-9999px', width: 1, height: 1 }}
        name="website"
      />
      {state === 'failed' ? <p className={styles.muted}>{c.orderFailed}</p> : null}
      <button className={styles.button} type="submit" disabled={state === 'sending'}>
        {c.orderSend}
      </button>
    </form>
  );
}
