'use client';

import Link from 'next/link';
import { useState } from 'react';

import { Card, ErrorState } from '@/components/ui';
import {
  facebookShare,
  shareCaption,
  shareLink,
  whatsappShare,
  type ContractView,
} from '@/lib/market-deals';
import { useSession } from '@/lib/session';
import { featureOpen } from '@/lib/features';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

/**
 * The share sheet after a creator takes a deal (V5 §5.3.4): the tracking link,
 * the promo code and a caption, with copy and one-tap Facebook / WhatsApp; with V6 on,
 * Overlay Studio for the deal's code and QR (WP-H3.2).
 */
export function DealShare({ contract }: { contract: ContractView }) {
  const { t, locale } = useSession();
  const { me } = useShop();
  const [copied, setCopied] = useState<string | null>(null);
  const link = contract.links.find((item) => item.active) ?? contract.links[0];
  if (!link) return null;
  const promo = contract.promo_code?.active ? contract.promo_code.code : null;
  const title =
    (locale === 'bn' ? contract.listing.title_bn : null) ?? contract.listing.title_en ?? '';
  const caption = shareCaption(title, link.code, promo, locale === 'bn' ? 'bn' : 'en');

  async function copy(value: string, key: string) {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(key);
    } catch {
      setCopied(null);
    }
  }

  const row = (label: string, value: string, key: string) => (
    <label style={{ display: 'grid', gap: 6 }}>
      <span>{label}</span>
      <span style={{ display: 'flex', gap: 8 }}>
        <input className="input" readOnly value={value} aria-label={label} style={{ flex: 1 }} />
        <button type="button" className="btn btn--sm" onClick={() => void copy(value, key)}>
          {copied === key ? t('deal.share.copied') : t('deal.share.copy')}
        </button>
      </span>
    </label>
  );

  return (
    <Card title={t('deal.share.title')}>
      <div style={{ display: 'grid', gap: 12 }}>
        {row(t('deal.share.link'), shareLink(link.code), 'link')}
        {promo ? row(t('deal.share.code'), promo, 'code') : null}
        {row(t('deal.share.caption'), caption, 'caption')}
        <DealFiles contract={contract.id} />
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <a className="btn btn--primary" href={facebookShare(link.code)} target="_blank" rel="noopener noreferrer">
            {t('deal.share.facebook')}
          </a>
          <a className="btn" href={whatsappShare(caption)} target="_blank" rel="noopener noreferrer">
            {t('deal.share.whatsapp')}
          </a>
          {featureOpen(me, 'overlays') ? (
            <Link className="btn" href={`/studio/overlays?contract=${contract.id}`}>
              {t('ov.open')}
            </Link>
          ) : null}
        </div>
      </div>
    </Card>
  );
}

/** The deal's photos and video as files to post; the links are made when somebody asks. */
function DealFiles({ contract }: { contract: string }) {
  const { t } = useSession();
  const [open, setOpen] = useState(false);
  const files = useApi<{ photos: string[]; video: string | null }>(open ? `/market/contracts/${contract}/media` : null);
  if (!open) {
    return (
      <button type="button" className="btn btn--sm" style={{ justifySelf: 'start' }} onClick={() => setOpen(true)}>
        {t('deal.share.files')}
      </button>
    );
  }
  if (files.error) return <ErrorState error={files.error} onRetry={files.reload} />;
  if (!files.data) return null;
  const { photos, video } = files.data;
  return (
    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }} data-testid="deal-files">
      {video ? (
        <a className="btn btn--sm" href={video} download>
          {t('deal.share.video')}
        </a>
      ) : null}
      {photos.map((url, i) => (
        <a key={url} className="btn btn--sm" href={url} download>
          {t('deal.share.photo', { n: i + 1 })}
        </a>
      ))}
      {!video && !photos.length ? <span className="card__hint">{t('deal.share.noFiles')}</span> : null}
    </div>
  );
}
