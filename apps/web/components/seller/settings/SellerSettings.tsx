'use client';

import '@/lib/seller-register';
import '@/components/studio/studio.css';
import '../seller.css';
import dynamic from 'next/dynamic';
import Link from 'next/link';
import { useEffect, useState } from 'react';

import { useLiteGlass } from '@/components/AccountParts';
import { PageHeader } from '@/components/shell';
import { Holding, Panel, Pill, useAddress, useSums, type PillTone } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import { WhenNear } from '@/components/WhenNear';
import { percentToBps } from '@/lib/app-settings';
import type { DeliveryRules } from '@/lib/delivery-rules';
import { mayEditShopProfile } from '@/lib/features';
import { pct } from '@/lib/fees';
import type { StringKey } from '@/lib/i18n';
import type { MarketSettings } from '@/lib/market';
import { verificationState, type NetworkAccess } from '@/lib/personas';
import { planName, type CreditBalance, type Credits, type PlanOptions } from '@/lib/plans';
import { groupOf, hourOf, isQuiet, mutedAfter, NIGHT, panelOf, SETTINGS_GROUPS, type SettingsGroup, type SettingsPanel } from '@/lib/seller-settings';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

import { SetRow, SetText, Toggle, useSaved } from './rows';

const SettingsPanels = dynamic(() => import('./panels').then((m) => m.SettingsPanels), { ssr: false });

/**
 * Settings (Settings.dc.html, PhoneSettings.dc.html, D22): one page for the seller's app and
 * the Workstation. Every line is a setting that exists; what is far down is read when the
 * reader comes near it.
 */
export function SellerSettings() {
  const { t } = useSums();
  const { params, go, close } = useAddress();
  const asked = groupOf(params.get('s'));
  const panel = panelOf(params.get('edit'), params.get('s'));
  const [at, setAt] = useState<SettingsGroup>(asked ?? 'work');
  // A link to a group (an old address, a notice) opens the page there.
  useEffect(() => {
    if (asked && asked !== 'work') document.getElementById(`set-${asked}`)?.scrollIntoView();
  }, [asked]);
  useEffect(() => {
    const seen = new IntersectionObserver(
      (entries) => {
        const top = entries.find((entry) => entry.isIntersecting);
        if (top) setAt(top.target.id.slice(4) as SettingsGroup);
      },
      { rootMargin: '-20% 0px -70% 0px' },
    );
    for (const group of SETTINGS_GROUPS) {
      const node = document.getElementById(`set-${group}`);
      if (node) seen.observe(node);
    }
    return () => seen.disconnect();
  }, []);
  return (
    <>
      <PageHeader title={t('nav.settings')} subtitle={t('s.set.sub')} />
      <div className="content">
        <div className="sf-page sl-settings" data-testid="settings-network">
          <nav aria-label={t('s.set.groups')}>
            {SETTINGS_GROUPS.map((group) => (
              <a key={group} href={`#set-${group}`} aria-current={group === at ? 'true' : undefined} onClick={() => setAt(group)}>
                {t(`s.set.g.${group}`)}
              </a>
            ))}
          </nav>
          <div className="sl-settings__groups">
            <WorkAndOrders between={<PlanGroup />} open={(what) => go({ edit: what }, 'push')} />
            <WhenNear fallback={<Holding height={420} />}>
              <AlertsGroup />
            </WhenNear>
            <WhenNear fallback={<Holding height={200} />}>
              <PeopleGroup />
            </WhenNear>
            <AccountGroup open={(what) => go({ edit: what }, 'push')} />
          </div>
        </div>
      </div>
      {panel ? <SettingsPanels panel={panel} onClose={() => (params.get('edit') ? close('edit') : go({ s: null }, 'replace'))} /> : null}
    </>
  );
}

type Open = (panel: SettingsPanel) => void;

