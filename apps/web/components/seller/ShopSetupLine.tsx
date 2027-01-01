'use client';

import '@/lib/seller-register';
import '@/components/studio/studio.css';
import './seller.css';
import Link from 'next/link';

import { useSums } from '@/components/studio/parts';
import { HideButton, useSetupShown } from '@/components/studio/SetupLine';
import { needsChange, SHOP_PAGE, shopLine, shopSetupPref, stepHref, type ShopSetup } from '@/lib/shop-setup';

/**
 * The one line on top of Home (D6): how ready the shop page is, the next thing to do and the
 * small ones after it. Its × hides it for a week; a change our team asked for brings it back.
 */
export function ShopSetupLine({ setup, tenantId }: { setup: ShopSetup; tenantId: string }) {
  const { t, num } = useSums();
  const line = shopLine(setup);
  const change = needsChange(setup);
  const { shown, close, hide } = useSetupShown(line, shopSetupPref(tenantId), change);
  if (!shown) return null;
  const { main, score } = line;
  const complete = line.kind === 'complete';
  const words = change ? (setup.reason ?? '') : complete ? t('s.set.completeLine') : main ? t(`s.set.line.${main.key}`) : t('s.set.waiting');
  return (
    <section className="sf-setup sl-setup" aria-label={t('s.set.label')} data-testid="shop-setup-line" data-kind={change ? 'change' : line.kind}>
      <span className="sf-ring" style={{ '--score': score } as React.CSSProperties} aria-hidden="true" />
      <p className="sf-setup__words">
        <b>{t(change ? 's.set.change' : complete ? 's.set.complete' : 's.set.done', { n: score })}</b> <span>{words}</span>
        {main && !change ? <span className="sf-narrow">{t('s.set.gain', { what: t(`s.set.short.${main.key}`), n: main.gain })}</span> : null}
      </p>
      {change ? null : (
        <span className="sf-setup__small">
          {line.small.map((step) =>
            step.locked ? (
              <span key={step.key} className="sf-chip">
                {t(`s.set.short.${step.key}`)} <b>+{num(step.gain)}%</b>
              </span>
            ) : (
              <Link key={step.key} className="sf-chip" href={stepHref(step.key)}>
                {t(`s.set.short.${step.key}`)} <b>+{num(step.gain)}%</b>
              </Link>
            ),
          )}
        </span>
      )}
      {change ? (
        <Link className="sf-btn sf-btn--main" href={SHOP_PAGE}>
          {t('s.set.changeGo')}
        </Link>
      ) : main ? (
        <Link className="sf-btn sf-btn--main" href={stepHref(main.key)} data-step={main.key}>
          {t(`s.set.go.${main.key}`)}
        </Link>
      ) : null}
      {change ? null : complete ? (
        <button type="button" className="sf-btn" onClick={close}>
          {t('s.set.ok')}
        </button>
      ) : (
        <HideButton label={t('s.set.hide')} onClick={hide} />
      )}
    </section>
  );
}
