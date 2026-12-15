'use client';

import { useEffect, useMemo, useRef, useState } from 'react';

import { Card, Chip, ErrorState, LoadingBlock } from '@/components/ui';
import { api, fetchBlob } from '@/lib/api';
import type { StringKey } from '@/lib/i18n';
import { money } from '@/lib/network';
import {
  ASPECTS, drawOverlay, MIN_ON_SCREEN, pngName, slotTexts, type Aspect, type OverlayKit, type OverlayTemplate,
} from '@/lib/overlay';
import { useSession } from '@/lib/session';

/** One template at full size on a canvas, shown scaled down, downloadable as a PNG. */
function Preview({
  kit, template, aspect, photo, texts,
}: {
  kit: OverlayKit;
  template: OverlayTemplate;
  aspect: Aspect;
  photo: ImageBitmap | null;
  texts: ReturnType<typeof slotTexts>;
}) {
  const { t, locale } = useSession();
  const canvas = useRef<HTMLCanvasElement>(null);
  const [width, height] = kit.sizes[aspect];

  useEffect(() => {
    const ctx = canvas.current?.getContext('2d');
    if (!ctx) return;
    const family = getComputedStyle(document.body).fontFamily || 'sans-serif';
    drawOverlay(ctx, template, aspect, kit, texts, photo, family);
  }, [kit, template, aspect, photo, texts]);

  function download() {
    canvas.current?.toBlob((blob) => {
      if (!blob) return;
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = pngName(template.code, aspect, kit.code);
      link.click();
      URL.revokeObjectURL(url);
    }, 'image/png');
  }

  return (
    <div className="stack">
      <canvas
        ref={canvas}
        width={width}
        height={height}
        className="overlay-preview"
        style={{
          width: aspect === '16:9' ? '100%' : '40%',
          maxWidth: aspect === '16:9' ? 640 : 240,
          background: 'repeating-conic-gradient(#d1d5db 0% 25%, #f3f4f6 0% 50%) 50% / 24px 24px',
          borderRadius: 8,
        }}
        aria-label={`${locale === 'bn' ? template.name_bn : template.name_en} ${t(aspect === '16:9' ? 'ov.size16' : 'ov.size9')}`}
      />
      <div className="toolbar">
        <button type="button" className="btn btn--primary" onClick={download}>
          {t('ov.download')} · {t(aspect === '16:9' ? 'ov.size16' : 'ov.size9')}
        </button>
      </div>
    </div>
  );
}

/**
 * V6 WP-H3.2: Overlay Studio (spec §5): lower third, corner badge, top banner and end
 * card with the product, price, the hire's code and a QR to `ecomsbd.com/go/{code}`,
 * drawn here into transparent PNGs (1920×1080 and 1080×1920), with a CapCut guide.
 */
export function OverlayStudio({ hireId, contractId, format }: { hireId?: string; contractId?: string; format?: string }) {
  const { t, locale } = useSession();
  const [kit, setKit] = useState<OverlayKit | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [photo, setPhoto] = useState<ImageBitmap | null>(null);
  const [title, setTitle] = useState('');
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [aspect, setAspect] = useState<Aspect>('16:9');

  async function make(body: Record<string, unknown>) {
    setBusy(true);
    setError(null);
    try {
      const made = await api.post<OverlayKit>('/overlays', {
        ...(hireId ? { hire_id: hireId } : { contract_id: contractId }),
        ...body,
      });
      setKit(made);
      setTitle(made.title);
      setMessage(made.message ?? '');
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    // Opening the studio makes (or reads) the kit; the same words make no new version.
    let cancelled = false;
    api
      .post<OverlayKit>('/overlays', hireId ? { hire_id: hireId } : { contract_id: contractId })
      .then((made) => {
        if (cancelled) return;
        setKit(made);
        setTitle(made.title);
        setMessage(made.message ?? '');
      })
      .catch((caught: unknown) => {
        if (!cancelled) setError(caught);
      });
    return () => {
      cancelled = true;
    };
  }, [hireId, contractId]);

  useEffect(() => {
    if (!kit?.photo) return;
    let cancelled = false;
    fetchBlob(`/overlays/${kit.id}/photo`)
      .then((blob) => createImageBitmap(blob))
      .then((bitmap) => {
        if (!cancelled) setPhoto(bitmap);
      })
      .catch(() => setPhoto(null));
    return () => {
      cancelled = true;
    };
  }, [kit?.id, kit?.photo]);

  const texts = useMemo(
    () => (kit ? slotTexts(kit, (key, values) => t(key as StringKey, values), (paisa) => money(paisa, locale)) : null),
    [kit, t, locale],
  );

  if (error && !kit) return <ErrorState error={error} />;
  if (!kit || !texts) return <LoadingBlock rows={3} columns={1} />;
  const ordered = [
    ...kit.templates.filter((tpl) => kit.suggested.includes(tpl.code)),
    ...kit.templates.filter((tpl) => !kit.suggested.includes(tpl.code)),
  ];
  const seconds = (format && MIN_ON_SCREEN[format]) || 10;

  return (
    <div className="content">
      {error ? <ErrorState error={error} /> : null}
      <Card title={t('ov.title')} hint={t('ov.hint')}>
        <label className="field">
          <span className="field__label">{t('ov.overlayTitle')}</span>
          <input value={title} maxLength={120} onChange={(e) => setTitle(e.target.value)} />
        </label>
        <label className="field">
          <span className="field__label">{t('ov.message')}</span>
          <input value={message} maxLength={60} placeholder={t('ov.defaultMessage')} onChange={(e) => setMessage(e.target.value)} />
        </label>
        <div className="toolbar">
          <button type="button" className="btn" disabled={busy} onClick={() => void make({ title: title || null, message: message || null })}>
            {t('ov.save')}
          </button>
          {ASPECTS.map((value) => (
            <button
              key={value}
              type="button"
              className={value === aspect ? 'btn btn--primary' : 'btn'}
              aria-pressed={value === aspect}
              onClick={() => setAspect(value)}
            >
              {t(value === '16:9' ? 'ov.size16' : 'ov.size9')}
            </button>
          ))}
        </div>
      </Card>
      {ordered.map((template) => (
        <Card
          key={template.code}
          title={locale === 'bn' ? template.name_bn : template.name_en}
          actions={kit.suggested.includes(template.code) && kit.suggested.length < kit.templates.length ? <Chip label={t('ov.suggested')} tone="good" /> : null}
        >
          <Preview kit={kit} template={template} aspect={aspect} photo={photo} texts={texts} />
        </Card>
      ))}
      <Card title={t('ov.guideTitle')}>
        <ol className="stack">
          <li>{t('ov.guide1')}</li>
          <li>{t('ov.guide2')}</li>
          <li>{t('ov.guide3')}</li>
          <li>{t('ov.guide4', { seconds })}</li>
          <li>{t('ov.guide5')}</li>
        </ol>
      </Card>
    </div>
  );
}