/** "Working with creators" and "Order page" are one answer of the server; Plan stands between them. */
function WorkAndOrders({ between, open }: { between: React.ReactNode; open: Open }) {
  const { t, money, num } = useSums();
  const { me, can } = useShop();
  const editable = mayEditShopProfile(me, can);
  const settings = useSaved<MarketSettings>('/market/settings');
  const rules = useApi<DeliveryRules>(can('settings.manage') ? '/shop/delivery-rules' : null);
  const data = settings.data;
  const usual = data?.default_terms?.rate_bps;
  const goes = (['MESSENGER', 'WHATSAPP'] as const).find((one) => one === data?.default_destination) ?? 'FORM';
  const [choosing, setChoosing] = useState<'MESSENGER' | 'WHATSAPP' | null>(null);
  // A choice that needs a page or a number is saved together with it.
  const needs = choosing ?? (goes === 'FORM' ? null : goes);
  return (
    <>
      <Panel title={t('s.set.g.work')} id="set-work">
        {settings.error ? <ErrorState error={settings.error} onRetry={settings.reload} /> : null}
        {!data && !settings.error ? <Holding height={210} /> : null}
        {data ? (
          <>
            <SetRow title={t('s.set.usual')} hint={t('s.set.usualHint')} testId="settings-deal-defaults">
              <SetText
                value={usual ? String(usual / 100) : '10'}
                label={t('s.set.usual')}
                suffix="%"
                inputMode="decimal"
                disabled={!editable || settings.busy}
                check={(text) => percentToBps(text) !== null}
                onSave={(text) => settings.change({ default_terms: { basis: 'PERCENT', rate_bps: percentToBps(text)! } as MarketSettings['default_terms'] })}
              />
            </SetRow>
            <SetRow title={t('s.set.start')} hint={t('s.set.startHint')}>
              <Toggle on={data.default_deal_mode !== 'APPROVAL'} label={t('s.set.start')} disabled={!editable || settings.busy} onChange={(on) => void settings.change({ default_deal_mode: on ? 'OPEN' : 'APPROVAL' })} testId="settings-deal-mode" />
            </SetRow>
            <SetRow
              title={t('s.set.note')}
              hint={t('s.set.noteHint')}
              below={<SetText value={data.payout_note ?? ''} label={t('s.set.note')} maxLength={300} disabled={!editable || settings.busy} placeholder={t('s.set.noteExample')} check={() => true} onSave={(text) => settings.change({ payout_note: text })} />}
              testId="settings-paying"
            />
            {editable ? null : <p className="sf-soft">{t('s.set.ask')}</p>}
            {settings.said}
          </>
        ) : null}
      </Panel>
      {between}
      <Panel title={t('s.set.g.orders')} id="set-orders">
        {!data && !settings.error ? <Holding height={210} /> : null}
        {data ? (
          <SetRow
            title={t('s.set.links')}
            hint={t(`s.set.goes.${choosing ?? goes}.hint`)}
            below={
              needs === 'MESSENGER' ? (
                <SetText
                  key="page"
                  value={data.messenger_page_ref ?? ''}
                  label={t('s.set.pageName')}
                  placeholder={t('s.set.pageName')}
                  maxLength={80}
                  disabled={!editable || settings.busy}
                  onSave={async (text) => {
                    const saved = await settings.change({ messenger_page_ref: text, default_destination: 'MESSENGER' });
                    if (saved) setChoosing(null);
                    return saved;
                  }}
                />
              ) : needs === 'WHATSAPP' ? (
                <SetText
                  key="number"
                  value=""
                  type="tel"
                  inputMode="tel"
                  label={t(data.whatsapp_set ? 's.shop.phoneSet' : 's.shop.phone')}
                  placeholder={t(data.whatsapp_set ? 's.set.newNumber' : 's.shop.phone')}
                  maxLength={20}
                  disabled={!editable || settings.busy}
                  onSave={async (text) => {
                    const saved = await settings.change({ whatsapp_number: text, default_destination: 'WHATSAPP' }, { whatsapp_set: true, default_destination: 'WHATSAPP' });
                    if (saved) setChoosing(null);
                    return saved;
                  }}
                />
              ) : null
            }
          >
            <select
              className="sf-input"
              aria-label={t('s.set.links')}
              value={choosing ?? goes}
              disabled={!editable || settings.busy}
              onChange={(event) => {
                const next = event.target.value as 'FORM' | 'MESSENGER' | 'WHATSAPP';
                const missing = (next === 'MESSENGER' && !data.messenger_page_ref) || (next === 'WHATSAPP' && !data.whatsapp_set);
                setChoosing(missing ? next : null);
                if (!missing) void settings.change({ default_destination: next });
              }}
              data-testid="settings-links"
            >
              {(['FORM', 'MESSENGER', 'WHATSAPP'] as const).map((one) => (
                <option key={one} value={one}>
                  {t(`s.set.goes.${one}`)}
                </option>
              ))}
            </select>
          </SetRow>
        ) : null}
        {rules.data ? (
          <SetRow title={t('s.set.delivery')} hint={t('s.set.deliveryHint', { inside: money(rules.data.inside_dhaka_charge_paisa), outside: money(rules.data.outside_dhaka_charge_paisa) })}>
            <Link className="sf-btn" href="/settings/delivery" aria-label={`${t('s.set.edit')}: ${t('s.set.delivery')}`}>
              {t('s.set.edit')}
            </Link>
          </SetRow>
        ) : null}
        <SetRow title={t('s.set.shop')} hint={t('s.set.shopHint')}>
          <button type="button" className="sf-btn" onClick={() => open('shop')} aria-label={`${t('s.set.edit')}: ${t('s.set.shop')}`} data-testid="settings-shop">
            {t('s.set.edit')}
          </button>
        </SetRow>
        {data ? (
          <SetRow title={t('s.set.public')} hint={data.public_page_enabled && data.public_slug ? num(`ecomsbd.com/shop/${data.public_slug}`) : t('s.set.publicOff')}>
            <button type="button" className="sf-btn" onClick={() => open('page')} aria-label={`${t('s.set.edit')}: ${t('s.set.public')}`} data-testid="settings-public">
              {t('s.set.edit')}
            </button>
          </SetRow>
        ) : null}
        <SetRow title={t('s.set.tools')} hint={t('s.set.toolsHint')}>
          <Link className="sf-btn" href="/dashboard/tools" aria-label={`${t('s.set.open')}: ${t('s.set.tools')}`} data-testid="settings-tools">
            {t('s.set.open')}
          </Link>
        </SetRow>
      </Panel>
    </>
  );
}

