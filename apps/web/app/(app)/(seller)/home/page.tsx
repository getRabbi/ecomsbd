'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useEffect, useRef, useState } from 'react';

import { Icon } from '@/components/icons';
import { AccessStatus, GatedAction } from '@/components/network/Access';
import { FoundingRail } from '@/components/network/CreatorCards';
import { PageHeader } from '@/components/shell';
import site from '@/components/site/site.module.css';
import { DashboardPreview, PreviewChip } from '@/components/site/Specimens';
import { Card, Chip, ErrorState } from '@/components/ui';
import { useWorkspaceMode } from '@/components/WorkspaceMode';
import type { Access } from '@/lib/access';
import { showPlanUi } from '@/lib/access';
import { api } from '@/lib/api';
import type { CourierAccount } from '@/lib/couriers';
import type { HireView } from '@/lib/hire-work';
import type { ListingView } from '@/lib/market';
import type { ContractView } from '@/lib/market-deals';
import type { MoneySummary } from '@/lib/market-money';
import { workspaceKind } from '@/lib/me';
import { formatPaisa } from '@/lib/money';
import { percent } from '@/lib/network';
import { meGate, type NetworkAccess } from '@/lib/personas';
import {
  accessFeature,
  creatorResults,
  dealFeeSaving,
  hasResults,
  setupSteps,
  type StepKey,
} from '@/lib/seller-home';
import { useSession } from '@/lib/session';
import { parseSiteConfig } from '@/lib/site-config';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

const STEP_LABELS: Record<StepKey, { title: 'home.step.courier' | 'home.step.deal' | 'home.step.creator'; hint: 'home.step.courierHint' | 'home.step.dealHint' | 'home.step.creatorHint' }> = {
  courier: { title: 'home.step.courier', hint: 'home.step.courierHint' },
  deal: { title: 'home.step.deal', hint: 'home.step.dealHint' },
  creator: { title: 'home.step.creator', hint: 'home.step.creatorHint' },
};

/**
 * WP-S5: Seller Home, the first screen of a shop that started from the public
 * site with the creator network alone: a setup checklist, what creators have
 * done for the shop, and the business dashboard one free, reversible click
 * away. A Studio is sent to its own home; a FULL shop may open it too.
 *
 * WP "Two personas" (B3): a "Request network access" card while the shop is
 * not approved, and the creators to look at (browsing needs no approval).
 */
