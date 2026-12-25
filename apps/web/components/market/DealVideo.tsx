/**
 * A listing's video: nothing loads until somebody taps play; the first photo is the poster.
 * No script of its own, so server pages, the static site and the app use the same one.
 */
export function DealVideo({ src, poster, className, label }: { src: string; poster?: string; className?: string; label: string }) {
  return (
    <video className={className} src={src} poster={poster} aria-label={label} controls playsInline preload="none" data-testid="deal-video" />
  );
}