/** "31 of 50 SMS", "120 SMS left" when bought ones count too, nothing where nothing is counted. */
function useUsed() {
  const { t } = useSums();
  return (row: CreditBalance): string => {
    const what = row.kind === 'SMS' ? 'sms' : 'calls';
    const { included, used } = row.sources.plan;
    if (!row.metered) return t(`s.set.free.${what}`);
    return included ? t(`s.set.used.${what}`, { n: used, all: included }) : t(`s.set.left.${what}`, { n: row.total_left ?? 0 });
  };
}

function PlanGroup() {
  const { t, locale, num } = useSums();
  const { can, permissions } = useShop();
  const owner = can('billing.manage');
  const options = useApi<PlanOptions>(owner ? '/billing/plan-options' : null);
  const credits = useApi<Credits>(owner ? '/billing/credits' : null);
  const used = useUsed();
  const mine = options.data?.plans.find((plan) => plan.code === options.data?.current.plan);
  return (
    <Panel title={t('s.set.g.plan')} id="set-plan">
      {permissions && !owner ? <p className="sf-soft">{t('s.plan.owner')}</p> : null}
      {options.error && !options.data ? <ErrorState error={options.error} onRetry={options.reload} /> : null}
      {owner && !options.data && !options.error ? <Holding height={130} /> : null}
      {mine ? (
        <SetRow title={t('s.set.plan', { plan: planName(mine, locale) })} hint={t('s.set.fee', { rate: pct(mine.seller_fee_bps, locale) })} testId="settings-plan">
          <Link className="sf-btn sf-btn--main" href="/creators/plan">
            {t('s.set.compare')}
          </Link>
        </SetRow>
      ) : null}
      {credits.data ? (
        <SetRow title={t('s.set.credits')} hint={credits.data.credits.map(used).join(', ')}>
          <Link className="sf-btn" href="/creators/plan#top-up">
            {t('s.set.buyMore')}
          </Link>
        </SetRow>
      ) : null}
    </Panel>
  );
}

