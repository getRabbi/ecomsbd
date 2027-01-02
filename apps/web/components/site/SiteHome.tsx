import Link from 'next/link';

import { courierName } from '@/lib/couriers';
import { taka } from '@/lib/fees';
import { homeWords, type HomeWords } from '@/lib/home-words';
import { getSiteConfig, perRequest } from '@/lib/site-api';
import { siteCouriers, type SiteConfig } from '@/lib/site-config';
import { EARN_PAISA, PARCEL } from '@/lib/site-home';
import { LEGAL, listWords, siteCopy, sitePath, type SiteLocale } from '@/lib/site-copy';
import { keepLastWords } from '@/lib/site-text';
import { siteWords } from '@/lib/site-words';

import { Glyph } from './glyphs';
import { Endings, FeeGlance, LiveStrip, MoneyDays, MonthCalc, ROLE_BOOT, RoleSwitch, Settled } from './HomeLive';
import { creatorSignup, sellerSignup } from './links';
import { FaqList, PriceText, type FaqItem } from './prices';
import { SiteShell } from './SiteChrome';
import h from './home.module.css';

/**
 * ecomsbd.com (`/`) and `/bn`, after the final design (Main, HomeCreator and the phones).
 * One page for two readers: the switch (`?role=`, then the remembered choice, else the seller)
 * swaps the words marked `data-for`. Both are in the HTML and a script before the first paint
 * picks one, so nothing jumps; without a script both are there to read.
 */

const READERS = ['seller', 'creator'] as const;
type Reader = (typeof READERS)[number];

/** AVIF with a JPEG behind it; the size is set, and only the first picture loads at once. */
function Picture({ name, alt = '', width, height, first }: { name: string; alt?: string; width: number; height: number; first?: boolean }) {
  return (
    <picture>
      <source srcSet={`/site/${name}.avif`} type="image/avif" />
      <img src={`/site/${name}.jpg`} alt={alt} width={width} height={height} decoding="async" {...(first ? { fetchPriority: 'high' as const } : { loading: 'lazy' as const })} />
    </picture>
  );
}

/** "Steadfast, Pathao and RedX", or "your courier" when none is known. */
function courierNames(config: SiteConfig, locale: SiteLocale): string {
  const names = siteCouriers(config).map((code) => courierName(code));
  return names.length ? listWords(names, locale) : siteCopy[locale].nav.yourCourier;
}

const signup = { seller: sellerSignup, creator: creatorSignup };

function Hero({ locale, t, couriers }: { locale: SiteLocale; t: HomeWords; couriers: string }) {
  const words = siteWords[locale].menu;
  const cta = { seller: words.sellerCta, creator: words.creatorCta };
  const earn = taka(EARN_PAISA, locale);
  const price = taka(PARCEL.pricePaisa, locale);
  const order = t.order;
  return (
    <section className={h.hero} aria-labelledby="hero-title">
      <div className={`${h.wrap} ${h.heroGrid}`}>
        <div className={h.heroText}>
          <RoleSwitch t={t.role} />
          {/* One heading for the page: the switch shows one of its two texts. */}
          <h1 className={h.h1} id="hero-title">
            {READERS.map((reader) => (
              <span key={reader} data-for={reader}>
                {keepLastWords(t.hero[reader].h1)}
              </span>
            ))}
          </h1>
          {READERS.map((reader) => (
            <p key={reader} className={h.sub} data-for={reader}>
              {keepLastWords(t.hero[reader].sub)}
            </p>
          ))}
          <div className={h.ctas}>
            {READERS.map((reader) => (
              <a key={reader} className={h.go} href={signup[reader](locale)} data-cta={reader} data-cta-pos="hero" data-for={reader}>
                {cta[reader]}
              </a>
            ))}
            <a className={h.see} href="#route">
              {t.hero.see}
            </a>
          </div>
          <p className={h.note} data-for="seller">
            {t.hero.seller.note.replace('{couriers}', couriers)}
          </p>
          <p className={h.note} data-for="creator">
            <PriceText text={t.hero.creator.note} payout={t.hero.creator.notePayout} />
          </p>
        </div>
        <div className={h.order} role="img" aria-label={order.label.replace('{earn}', earn)}>
          <div className={h.video}>
            <Picture name="maya" width={312} height={468} first />
            <span className={h.example}>{siteWords[locale].example}</span>
            <div className={h.product}>
              <Picture name="bag" width={54} height={54} />
              <span>
                <strong>{order.product.replace('{price}', price)}</strong>
                <span className={h.wide}>{order.code}</span>
                <span className={h.narrow}>{order.delivered}</span>
              </span>
              <span className={`${h.narrow} ${h.earned}`}>
                <strong>{earn}</strong>
                {READERS.map((reader) => (
                  <span key={reader} data-for={reader}>
                    {order[reader].who}
                  </span>
                ))}
              </span>
            </div>
          </div>
          <ol className={h.slip}>
            <li>
              <i />
              <span>
                <strong>{order.step1}</strong>
                <span>{order.step1Line}</span>
              </span>
            </li>
            <li>
              <i />
              <span>
                <strong>{order.step2}</strong>
                <span>{order.step2Line}</span>
              </span>
            </li>
            {READERS.map((reader) => (
              <li key={reader} data-for={reader}>
                <span>{order[reader].who}</span>
                <strong>{earn}</strong>
                <span>{order[reader].back}</span>
                <span>{order[reader].backValue}</span>
              </li>
            ))}
          </ol>
        </div>
      </div>
    </section>
  );
}

