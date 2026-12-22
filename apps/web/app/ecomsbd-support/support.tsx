import Link from 'next/link';

import { privacyEmail } from '@/lib/legal';
import { LEGAL, type SiteLocale } from '@/lib/site-copy';
import { StoreLinks } from '../ecomsbd/store-links';
import styles from '../privacy-policy/privacy.module.css';

const supportEmailLink = `mailto:${privacyEmail}?subject=${encodeURIComponent('ecomsbd support request')}`;

const copy = {
  en: {
    skip: 'Skip to contact details',
    tagline: 'Seller operations, simply',
    language: 'Support language',
    eyebrow: 'SUPPORT',
    title: 'ecomsbd Support',
    lead: 'ecomsbd helps Bangladesh-based online sellers manage orders, customers, couriers, COD payments and connected sales channels.',
    contact: 'Contact support',
    contactBody:
      'Email us with your question. Where possible, write from your account email, name your shop and describe what you were doing when the problem happened.',
    email: 'Email support',
    secrets: 'When contacting support, do not send passwords, API keys or other secret credentials.',
    topicsTitle: 'Common help topics',
    topicsLead: 'We can help with:',
    topics: [
      'Account and login help',
      'Orders and customers',
      'Courier connections',
      'WooCommerce and website integrations',
      'Messenger and WhatsApp order automation',
      'Notifications',
      'Account deletion',
    ],
    app: 'Get the app',
    appBefore: 'The ecomsbd Android app is on Google Play. The iPhone app is coming soon. On a computer, use the full workspace at ',
    appAfter: '; the same account works on both.',
    privacyTitle: 'Privacy and account deletion',
    privacyBefore: 'Read how ecomsbd handles your information in our ',
    privacyAfter: '.',
    deletionBefore: 'You can ask us to delete your account and its data without signing in. See ',
    deletionAfter: ' for how.',
    about: 'About ecomsbd',
    privacy: 'Privacy Policy',
    deletion: 'Account deletion',
  },
  bn: {
    skip: 'যোগাযোগের অংশে যান',
    tagline: 'বিক্রেতার কাজ, সহজভাবে',
    language: 'সাপোর্টের ভাষা',
    eyebrow: 'সাপোর্ট',
    title: 'ecomsbd সাপোর্ট',
    lead: 'বাংলাদেশের অনলাইন বিক্রেতারা ecomsbd দিয়ে অর্ডার, কাস্টমার, কুরিয়ার, COD-এর টাকা আর যুক্ত করা বিক্রির চ্যানেল সামলান।',
    contact: 'সাপোর্টে যোগাযোগ',
    contactBody:
      'আপনার প্রশ্ন ইমেইলে লিখুন। সম্ভব হলে অ্যাকাউন্টের ইমেইল থেকেই লিখুন, দোকানের নাম দিন আর সমস্যার সময় কী করছিলেন তা জানান।',
    email: 'সাপোর্টে ইমেইল করুন',
    secrets: 'সাপোর্টে লেখার সময় পাসওয়ার্ড, API key বা অন্য কোনো গোপন তথ্য পাঠাবেন না।',
    topicsTitle: 'যেসব বিষয়ে সাহায্য পাবেন',
    topicsLead: 'আমরা সাহায্য করতে পারি:',
    topics: [
      'অ্যাকাউন্ট ও লগইন',
      'অর্ডার ও কাস্টমার',
      'কুরিয়ার যুক্ত করা',
      'WooCommerce ও ওয়েবসাইট যুক্ত করা',
      'Messenger ও WhatsApp থেকে অর্ডার',
      'নোটিফিকেশন',
      'অ্যাকাউন্ট মুছে ফেলা',
    ],
    app: 'অ্যাপ নিন',
    appBefore: 'ecomsbd-এর Android অ্যাপ Google Play-তে আছে। iPhone অ্যাপ শীঘ্রই আসছে। কম্পিউটারে পুরো ওয়ার্কস্পেস পাবেন ',
    appAfter: ' ঠিকানায়; দুই জায়গায় একই অ্যাকাউন্ট চলে।',
    privacyTitle: 'গোপনীয়তা ও অ্যাকাউন্ট মুছে ফেলা',
    privacyBefore: 'ecomsbd আপনার তথ্য কীভাবে ব্যবহার করে তা পড়ুন: ',
    privacyAfter: '।',
    deletionBefore: 'সাইন-ইন না করেই অ্যাকাউন্ট ও তথ্য মুছে ফেলার অনুরোধ করতে পারেন। নিয়ম দেখুন: ',
    deletionAfter: '।',
    about: 'ecomsbd সম্পর্কে',
    privacy: 'গোপনীয়তা নীতি',
    deletion: 'অ্যাকাউন্ট মুছে ফেলা',
  },
} satisfies Record<SiteLocale, unknown>;