interface Preferences {
  push_enabled: boolean;
  sms_enabled: boolean;
  muted_categories: string[];
  categories: string[];
  quiet_hours_start: number | null;
  quiet_hours_end: number | null;
  push_transport_available: boolean;
}

/** What this person is told, and where. There is no e-mail channel for notices, so none is shown. */
function AlertsGroup() {
  const { t, num } = useSums();
  const prefs = useSaved<Preferences>('/account/notification-preferences');
  const data = prefs.data;
  const quiet = data ? isQuiet(data.quiet_hours_start, data.quiet_hours_end) : false;
  const say = (hour: number) => {
    const at = hourOf(hour);
    return t(`s.set.hour.${at.part}`, { h: num(at.hour) });
  };
  return (
    <Panel title={t('s.set.g.alerts')} id="set-alerts" testId="settings-alerts">
      {prefs.error ? <ErrorState error={prefs.error} onRetry={prefs.reload} /> : null}
      {!data && !prefs.error ? <Holding height={360} /> : null}
      {data ? (
        <>
          <SetRow title={t('s.set.push')} hint={t(data.push_transport_available ? 's.set.pushHint' : 's.set.pushOff')}>
            {data.push_transport_available ? <Toggle on={data.push_enabled} label={t('s.set.push')} onChange={(on) => void prefs.change({ push_enabled: on })} testId="settings-push" /> : null}
          </SetRow>
          <SetRow title={t('s.set.sms')} hint={t('s.set.smsHint')}>
            <Toggle on={data.sms_enabled} label={t('s.set.sms')} onChange={(on) => void prefs.change({ sms_enabled: on })} testId="settings-sms" />
          </SetRow>
          <SetRow title={t('s.set.quiet')} hint={quiet ? t('s.set.quietFrom', { from: say(data.quiet_hours_start!), to: say(data.quiet_hours_end!) }) : t('s.set.quietHint')} below={quiet ? <Hours data={data} say={say} change={prefs.change} /> : null}>
            <Toggle on={quiet} label={t('s.set.quiet')} onChange={(on) => void prefs.change(on ? NIGHT : { quiet_hours_start: null, quiet_hours_end: null })} testId="settings-quiet" />
          </SetRow>
          <h3 className="sl-settings__sub">{t('s.set.tell')}</h3>
          {data.categories.map((category) => (
            <SetRow key={category} title={t(catKey(category, t))}>
              <Toggle on={!data.muted_categories.includes(category)} label={t(catKey(category, t))} onChange={(on) => void prefs.change({ muted_categories: mutedAfter(data.muted_categories, category, on) })} testId={`settings-cat-${category}`} />
            </SetRow>
          ))}
          {prefs.said}
        </>
      ) : null}
    </Panel>
  );
}

/** Our words for a kind of notice; one this page does not know yet keeps the general name. */
function catKey(category: string, t: (key: StringKey) => string): StringKey {
  const key = `s.set.cat.${category}` as StringKey;
  return t(key) === key ? (`notif.cat.${category}` as StringKey) : key;
}

function Hours({ data, say, change }: { data: Preferences; say: (hour: number) => string; change: (body: Partial<Preferences>) => Promise<boolean> }) {
  const { t } = useSums();
  return (
    <div className="sl-settings__hours">
      {(['quiet_hours_start', 'quiet_hours_end'] as const).map((key) => (
        <label key={key} className="sf-field">
          <span>{t(key === 'quiet_hours_start' ? 's.set.from' : 's.set.to')}</span>
          <select className="sf-input" value={data[key] ?? 0} onChange={(event) => void change({ [key]: Number(event.target.value) })}>
            {Array.from({ length: 24 }, (_, hour) => (
              <option key={hour} value={hour}>
                {say(hour)}
              </option>
            ))}
          </select>
        </label>
      ))}
    </div>
  );
}

interface Person {
  user_id: string;
  role: string;
  is_active: boolean;
  masked_phone: string | null;
  display_name: string | null;
  is_self: boolean;
}

