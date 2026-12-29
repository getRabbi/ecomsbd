import { embedUrl } from '@/lib/channel';

const WATCH = { en: 'Watch on YouTube', bn: 'YouTube-এ দেখুন' } as const;

/**
 * A creator's intro: YouTube's own player, which starts on a tap, and a link for when it does not load.
 * No script of its own, so server pages, the static site and the app use the same one. Nothing for an id that is not one.
 */
export function YouTubeVideo({ id, title, locale }: { id: string; title: string; locale: 'en' | 'bn' }) {
  const src = embedUrl({ platform: 'youtube', content_id: id, url: '' });
  if (!src) return null;
  return (
    <div style={{ width: '100%', maxWidth: 480 }} data-testid="youtube-video">
      <iframe
        src={`${src}?rel=0&playsinline=1`}
        title={title}
        loading="lazy"
        allowFullScreen
        // The staff pages send no referrer, and without one YouTube does not play (its error 153).
        referrerPolicy="strict-origin-when-cross-origin"
        sandbox="allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox allow-presentation"
        // YouTube wants at least 200 x 200, also on a small phone.
        style={{ display: 'block', width: '100%', aspectRatio: '16 / 9', minHeight: 200, border: 0, borderRadius: 14, background: '#0f172a' }}
      />
      {/* Not `noreferrer`: YouTube asks to be told where people come from. */}
      <a href={`https://www.youtube.com/watch?v=${id}`} target="_blank" rel="noopener" style={{ display: 'inline-block', padding: '8px 0', textDecoration: 'underline' }}>
        {WATCH[locale]}
      </a>
    </div>
  );
}