/** What else each reader gets: three cards with an example in each (the words alone on a phone). */
function More({ locale, t }: { locale: SiteLocale; t: HomeWords['more'] }) {
  const money = (amount: number) => taka(amount * 100, locale);
  const number = (value: string) => (locale === 'bn' ? value.replace(/\d/g, (d) => '০১২৩৪৫৬৭৮৯'[Number(d)]!) : value);
  const { seller, creator } = t;
  const head = (card: { title: string; line: string }, escrow?: string) => (
    <div>
      <h3>{card.title}</h3>
      <p>{escrow ? <Settled direct={<PriceText text={card.line} />} escrow={<PriceText text={escrow} />} /> : card.line}</p>
    </div>
  );
  const payments = (label: string, rows: { name: string; line: string }[], amounts: number[]) => (
    <ul className={h.inset} aria-label={label}>
      {rows.map((row, i) => (
        <li key={row.line}>
          <span>
            <strong>{row.name}</strong>
            <span className={i ? h.good : undefined}>{row.line}</span>
          </span>
          <b>{money(amounts[i]!)}</b>
        </li>
      ))}
    </ul>
  );
  return (
    <section className={`${h.wrap} ${h.block}`} aria-label={`${seller.title} / ${creator.title}`}>
      <div data-for="seller">
        <h2 className={h.h2}>{seller.title}</h2>
        <div className={h.cards}>
          <article>
            {head(seller.cards[0]!)}
            <ul className={h.inset} aria-label={seller.creators}>
              {seller.people.map((person, i) => (
                <li key={person.name}>
                  <Picture name={i ? 'farah' : 'maya-small'} width={50} height={50} />
                  <span>
                    <strong>{person.name}</strong>
                    <span>{person.line}</span>
                  </span>
                  <em>{person.value}</em>
                </li>
              ))}
            </ul>
          </article>
          <article>
            {head(seller.cards[1]!)}
            <dl className={`${h.inset} ${h.numbers}`} aria-label={seller.today}>
              <div>
                <dt>{seller.newOrders}</dt>
                <dd>{number('14')}</dd>
              </div>
              <div>
                <dt>{seller.toPack}</dt>
                <dd>{number('8')}</dd>
              </div>
              <div>
                <dt>{seller.cash}</dt>
                <dd>{money(38_200)}</dd>
              </div>
            </dl>
          </article>
          <article>
            {head(seller.cards[2]!, seller.escrowPay)}
            {payments(seller.list, seller.pay, [972, 336])}
          </article>
        </div>
      </div>
      <div data-for="creator">
        <h2 className={h.h2}>{creator.title}</h2>
        <div className={h.cards}>
          <article>
            {head(creator.cards[0]!)}
            <div className={`${h.inset} ${h.deal}`}>
              <Picture name="kurti" width={320} height={128} />
              <p>
                <span>{creator.product}</span>
                <strong>{creator.earn.replace('{amount}', money(174))}</strong>
              </p>
            </div>
          </article>
          <article>
            {head(creator.cards[1]!)}
            <div className={`${h.inset} ${h.link}`}>
              <p>ecomsbd.com/go/MAYA10</p>
              <dl className={h.numbers} aria-label={creator.numbers}>
                <div>
                  <dt>{creator.clicks}</dt>
                  <dd>{number('352')}</dd>
                </div>
                <div>
                  <dt>{creator.orders}</dt>
                  <dd>{number('16')}</dd>
                </div>
                <div>
                  <dt>{creator.arrived}</dt>
                  <dd>{number('12')}</dd>
                </div>
              </dl>
            </div>
          </article>
          <article>
            {head(creator.cards[2]!, creator.escrowPay)}
            {payments(creator.list, creator.pay, [912, 336])}
          </article>
        </div>
      </div>
    </section>
  );
}

