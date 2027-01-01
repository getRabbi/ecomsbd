
import { getSiteConfig, perRequest } from '@/lib/site-api';
import { requestAccessHref, signupHref, type SiteConfig } from '@/lib/site-config';
import { siteCopy, sitePath, type SiteLocale } from '@/lib/site-copy';
import { keepLastWords } from '@/lib/site-text';

import { FAQ } from './FAQ';
import { FeeTable } from './FeeTable';
import { FinalDoors } from './FinalDoors';
import { Glyph } from './glyphs';
import { HeroStack } from './HeroStack';
import { HomeRail, LiveStrip, RoleSwitch, ROLE_BOOT, TakaCalc } from './HomeLive';
import { creatorSignup, sellerSignup } from './links';
import { courierList, SectionHead } from './parts';
import type { FaqItem } from './prices';
import { SiteShell } from './SiteChrome';
import { StatusBadge } from './StatusBadge';
import s from './site.module.css';

/**
 * Site polish S4: ecomsbd.com (`/`, rewritten to `/ecomsbd`) and `/bn`, after
 * HomeDesktop/HomeMobile.dc.html. One page for two readers: a role switch
 * (`?role=` and the remembered choice, seller by default) swaps the copy that
 * differs; both versions are in the HTML and a script before first paint
 * picks one, so nothing jumps. Every status and count reads the site config.
 */

/** The Workstation door: a seller account, landing on the Workstation. */
const workstationSignup = (locale: SiteLocale) => signupHref('seller', locale, '/dashboard');