export default function SellerHomePage() {
  const { t, locale } = useSession();
  const { me, current, can, permissions } = useShop();
  const router = useRouter();
  const creator = workspaceKind(current ?? undefined) === 'CREATOR';
  useEffect(() => {
    if (creator) router.replace('/studio');
  }, [creator, router]);

  const known = permissions !== null && !creator;
  const market = me?.market_available === true;
  const hire = me?.hire_available === true;
  const marketView = known && market && can('market.view');

  const accounts = useApi<CourierAccount[]>(known ? '/couriers/accounts' : null);
  const listings = useApi<{ items: ListingView[] }>(marketView ? '/market/listings' : null);
  const contracts = useApi<{ items: ContractView[] }>(marketView ? '/market/contracts' : null);
  const hires = useApi<{ items: HireView[] }>(marketView && hire ? '/hires' : null);
  const money = useApi<MoneySummary>(marketView && can('money.view') ? '/market/money/summary' : null);
  const requests = useApi<{ items: { feature: string }[] }>(known ? '/early-access' : null);
  const access = useApi<Access>(known ? '/billing/entitlements' : null);
  const site = useApi<unknown>(known && market ? '/public/site-config' : null);
  const gate = meGate(me, market);
  const network = useApi<NetworkAccess>(known && gate !== 'open' ? '/network/access' : null);

  // The site's "Request access" link lands here with `?access=<feature>`.
  const [noted, setNoted] = useState(false);
  const [requestError, setRequestError] = useState<unknown>(null);
  const handled = useRef(false);
  const reloadRequests = requests.reload;
  useEffect(() => {
    if (!known || handled.current) return;
    handled.current = true;
    const feature = accessFeature(window.location.search);
    if (!feature) return;
    void api
      .post('/early-access', { feature })
      .then(() => {
        setNoted(true);
        reloadRequests();
      })
      .catch(setRequestError)
      .finally(() => router.replace('/home'));
  }, [known, reloadRequests, router]);

  const steps = setupSteps({
    couriers: accounts.data?.length ?? 0,
    market,
    listings: listings.data?.items.length ?? 0,
    contracts: contracts.data?.items.length ?? 0,
    hires: hires.data?.items.length ?? 0,
  });
  const done = steps.filter((step) => step.state === 'done').length;
  const results = creatorResults(money.data?.statements, contracts.data?.items ?? [], hires.data?.items.length ?? 0);
  const fees = site.data ? parseSiteConfig(site.data).fees : null;
  const saving = dealFeeSaving(fees, access.data?.plan, showPlanUi(access.data ?? null));

  if (creator) {
    return null;
  }

  return (
    <>
      <PageHeader title={t('home.title')} subtitle={t('home.subtitle')} />
      <div className="stack">
        {noted ? (
          <div className="notice notice--good" role="status">
            {t('home.accessNoted')}
          </div>
        ) : null}
        {requestError ? <ErrorState error={requestError} /> : null}
        {known && gate !== 'open' ? <AccessStatus gate={gate} reason={network.data?.reason} /> : null}

        <div className="grid2">
          <Card title={t('home.setupTitle')} hint={t('home.setupDone', { done, total: steps.length })}>
            <ul className="linklist" data-testid="home-setup">
              {steps.map((step) => {
                const label = STEP_LABELS[step.key];
                return (
                  <li key={step.key} className="homestep">
                    <span className={`homestep__mark homestep__mark--${step.state}`} aria-hidden="true">
                      {step.state === 'done' ? <Icon name="check" size={14} /> : null}
                    </span>
                    <span className="homestep__text">
                      <strong>{t(label.title)}</strong>
                      <span className="table__sub">{step.state === 'early' ? t('home.earlyHint') : t(label.hint)}</span>
                    </span>
                    {step.state === 'done' ? (
                      <Chip label={t('home.step.done')} tone="good" />
                    ) : step.state === 'early' ? (
                      step.key === 'deal' ? (
                        <GatedAction available={market} label={t('home.step.open')} href={step.href} />
                      ) : (
                        <Link href="/creators/explore" className="btn btn--sm">
                          {t('net.exploreCta')}
                        </Link>
                      )
                    ) : (
                      <Link href={step.href} className="btn btn--sm">
                        {t('home.step.open')}
                      </Link>
                    )}
                  </li>
                );
              })}
            </ul>
          </Card>

          <Card title={t('home.resultsTitle')}>
            {hasResults(results) ? (
              <div className="minitiles" data-testid="home-results">
                <Mini label={t('home.results.creators')} value={String(results.creators)} />
                <Mini label={t('home.results.payable')} value={formatPaisa(results.payablePaisa, { locale })} />
                <Mini label={t('home.results.paid')} value={formatPaisa(results.paidPaisa, { locale })} />
                {hire ? <Mini label={t('home.results.hires')} value={String(results.hires)} /> : null}
              </div>
            ) : (
              <p className="card__hint">{t('home.results.empty')}</p>
            )}
          </Card>
        </div>

        <FoundingRail />

        {saving ? (
          <Card
            title={t('home.upsellTitle')}
            actions={
              <Link href="/plans" className="btn btn--sm">
                {t('home.upsellCta')}
              </Link>
            }
          >
            <p className="card__hint" data-testid="home-upsell">
              {t('home.upsell', { from: percent(saving.fromBps, locale), to: percent(saving.toBps, locale) })}
            </p>
          </Card>
        ) : null}

        <BusinessCard />
      </div>
    </>
  );
}

/**
 * The business dashboard, one free and reversible click away. The picture is
 * the home page's own dashboard preview (the workspace's screen built from the
 * same parts, with sample data), labelled as a preview.
 */
function BusinessCard() {
  const { t, locale } = useSession();
  const { mode, canChange, busy, error, change } = useWorkspaceMode();
  if (mode === 'FULL') {
    return null;
  }
  return (
    <Card title={t('home.bizTitle')}>
      <div className="homebiz" data-testid="home-business">
        <p>{t('home.bizBody')}</p>
        <p className="table__sub">{t('home.bizNote')}</p>
        {error ? <ErrorState error={error} /> : null}
        <div>
          <button
            type="button"
            className="btn btn--primary"
            disabled={busy || !canChange}
            onClick={() => void change('FULL', '/dashboard?setup=business')}
          >
            {busy ? t('home.turningOn') : t('home.turnOn')}
          </button>
          {canChange ? null : <p className="table__sub">{t('mode.ownerOnly')}</p>}
        </div>
      </div>
      <div className={site.embed} lang={locale} data-testid="home-business-preview">
        <div className={site.screenLabel}>
          <PreviewChip locale={locale} shop />
        </div>
        <DashboardPreview locale={locale} />
      </div>
    </Card>
  );
}

function Mini({ label, value }: { label: string; value: string }) {
  return (
    <div className="mini">
      <span className="tile__label">{label}</span>
      <span className="mini__value">{value}</span>
    </div>
  );
}