function Rules({ t }: { t: HomeWords['rules'] }) {
  const rule = (words: { title: string; line: string }) => (
    <>
      <strong>{words.title}</strong> <span>{words.line}</span>
    </>
  );
  return (
    <section className={`${h.wrap} ${h.block} ${h.aside}`} aria-labelledby="rules-title" id="safe">
      <h2 className={h.h2} id="rules-title">
        {t.title}
      </h2>
      <ol className={h.rules}>
        {t.list.map((words) => (
          <li key={words.title}>{rule(words)}</li>
        ))}
        <li>
          <Settled direct={rule(t.direct)} escrow={rule(t.escrow)} />
        </li>
      </ol>
    </section>
  );
}

/** The questions, two of them only for their reader. */
export function homeFaq(locale: SiteLocale, config: SiteConfig): FaqItem[] {
  const t = homeWords[locale].faq;
  return [
    t.start,
    { ...t.paySeller, reader: 'seller' },
    { ...t.payCreator, reader: 'creator' },
    t.late,
    { q: t.couriers.q, a: t.couriers.a.replace('{couriers}', courierNames(config, locale)) },
    t.workstation,
    t.both,
  ];
}

function Questions({ locale, config, t }: { locale: SiteLocale; config: SiteConfig; t: HomeWords['faq'] }) {
  return (
    <section className={`${h.wrap} ${h.block} ${h.aside}`} aria-labelledby="faq-title" id="faq">
      <div>
        <h2 className={h.h2} id="faq-title">
          {t.title}
        </h2>
        <p>
          {t.else}{' '}
          <Link prefetch={false} href={LEGAL.support[locale]} data-faq-support="">
            {t.support}
          </Link>
        </p>
      </div>
      <div className={h.faq}>
        <FaqList items={homeFaq(locale, config)} icon={<Glyph name="plus" size={20} />} />
      </div>
    </section>
  );
}

function Doors({ locale, t }: { locale: SiteLocale; t: HomeWords['doors'] }) {
  return (
    <section className={`${h.wrap} ${h.block} ${h.doors}`} aria-label={t.label}>
      {READERS.map((reader: Reader) => (
        <article key={reader} data-door={reader}>
          <div>
            <h2>{t[reader].title}</h2>
            <p>{t[reader].line}</p>
            <a href={signup[reader](locale)} data-cta={reader} data-cta-pos="final">
              {t[reader].cta}
            </a>
          </div>
          <Picture name={reader === 'seller' ? 'arif' : 'samira'} width={210} height={236} />
        </article>
      ))}
    </section>
  );
}

/**
 * On a phone the start button stays at the bottom while the page scrolls (sticky at the end of
 * the page, so it settles above the footer and never covers it).
 */
function StartBar({ locale, t }: { locale: SiteLocale; t: HomeWords['doors'] }) {
  return (
    <div className={h.startBar}>
      {READERS.map((reader) => (
        <a key={reader} className={h.go} href={signup[reader](locale)} data-cta={reader} data-cta-pos="mobile_row" data-for={reader}>
          {t[reader].cta}
        </a>
      ))}
    </div>
  );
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

/** Without a script there is no switch to press: both readers and both endings show. */
const NO_SCRIPT = '[data-site-role] [data-for],[data-site-role] [data-when]{display:revert!important}[data-needs-script]{display:none!important}';

/** Everything between the header and the footer; the clock test draws it at any moment. */
export function HomeBody({ locale, config }: { locale: SiteLocale; config: SiteConfig }) {
  const t = homeWords[locale];
  return (
    <>
      <div className={h.home} data-site-role="seller" suppressHydrationWarning>
        <script dangerouslySetInnerHTML={{ __html: ROLE_BOOT }} />
        <noscript>
          <style dangerouslySetInnerHTML={{ __html: NO_SCRIPT }} />
        </noscript>
        <Hero locale={locale} t={t} couriers={courierNames(config, locale)} />
        <section className={`${h.wrap} ${h.block}`} aria-labelledby="route-title" id="route">
          <Endings t={t.route} />
          <MoneyDays />
        </section>
        <LiveStrip t={t.live} locale={locale} />
        <section className={h.dark} aria-label={`${t.calc.seller.title} / ${t.calc.creator.title}`} id="calculator">
          <div className={h.wrap}>
            <MonthCalc t={t.calc} />
          </div>
        </section>
        <More locale={locale} t={t.more} />
        <Rules t={t.rules} />
        <section className={`${h.wrap} ${h.block}`} aria-labelledby={config.pricing ? 'fee-title' : undefined} id="fees">
          <FeeGlance
            t={t.fee}
            link={
              <Link prefetch={false} href={`${sitePath('/fees', locale)}#calculator`}>
                {t.fee.link}
              </Link>
            }
          />
        </section>
        <Questions locale={locale} config={config} t={t.faq} />
        <Doors locale={locale} t={t.doors} />
        <StartBar locale={locale} t={t.doors} />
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