function Hero({ locale }: { locale: SiteLocale }) {
  const t = siteCopy[locale];
  const h = t.home2;
  const sides = [
    { role: 'seller' as const, cls: s.forSeller, copy: h.seller, cta: t.hero.seller.cta, href: sellerSignup(locale), alt: sitePath('/explore', locale) },
    { role: 'creator' as const, cls: s.forCreator, copy: h.creator, cta: t.hero.creator.cta, href: creatorSignup(locale), alt: sitePath('/deals', locale) },
  ];
  return (
    <section className={`${s.hero} ${s.hero2}`} aria-labelledby="hero-title">
      <div className={`${s.wrap} ${s.hero2Grid}`}>
        <div className={s.hero2Text}>
          <RoleSwitch label={h.roleLabel} seller={h.roleSeller} creator={h.roleCreator} />
          {/* One heading for the page: the role switch shows one of its two texts. */}
          <h1 className={s.h1} id="hero-title">
            {sides.map((side) => (
              <span key={side.role} className={side.cls}>
                {keepLastWords(side.copy.h1)}
              </span>
            ))}
          </h1>
          {sides.map((side) => (
            <div key={side.role} className={side.cls} data-hero-side={side.role}>
              <p className={s.heroSub}>{keepLastWords(side.copy.sub)}</p>
              <div className={s.heroCtas}>
                <a className={side.role === 'seller' ? s.btn : s.btnDark} href={side.href} data-cta={side.role} data-cta-pos="hero">
                  {side.cta}
                  <Glyph name="arrow" size={18} />
                </a>
                <a className={s.btnGhost} href={side.alt}>
                  {side.copy.cta2}
                </a>
              </div>
              <ul className={s.heroTrust}>
                {side.copy.trust.map((line) => (
                  <li key={line}>
                    <Glyph name="check" size={16} />
                    {line}
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
        <div className={s.heroObjectCol} data-hero-col="object">
          <HeroStack locale={locale} />
        </div>
      </div>
    </section>
  );
}

/**
 * HomeMobile: on phones the start button stays at the bottom while the page
 * scrolls (CSS sticky at the end of the page, so it settles above the footer
 * and never covers it). Hidden from 561 px, where the hero keeps its buttons.
 */
function StartBar({ locale }: { locale: SiteLocale }) {
  const t = siteCopy[locale];
  return (
    <div className={s.startBar}>
      <a className={`${s.btn} ${s.forSeller}`} href={sellerSignup(locale)} data-cta="seller" data-cta-pos="mobile_row">
        {t.hero.seller.cta}
        <Glyph name="arrow" size={18} />
      </a>
      <a className={`${s.btnDark} ${s.forCreator}`} href={creatorSignup(locale)} data-cta="creator" data-cta-pos="mobile_row">
        {t.hero.creator.cta}
        <Glyph name="arrow" size={18} />
      </a>
    </div>
  );
}

function Steps({ locale }: { locale: SiteLocale }) {
  const h = siteCopy[locale].home2;
  const list = (steps: readonly { title: string; body: string }[]) => (
    <ol className={s.steps2}>
      {steps.map((step, i) => (
        <li key={step.title} className={s.step2}>
          <span className={s.step2Num} aria-hidden="true">
            {i + 1}
          </span>
          <h3 className={s.h3}>{step.title}</h3>
          <p className={s.body}>{step.body}</p>
        </li>
      ))}
    </ol>
  );
  return (
    <section className={`${s.section} ${s.eager}`} aria-labelledby="steps-title" id="how">
      <div className={s.wrap}>
        <SectionHead eyebrow={h.stepsEyebrow} title={h.stepsTitle} lead={h.stepsLead} id="steps-title" />
        <div className={s.forSeller}>{list(h.sellerSteps)}</div>
        <div className={s.forCreator}>{list(h.creatorSteps)}</div>
        <p className={s.returnRule}>
          <Glyph name="check" size={18} />
          {h.returnRule}
        </p>
      </div>
    </section>
  );
}

function Founding({ locale, role }: { locale: SiteLocale; role: 'seller' | 'creator' }) {
  const t = siteCopy[locale];
  const f = t.home2.founding;
  return (
    <div className={s.founding} data-testid={`founding-${role}`}>
      <p className={s.eyebrow}>{f.eyebrow}</p>
      <h3 className={s.h3}>{role === 'seller' ? f.sellerTitle : f.creatorTitle}</h3>
      <p className={s.body}>{role === 'seller' ? f.sellerBody : f.creatorBody}</p>
      <div>
        {role === 'seller' ? (
          <a className={s.btn} href={sellerSignup(locale)} data-cta="seller" data-cta-pos="split">
            {t.hero.seller.cta}
          </a>
        ) : (
          <a className={s.btnDark} href={creatorSignup(locale)} data-cta="creator" data-cta-pos="split">
            {t.hero.creator.cta}
          </a>
        )}
      </div>
    </div>
  );
}

function Rail({ locale }: { locale: SiteLocale }) {
  const t = siteCopy[locale];
  const h = t.home2;
  const head = (r: { eyebrow: string; title: string }, id: string) => <SectionHead eyebrow={r.eyebrow} title={r.title} lead={h.railNote} id={id} />;
  return (
    <section className={`${s.section} ${s.toneBand}`} aria-label={h.railSeller.title}>
      <div className={`${s.wrap} ${s.railBox}`}>
        <HomeRail
          locale={locale}
          sellerHead={head(h.railSeller, 'rail-seller-title')}
          creatorHead={head(h.railCreator, 'rail-creator-title')}
          sellerFounding={<Founding locale={locale} role="seller" />}
          creatorFounding={<Founding locale={locale} role="creator" />}
          perDelivered={t.live.perDelivered}
          level={t.live.level}
          dealsHref={sitePath('/deals', locale)}
          creatorsHref={sitePath('/explore', locale)}
        />
      </div>
    </section>
  );
}

function Calc({ locale }: { locale: SiteLocale }) {
  const c = siteCopy[locale].home2.calc;
  return (
    <section className={`${s.section} ${s.toneDark}`} aria-labelledby="calc-title">
      <div className={`${s.wrap} ${s.calcGrid}`}>
        <div>
          <p className={s.eyebrow}>{c.eyebrow}</p>
          <h2 className={`${s.h2} ${s.forSeller}`} id="calc-title">
            {keepLastWords(c.sellerTitle)}
          </h2>
          <h2 className={`${s.h2} ${s.forCreator}`}>{keepLastWords(c.creatorTitle)}</h2>
          <p className={`${s.lead} ${s.forSeller}`}>{c.sellerSub}</p>
          <p className={`${s.lead} ${s.forCreator}`}>{c.creatorSub}</p>
        </div>
        <TakaCalc locale={locale} t={c} />
      </div>
    </section>
  );
}

const TRUST_GLYPHS = ['truck', 'lock', 'shield', 'scale'] as const;

function Trust({ locale }: { locale: SiteLocale }) {
  const h = siteCopy[locale].home2;
  return (
    <section className={s.section} aria-labelledby="trust-title" id="safe">
      <div className={s.wrap}>
        <SectionHead eyebrow={h.trustEyebrow} title={h.trustTitle} id="trust-title" />
        <ul className={s.trust4}>
          {h.trust.map((card, i) => (
            <li key={card.title} className={s.trustCard}>
              <span className={s.trustIcon} aria-hidden="true">
                <Glyph name={TRUST_GLYPHS[i] ?? 'check'} size={22} />
              </span>
              <h3 className={s.h3}>{card.title}</h3>
              <p className={s.body}>{card.body}</p>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

function WorkstationBand({ locale, config }: { locale: SiteLocale; config: SiteConfig }) {
  const w = siteCopy[locale].home2.ws;
  return (
    <section className={`${s.section} ${s.toneBand}`} aria-labelledby="ws-title">
      <div className={`${s.wrap} ${s.wsBand}`}>
        <div>
          <p className={s.eyebrow}>{w.eyebrow}</p>
          <h2 className={s.h2} id="ws-title">
            {keepLastWords(w.title)}
          </h2>
          <p className={s.lead}>{w.body.replace('{couriers}', courierList(config, locale))}</p>
        </div>
        <div>
          <a className={s.btnDark} href={workstationSignup(locale)} data-cta="seller" data-cta-pos="final">
            {w.cta}
            <Glyph name="arrow" size={18} />
          </a>
        </div>
      </div>
    </section>
  );
}

const COMING = ['campaign', 'direct', 'swarm', 'cpm'] as const;

function ComingNext({ locale, config }: { locale: SiteLocale; config: SiteConfig }) {
  const h = siteCopy[locale].home2;
  return (
    <section className={`${s.section} ${s.sectionTight}`} aria-labelledby="coming-title">
      <div className={`${s.wrap} ${s.coming}`}>
        <div>
          <p className={s.eyebrow}>{h.comingEyebrow}</p>
          <h2 className={s.h3} id="coming-title">
            {h.comingTitle}
          </h2>
        </div>
        <ul className={s.comingList}>
          {COMING.map((key) => (
            <li key={key}>
              {h.coming[key]} <StatusBadge value={config.status[key]} locale={locale} feature={key} />
            </li>
          ))}
        </ul>
        <a className={s.requestLink} href={requestAccessHref('campaign', locale)}>
          {h.comingAsk}
          <Glyph name="arrow" size={16} className={s.arrow} />
        </a>
      </div>
    </section>
  );
}

/** The home's six questions. */
export function homeFaq(locale: SiteLocale, config: SiteConfig): FaqItem[] {
  const t = siteCopy[locale].faq;
  return [
    t.start,
    config.money.escrow_live ? { q: t.pay.q, a: t.pay.escrow, payout: siteCopy[locale].payout.payEscrow } : { q: t.pay.q, a: t.pay.direct },
    t.returns,
    t.customers,
    { q: t.join.q, a: t.join.a },
    siteCopy[locale].home2.faqWorkstation,
  ];
}

export async function SiteHome({ locale }: { locale: SiteLocale }) {
  // Rendered per request (and cached at the edge), never baked in at build time.
  await perRequest();
  const config = await getSiteConfig();
  return (
    <SiteShell locale={locale} config={config} path="/">
      <HomeBody locale={locale} config={config} />
    </SiteShell>
  );
}

/** Everything between the header and the footer; the clock test draws it at any moment. */
export function HomeBody({ locale, config }: { locale: SiteLocale; config: SiteConfig }) {
  const h = siteCopy[locale].home2;
  return (
    <>
      <div className={s.home2} data-site-role="seller" suppressHydrationWarning>
        <script dangerouslySetInnerHTML={{ __html: ROLE_BOOT }} />
        <Hero locale={locale} />
        <LiveStrip
          locale={locale}
          label={h.live.label}
          deals={h.live.deals}
          creators={h.live.creators}
          couriersLabel={h.live.couriers}
          couriers={courierList(config, locale)}
        />
        <Steps locale={locale} />
        <Rail locale={locale} />
        <Calc locale={locale} />
        <Trust locale={locale} />
        <WorkstationBand locale={locale} config={config} />
        <FeeTable locale={locale} config={config} variant="home" />
        <ComingNext locale={locale} config={config} />
        <FAQ locale={locale} items={homeFaq(locale, config)} title={siteCopy[locale].faq.title} />
        <FinalDoors locale={locale} config={config} />
        <StartBar locale={locale} />
      </div>
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{
          __html: JSON.stringify({
            '@context': 'https://schema.org',
            '@graph': [
              {
                '@type': 'Organization',
                '@id': 'https://ecomsbd.com/#org',
                name: 'ecomsbd',
                url: 'https://ecomsbd.com/',
                logo: 'https://ecomsbd.com/brand/logo-mark.png',
              },
              {
                '@type': 'WebSite',
                '@id': 'https://ecomsbd.com/#site',
                name: 'ecomsbd',
                url: 'https://ecomsbd.com/',
                inLanguage: ['bn-BD', 'en'],
                publisher: { '@id': 'https://ecomsbd.com/#org' },
              },
            ],
          }),
        }}
      />
    </>
  );
}
