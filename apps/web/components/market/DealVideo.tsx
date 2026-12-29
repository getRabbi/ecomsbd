/**
 * A listing's video, or a creator's intro: nothing loads until somebody taps play; the first photo is the poster.
 * No script of its own, so server pages, the static site and the app use the same one.
 */
export function DealVideo({
  src,
  poster,
  className,
  label,
  testId = 'deal-video',
}: {
  src: string;
  poster?: string;
  className?: string;
  label: string;
  testId?: string;
}) {
  return (
    <video className={className} src={src} poster={poster} aria-label={label} controls playsInline preload="none" data-testid={testId} />
  );
}
