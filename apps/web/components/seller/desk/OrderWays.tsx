'use client';

import '@/lib/workstation-register';
import '@/components/studio/studio.css';
import '../seller.css';
import Link from 'next/link';
import type { ReactNode } from 'react';

import { Panel, Pill, useSums, type PillTone } from '@/components/studio/parts';
import { ApiError } from '@/lib/api';
import type { LinkedExtension } from '@/lib/extension';
import { PROVIDERS, type Provider } from '@/lib/integrations';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

const NAMES: Record<Provider, string> = { SHOPIFY: 'Shopify', WOOCOMMERCE: 'WooCommerce', CUSTOM_WEBSITE: '', MESSENGER: 'Messenger', WHATSAPP: 'WhatsApp' };

function Way({ href, title, hint, state }: { href?: string; title: string; hint: ReactNode; state: { tone: PillTone; text: string } }) {
  return (
    <li data-way={href ?? 'soon'}>
      <span className="sl-way">
        {href ? <Link href={href}>{title}</Link> : <b>{title}</b>}
        <Pill tone={state.tone}>{state.text}</Pill>
      </span>
      <small>{hint}</small>
    </li>
  );
}

/**
 * How an order gets in, in the order a shop would try them: what works now, what a person
 * does by hand in Chrome, and what will come in by itself one day. `soon` is what the launch
 * gate still holds (`lib/integrations.ts`); `skip` is the way the page itself is.
 */
export function OrderWays({ soon = PROVIDERS, skip }: { soon?: readonly Provider[]; skip?: 'paste' }) {
  const { t, num } = useSums();
  const { can } = useShop();
  // Only the owner may ask about Chrome; the others read what it is.
  const linked = useApi<{ extensions: LinkedExtension[] }>(can('settings.manage') ? '/devices/extensions' : null);
  const closed = linked.error instanceof ApiError && linked.error.code === 'FEATURE_DISABLED';
  const count = linked.data?.extensions.length ?? 0;
  const now = { tone: 'good', text: t('way.now') } as const;
  return (
    <Panel title={t('way.title')} testId="order-ways">
      <ul className="sl-tools">
        <Way href="/orders?new=1" title={t('way.form')} hint={t('way.formHint')} state={now} />
        {skip === 'paste' ? null : <Way href="/inbox" title={t('way.paste')} hint={t('way.pasteHint')} state={now} />}
        <Way href="/imports" title={t('way.file')} hint={t('way.fileHint')} state={now} />
        <Way
          href={closed ? undefined : '/settings/extension'}
          title={t('way.chrome')}
          hint={t('way.chromeHint')}
          state={closed ? { tone: 'plain', text: t('way.closed') } : count ? { tone: 'good', text: t('way.linked', { n: num(count) }) } : { tone: 'brand', text: t('way.hand') }}
        />
        {soon.length ? (
          <Way title={t('way.auto')} hint={t('way.autoHint', { names: soon.map((code) => NAMES[code] || t('way.website')).join(', ') })} state={{ tone: 'plain', text: t('int.comingSoon') }} />
        ) : null}
      </ul>
    </Panel>
  );
}