/** The App Store Support URL. Public: a seller who cannot sign in still needs it. */
export function Support({ locale }: { locale: SiteLocale }) {
  const c = copy[locale];
  const home = locale === 'bn' ? '/bn' : '/ecomsbd';
  return (
    <div className={styles.page} lang={locale}>
      <a className={styles.skip} href="#contact-support">{c.skip}</a>
      <header className={styles.header}>
        {/* A plain link: on the static site `/ecomsbd/*` goes to the app, so a Link prefetch would leave the site. */}
        <a className={styles.brand} href={home}>ecomsbd<span>{c.tagline}</span></a>
        <nav aria-label={c.language} className={styles.languages}>
          <Link href={LEGAL.support.en} hrefLang="en" lang="en" aria-current={locale === 'en' ? 'page' : undefined}>English</Link>
          <Link href={LEGAL.support.bn} hrefLang="bn" lang="bn" aria-current={locale === 'bn' ? 'page' : undefined}>বাংলা</Link>
        </nav>
      </header>
      <main className={`${styles.main} ${styles.deletionMain}`}>
        <div className={styles.intro}>
          <p className={styles.eyebrow}>ECOMSBD · {c.eyebrow}</p>
          <h1>{c.title}</h1>
          <p className={styles.lead}>{c.lead}</p>
        </div>
        <article className={styles.article}>
          <section id="contact-support">
            <h2>{c.contact}</h2>
            <p>{c.contactBody}</p>
            <div className={styles.requestContact}>
              <a href={supportEmailLink}>{privacyEmail}</a>
              <a className={styles.requestButton} href={supportEmailLink}>{c.email}</a>
            </div>
            <p><strong>{c.secrets}</strong></p>
          </section>
          <section id="help-topics">
            <h2>{c.topicsTitle}</h2>
            <p>{c.topicsLead}</p>
            <ul className={styles.steps}>{c.topics.map(topic => <li key={topic}>{topic}</li>)}</ul>
          </section>
          <section id="get-the-app">
            <h2>{c.app}</h2>
            <p>{c.appBefore}<a href="https://app.ecomsbd.com">app.ecomsbd.com</a>{c.appAfter}</p>
            <StoreLinks locale={locale} className={styles.supportApps} />
          </section>
          <section id="privacy-and-deletion">
            <h2>{c.privacyTitle}</h2>
            <p>{c.privacyBefore}<Link href={LEGAL.privacy[locale]}>{c.privacy}</Link>{c.privacyAfter}</p>
            <p>{c.deletionBefore}<Link href={LEGAL.deletion[locale]}>{c.deletion}</Link>{c.deletionAfter}</p>
          </section>
        </article>
      </main>
      <footer className={styles.footer}>
        <span>ecomsbd · ecomsbd.com</span>
        <a href={home}>{c.about}</a>
        <Link href={LEGAL.privacy[locale]}>{c.privacy}</Link>
        <Link href={LEGAL.deletion[locale]}>{c.deletion}</Link>
      </footer>
    </div>
  );
}
