'use client';

import '@/lib/seller-register';
import '@/components/studio/studio.css';
import '../seller.css';
import Link from 'next/link';

import { PageHeader } from '@/components/shell';
import { Panel, Pill } from '@/components/studio/parts';
import type { StringKey } from '@/lib/i18n';
import { isComingSoon } from '@/lib/integrations';
import { allowed, TOOLS, visibleNav, type NavItem } from '@/lib/nav';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';

const HINT: Record<string, StringKey> = {
  '/returns': 's.tool.returns',
  '/network': 's.tool.risk',
  '/automation': 's.tool.auto',
  '/imports': 's.tool.import',
  '/integrations': 's.tool.connect',
  '/order-sources': 's.tool.sources',
  '/procurement': 's.tool.buying',
  '/forecasting': 's.tool.forecast',
  '/campaigns': 's.tool.campaigns',
  '/messaging': 's.tool.messages',
  '/reconciliation': 's.tool.match',
  '/money/receivables': 's.tool.cash',
  '/money/payouts': 's.tool.payouts',
  '/expenses': 's.tool.expenses',
  '/settings/delivery': 's.tool.delivery',
  '/settings/features': 's.tool.features',
  '/settings/autopilot': 's.tool.autopilot',
  '/settings/voice': 's.tool.voice',
  '/settings/sms': 's.tool.sms',
  '/settings/risk-provider': 's.tool.riskProvider',
  '/settings/extension': 's.tool.extension',
  '/developers': 's.tool.developers',
};

/** Tools with nothing to use in them yet: the launch gate holds all they do. */
const SOON: ReadonlySet<string> = new Set(isComingSoon('CUSTOM_WEBSITE') ? ['/order-sources'] : []);

/** A tool's name and what it is for. A tool this person's role cannot open is not offered. */
export function ToolLinks({ items }: { items: NavItem[] }) {
  const { t } = useSession();
  const { permissions } = useShop();
  return (
    <ul className="sl-tools">
      {allowed(items, permissions).map((tool) => (
        <li key={tool.href}>
          <span className="sl-way">
            <Link href={tool.href}>{t(tool.labelKey)}</Link>
            {SOON.has(tool.href) ? <Pill tone="plain">{t('int.comingSoon')}</Pill> : null}
          </span>
          {HINT[tool.href] ? <small>{t(HINT[tool.href]!)}</small> : null}
        </li>
      ))}
    </ul>
  );
}

/** "More tools" (D21): everything the Workstation has beside its nine menu lines. */
export function Tools() {
  const { t } = useSession();
  const { permissions } = useShop();
  return (
    <>
      <PageHeader title={t('nav.moreTools')} subtitle={t('s.tool.sub')} />
      <div className="content">
        <div className="sf-page">
          {visibleNav(TOOLS, permissions).map((group) => (
            <Panel key={group.labelKey} title={t(group.labelKey)}>
              <ToolLinks items={group.items} />
            </Panel>
          ))}
          <p className="sf-soft">
            <Link className="sf-link" href="/creators/account">
              {t('s.tool.settings')}
            </Link>
          </p>
        </div>
      </div>
    </>
  );
}