/** Roles of the first version still arrive from old rows. */
const ROLE: Record<string, string> = { PACKER: 'ORDER_OPERATOR', ACCOUNTANT: 'FINANCE' };

function PeopleGroup() {
  const { t, num } = useSums();
  const { can } = useShop();
  const manage = can('team.manage');
  const team = useApi<Person[]>('/team');
  return (
    <Panel title={t('s.set.g.people')} id="set-people">
      {team.error && !team.data ? <ErrorState error={team.error} onRetry={team.reload} /> : null}
      {!team.data && !team.error ? <Holding height={140} /> : null}
      {(team.data ?? [])
        .filter((person) => person.is_active)
        .map((person) => {
          const role = ROLE[person.role] ?? person.role;
          return (
            <SetRow
              key={person.user_id}
              title={person.display_name ?? num(person.masked_phone ?? '')}
              hint={[person.is_self ? t('s.set.you') : null, t(role === 'OWNER' ? 's.set.owner' : (`team.roleHint.${role}` as StringKey))].filter(Boolean).join(', ')}
            >
              {manage && !person.is_self && role !== 'OWNER' ? (
                <Link className="sf-btn" href="/team" aria-label={`${t('s.set.edit')}: ${person.display_name ?? ''}`}>
                  {t('s.set.edit')}
                </Link>
              ) : null}
            </SetRow>
          );
        })}
      <Link className="sf-btn sl-settings__add" href="/team" data-testid="settings-team">
        {t(manage ? 's.set.addPerson' : 's.set.seeTeam')}
      </Link>
    </Panel>
  );
}

const VERIFY_TONE: Record<ReturnType<typeof verificationState>, PillTone> = { VERIFIED: 'good', IN_REVIEW: 'wait', NEEDS_CHANGES: 'bad', NOT_SUBMITTED: 'plain' };

function AccountGroup({ open }: { open: Open }) {
  const { t, locale, num } = useSums();
  const { session, setLocale, signOut } = useSession();
  const { me } = useShop();
  const access = useApi<NetworkAccess>('/network/access');
  const [lite, setLite] = useLiteGlass();
  const state = access.data ? verificationState(access.data) : null;
  const button = (what: SettingsPanel, text: StringKey, about: StringKey) => (
    <button type="button" className="sf-btn" onClick={() => open(what)} aria-label={`${t(text)}: ${t(about)}`} data-testid={`settings-${what}`}>
      {t(text)}
    </button>
  );
  return (
    <Panel title={t('s.set.g.account')} id="set-account">
      <SetRow title={t('acct.language')} hint={locale === 'bn' ? 'বাংলা' : 'English'}>
        <button type="button" className="sf-btn" lang={locale === 'bn' ? 'en' : 'bn'} onClick={() => setLocale(locale === 'bn' ? 'en' : 'bn')} data-testid="settings-language">
          {locale === 'bn' ? 'English' : 'বাংলা'}
        </button>
      </SetRow>
      <SetRow title={t('s.set.me')} hint={[me?.display_name, me?.masked_phone ? num(me.masked_phone) : null, session?.user.email].filter(Boolean).join(', ')}>
        {button('me', 's.set.edit', 's.set.me')}
      </SetRow>
      <SetRow title={t('s.set.verify')} hint={state ? <Pill tone={VERIFY_TONE[state]}>{t(`net.v.${state}` as StringKey)}</Pill> : null}>
        {button('verify', 's.set.open', 's.set.verify')}
      </SetRow>
      <SetRow title={t('s.set.security')} hint={t('s.set.securityHint')}>
        {button('security', 's.set.open', 's.set.security')}
      </SetRow>
      <SetRow title={t('s.set.lite')} hint={t('s.set.liteHint')}>
        <Toggle on={lite} label={t('s.set.lite')} onChange={setLite} testId="settings-kom" />
      </SetRow>
      <SetRow title={t('s.set.data')} hint={t('s.set.dataHint')}>
        {button('data', 's.set.open', 's.set.data')}
      </SetRow>
      <button type="button" className="sf-btn sl-settings__add" onClick={() => void signOut()}>
        {t('auth.signOut')}
      </button>
    </Panel>
  );
}
