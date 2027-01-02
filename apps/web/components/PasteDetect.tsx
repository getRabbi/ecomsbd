'use client';

import { useState, type FormEvent } from 'react';

import { Chip, Row } from '@/components/ui';
import { api } from '@/lib/api';
import { formatPaisa } from '@/lib/money';
import { errorMessage, parseNoteKey, pasteMoney, pastePrefill, type OrderPrefill, type ParseResult } from '@/lib/orders';
import type { StringKey } from '@/lib/i18n';
import { useSession } from '@/lib/session';
import { parseWarningKey } from '@/lib/shop-switches';
import { useApi } from '@/lib/useApi';

/**
 * Paste → Detect: the mobile Inbox's manual fallback, on the desktop.
 *
 * The text goes to `POST /orders/parse`, the parser the phone uses: our own rules
 * first, and a model for what they cannot read when the shop has AI reading on. The
 * line under the box says which of the two this shop has. Nothing is created here: the seller sees what was found, how sure the parser is, and every
 * warning, then reviews it in the normal order composer before saving. A field
 * the parser is unsure about comes back empty rather than guessed.
 */
export function PasteDetect({ onReview }: { onReview: (prefill: OrderPrefill) => void }) {
  const { t, locale } = useSession();
  const [text, setText] = useState('');
  const [result, setResult] = useState<ParseResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [checked, setChecked] = useState(false);
  // An older API or an error says nothing: then nothing is claimed about AI either.
  const reader = useApi<{ ai: boolean }>('/orders/parse/reader');

  async function detect(event: FormEvent) {
    event.preventDefault();
    if (!text.trim()) return;
    setBusy(true);
    setError(null);
    setChecked(false);
    try {
      setResult(await api.post<ParseResult>('/orders/parse', { text }));
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  function review() {
    if (!result) return;
    onReview(pastePrefill(result, text));
  }

  // Priced like a chat draft (written or catalogue prices + delivery); an older API has no pricing.
  const pricing = result?.pricing ?? null;
  const money = result ? pasteMoney(result) : null;
  const taka = (paisa: number) => formatPaisa(paisa, { locale });
  const confidence = (field: string) => {
    const value = result?.confidence[field];
    if (value === undefined) return null;
    // A number would read as sure: this one the seller has to look at.
    if (result?.uncertain_fields?.includes(field)) return <Chip label={t('pd.codCheck')} tone="warn" />;
    const percent = Math.round(value * 100);
    return <Chip label={`${percent}%`} tone={percent >= 80 ? 'good' : percent >= 50 ? 'warn' : 'bad'} />;
  };

  return (
    <div className="grid2">
      <form onSubmit={detect}>
        <label className="field">
          <span className="field__label">{t('pd.paste')}</span>
          <textarea
            className="textarea"
            rows={12}
            maxLength={8000}
            value={text}
            placeholder={t('pd.placeholder')}
            onChange={(event) => setText(event.target.value)}
            aria-describedby={reader.data ? 'paste-reader' : undefined}
          />
          {reader.data ? (
            <span className="card__hint" id="paste-reader" data-testid="paste-reader" data-ai={reader.data.ai}>
              {t(reader.data.ai ? 'pd.ai.on' : 'pd.ai.off')}
            </span>
          ) : null}
          <span className="field__hint">{t('pd.hint')}</span>
        </label>
        {error ? <p className="formerror">{error}</p> : null}
        <div className="toolbar" style={{ padding: 0 }}>
          <button type="submit" className="btn btn--primary" disabled={busy || !text.trim()}>
            {busy ? t('pd.detecting') : t('pd.detect')}
          </button>
          <button
            type="button"
            className="btn btn--ghost"
            onClick={() => {
              setText('');
              setResult(null);
              setError(null);
            }}
          >
            {t('pd.clear')}
          </button>
        </div>
      </form>

      <div>
        {result ? (
          <>
            {result.is_low_confidence ? (
              <div className="notice notice--warn">{t('pd.lowConfidence')}</div>
            ) : null}
            {result.warnings.length > 0 ? (
              <ul className="card__hint" style={{ margin: '0 0 10px', paddingLeft: 18 }}>
                {result.warnings.map((warning) => {
                  const known = parseWarningKey(warning) ?? (parseNoteKey(warning) as StringKey | null);
                  return <li key={warning}>{known ? t(known) : warning}</li>;
                })}
              </ul>
            ) : null}
            <Row label={<>{t('oc.name')} {confidence('name')}</>} value={result.customer_name ?? '—'} />
            <Row
              label={<>{t('oc.phone')} {confidence('phone')}</>}
              value={
                result.phones.length === 0
                  ? '—'
                  : result.needs_phone_selection
                    ? `${result.phones.join(', ')} — ${t('pd.choosePhone')}`
                    : (result.selected_phone ?? result.phones[0])
              }
            />
            <Row label={<>{t('oc.address')} {confidence('address')}</>} value={result.address ?? '—'} />
            <Row
              label={<>{t('orders.items')} {confidence('items')}</>}
              value={
                result.items.length === 0
                  ? '—'
                  : result.items
                      .map((item) => {
                        // A catalogue match supplies the price the chat left out.
                        const price = item.unit_price_paisa ?? item.match?.unit_price_paisa ?? null;
                        return [
                          `${item.name} × ${item.quantity}`,
                          [item.size, item.color].filter(Boolean).join(' / '),
                          price !== null ? formatPaisa(price, { locale }) : '',
                        ]
                          .filter(Boolean)
                          .join(' · ');
                      })
                      .join('; ')
              }
            />
            {money && money.itemsTotal !== null ? <Row label={t('pd.itemsTotal')} value={taka(money.itemsTotal)} /> : null}
            {money && (money.delivery !== null || money.deliveryIncluded) ? (
              <Row label={t('oc.deliveryFee')} value={money.deliveryIncluded && !money.delivery ? t('pd.deliveryIncluded') : taka(money.delivery ?? 0)} />
            ) : null}
            {/* The parser's confidence is about a written COD; a sum says that it is one. */}
            <Row
              label={
                <>
                  {t('orders.cod')} {money?.written ? confidence('amount') : null}
                </>
              }
              value={
                money && money.cod !== null
                  ? `${taka(money.cod)} (${t(money.confirm ? 'pd.codCheck' : money.written ? 'pd.codWritten' : 'pd.codCalculated')})`
                  : '—'
              }
            />
            {money && money.paid !== null ? <Row label={t('pd.paid')} value={taka(money.paid)} /> : null}
            {money && money.cod !== null && money.differs !== null ? (
              <div className="notice notice--warn" data-testid="paste-cod-mismatch">
                {t('pd.codDiffers', { written: taka(money.cod), sum: taka(money.differs) })}
              </div>
            ) : pricing?.cod_source === 'CHAT_MISMATCH' ? (
              <div className="notice notice--warn" data-testid="paste-cod-mismatch">
                {t('pd.codMismatch')}
              </div>
            ) : null}
            {pricing?.warnings.includes('ZONE_UNKNOWN') ? <p className="card__hint">{t('pd.zoneUnknown')}</p> : null}
            {result.notes ? <Row label={t('oc.note')} value={result.notes} /> : null}
            <p className="card__hint" style={{ marginTop: 10 }}>
              {t('pd.reviewNote')}
            </p>
            {money?.confirm ? (
              <label className="choice" data-testid="paste-confirm-cod">
                <input type="checkbox" checked={checked} onChange={(event) => setChecked(event.target.checked)} />{' '}
                {money.cod !== null ? t('pd.confirmCod', { cod: taka(money.cod) }) : t('pd.confirmNoCod')}
              </label>
            ) : null}
            <button type="button" className="btn btn--primary" onClick={review} disabled={money?.confirm && !checked} data-testid="paste-review">
              {t('pd.review')}
            </button>
          </>
        ) : (
          <p className="card__hint">{t('pd.empty')}</p>
        )}
      </div>
    </div>
  );
}
