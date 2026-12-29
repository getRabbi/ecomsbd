import Link from 'next/link';

import { LEGAL, siteCopy, type SiteLocale } from '@/lib/site-copy';

import { Glyph } from './glyphs';
import { SectionHead, type FaqItem } from './parts';
import s from './site.module.css';

/**
 * WP-S1/S2: questions and answers, with the same text as FAQPage structured data.
 * Pilot prep: the title column stays in view while the answers scroll (desktop),
 * with a way to support under it.
 */
export function FAQ({
  locale,
  items,
  eyebrow = siteCopy[locale].faq.eyebrow,
  title,
  id = 'faq',
  tone = 'paper',
}: {
  locale: SiteLocale;
  items: FaqItem[];
  eyebrow?: string;
  title: string;
  id?: string;
  tone?: 'paper' | 'band';
}) {
  return (
    <section
      className={`${s.section} ${tone === 'band' ? s.toneBand : ''}`}
      aria-labelledby={`${id}-title`}
      id={id}
    >
      <div className={`${s.wrap} ${s.faqGrid}`}>
        <div className={s.faqHead}>
          <SectionHead eyebrow={eyebrow} title={title} id={`${id}-title`} />
          <p className={s.faqSupport}>
            {siteCopy[locale].faq.stillQuestion}{' '}
            <Link prefetch={false} href={LEGAL.support[locale]} data-faq-support="">
              {siteCopy[locale].faq.talkToSupport}
            </Link>
          </p>
        </div>
        <div className={s.faqList}>
          {items.map((item) => (
            <details className={s.faqItem} key={item.q}>
              <summary>
                {item.q}
                <Glyph name="plus" size={22} className={s.plus} />
              </summary>
              <p>{item.live ?? item.a}</p>
            </details>
          ))}
        </div>
      </div>
      <script
        type="application/ld+json"
        // Structured data for search: the same questions and answers as above.
        dangerouslySetInnerHTML={{
          __html: JSON.stringify({
            '@context': 'https://schema.org',
            '@type': 'FAQPage',
            inLanguage: locale === 'bn' ? 'bn-BD' : 'en',
            mainEntity: items.map((item) => ({
              '@type': 'Question',
              name: item.q,
              acceptedAnswer: { '@type': 'Answer', text: item.a },
            })),
          }).replace(/</g, '\\u003c'),
        }}
      />
    </section>
  );
}
