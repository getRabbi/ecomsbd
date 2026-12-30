/**
 * EPS's "Pay with" strip, in the four pictures it gives a merchant. Only rendered where paying
 * online is open, so no page shows a way to pay that it does not have.
 */
export function EpsStrip({ dark = false, label, className }: { dark?: boolean; label: string; className?: string }) {
  const tone = dark ? 'dark' : 'light';
  const small = dark ? 158 : 162;
  return (
    <picture className={className} data-testid="eps-strip">
      <source media="(max-width: 720px)" srcSet={`/brand/eps/footer-mobile-${tone}.png`} width={900} height={small} />
      <img src={`/brand/eps/footer-desktop-${tone}.png`} alt={label} width={1900} height={98} loading="lazy" decoding="async" style={{ display: 'block', width: '100%', height: 'auto' }} />
    </picture>
  );
}
