'use client';

import Image from 'next/image';
import Link from 'next/link';
import { useEffect, useRef, type ReactNode } from 'react';

import { ApiError } from '@/lib/api';
import { useSession } from '@/lib/session';
import { CREDIT_HREF, creditCopy, creditLimit } from '@/lib/credit-limit';
import { toBnDigits } from '@/lib/digits';
import { Icon, type IconName } from '@/components/icons';
import { LoadingMark, LogoLoader } from '@/components/Loader';

/** Small shared pieces. Deliberately plain — the tables are the product here. */

export type Tone = 'neutral' | 'good' | 'warn' | 'bad';

export function Chip({ label, tone = 'neutral' }: { label: string; tone?: Tone }) {
  return <span className={`chip chip--${tone}`}>{label}</span>;
}

export function Card({
  title,
  hint,
  actions,
  children,
  padded = true,
}: {
  title?: string;
  hint?: string;
  actions?: ReactNode;
  children?: ReactNode;
  padded?: boolean;
}) {
  return (
    <section className="card">
      {title ? (
        <div
          className="card__body"
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'flex-start',
            borderBottom: children ? '1px solid var(--stroke)' : undefined,
          }}
        >
          <div>
            <h2 className="card__title">{title}</h2>
            {hint ? <p className="card__hint">{hint}</p> : null}
          </div>
          {actions}
        </div>
      ) : null}
      {children ? <div className={padded ? 'card__body' : undefined}>{children}</div> : null}
    </section>
  );
}

export function Tile({
  label,
  value,
  hint,
}: {
  label: string;
  value: string;
  hint?: string;
}) {
  const { locale } = useSession();
  return (
    <section className="card">
      <div className="card__body">
        <p className="tile__label">{label}</p>
        <p className="tile__value">{locale === 'bn' ? toBnDigits(value) : value}</p>
        {hint ? <p className="tile__hint">{hint}</p> : null}
      </div>
    </section>
  );
}

export function LoadingRows({ rows = 6, columns = 6 }: { rows?: number; columns?: number }) {
  return (
    <tbody className="loadrows">
      {Array.from({ length: rows }).map((_, rowIndex) => (
        <tr key={rowIndex}>
          {Array.from({ length: columns }).map((__, columnIndex) => (
            <td key={columnIndex}>
              {rowIndex === 0 && columnIndex === 0 ? <LoadingMark /> : null}
              <div className="skeleton" style={{ height: 14 }} />
            </td>
          ))}
        </tr>
      ))}
    </tbody>
  );
}

/**
 * P4: placeholder bars for a list or panel that is not a table. `LoadingRows`
 * renders `<tbody>` rows, which outside a `<table>` collapse to nothing, so a
 * loading card used to look empty (or the whole page blank).
 */
export function LoadingBlock({ rows = 4, columns = 2 }: { rows?: number; columns?: number }) {
  const { t } = useSession();
  return (
    <div className="loadblock" role="status" aria-label={t('common.loading')} data-testid="loading-block">
      <LoadingMark />
      {Array.from({ length: rows }).map((_, rowIndex) => (
        <div className="loadblock__row" key={rowIndex}>
          {Array.from({ length: Math.max(1, columns) }).map((__, columnIndex) => (
            <div
              key={columnIndex}
              className="skeleton loadblock__bar"
              style={{ flexGrow: columnIndex === 0 ? 2 : 1 }}
            />
          ))}
        </div>
      ))}
    </div>
  );
}

/** "Loading…" in words, with the running logo beside it. */
export function LoadingNote({ screen = false }: { screen?: boolean }) {
  const { t } = useSession();
  return <LogoLoader label={t('common.loading')} screen={screen} />;
}

/**
 * P4: what a page shows before `/me` (or its first answer) is known: a title
 * bar and three cards of placeholder lines, never a blank screen.
 */
export function PageSkeleton({ cards = 3 }: { cards?: number }) {
  const { t } = useSession();
  return (
    <div className="pageskeleton" role="status" aria-label={t('common.loading')} data-testid="page-skeleton">
      <div className="pageskeleton__head">
        <div className="skeleton pageskeleton__title" />
        <div className="skeleton pageskeleton__sub" />
      </div>
      <div className="stack">
        {Array.from({ length: cards }).map((_, index) => (
          <section className="card" key={index}>
            <div className="card__body">
              <LoadingBlock rows={3} columns={index === 0 ? 3 : 2} />
            </div>
          </section>
        ))}
      </div>
    </div>
  );
}

/**
 * S5: one empty-state pattern everywhere: an icon, one line (and an optional hint),
 * at most one action. `icon={null}` leaves the icon out (a state inside a small box).
 */
export function EmptyState({
  title,
  hint,
  action,
  icon = 'inbox',
}: {
  title: string;
  hint?: string;
  action?: ReactNode;
  icon?: IconName | null;
}) {
  return (
    <div className="state">
      {icon ? (
        <span className="state__icon" aria-hidden="true">
          <Icon name={icon} size={20} />
        </span>
      ) : null}
      <p className="state__title">{title}</p>
      {hint ? <p className="state__hint">{hint}</p> : null}
      {action}
    </div>
  );
}

/**
 * An error, rendered as what the server actually said.
 *
 * A permission failure and an outage are different things a seller can do
 * different things about, so they are not flattened into "something went
 * wrong". The API's own message is shown, because it is already written for a
 * seller and already localised by the request's language header.
 *
 * With ``onRetry`` a page part did not load. Without it the person's own action was
 * refused: the box says that, and comes into view, because the button they pressed is
 * often far below it. So a load error always passes ``onRetry``.
 */
export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const { t, locale } = useSession();

  const box = useRef<HTMLDivElement>(null);
  const refused = !onRetry;
  useEffect(() => {
    if (!refused || !box.current) return;
    const { top, bottom } = box.current.getBoundingClientRect();
    // 64: the sticky top bar and a drawer's own header.
    if (top < 64 || bottom > window.innerHeight) box.current.scrollIntoView({ block: 'center' });
  }, [error, refused]);

  let title = t(refused ? 'common.notDone' : 'common.couldNotLoad');
  let hint = t('err.offline');

  if (error instanceof ApiError) {
    hint = error.message;
    if (error.isPermissionFailure) {
      title = t('err.forbidden');
    }
  }

  return (
    <div ref={box} role={refused ? 'alert' : undefined}>
      <EmptyState
        icon="globe"
        title={title}
        hint={hint}
        action={
          error instanceof ApiError && creditLimit(error.details) ? (
            <Link href={CREDIT_HREF} className="btn" data-testid="top-up">
              {creditCopy[locale]}
            </Link>
          ) : onRetry ? (
            <button type="button" className="btn" onClick={onRetry}>
              {t('common.retry')}
            </button>
          ) : null
        }
      />
    </div>
  );
}

export function Drawer({
  title,
  onClose,
  children,
  wide = false,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
  /** For split work — booking comparison, statement mapping — that needs room. */
  wide?: boolean;
}) {
  const { t } = useSession();

  // Escape closes, as every desktop panel does. Listening on the document
  // rather than the panel means it works before focus has moved inside.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        onClose();
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onClose]);

  return (
    <>
      <div className="drawer__scrim" onClick={onClose} role="presentation" />
      <aside className={wide ? 'drawer drawer--wide' : 'drawer'} role="dialog" aria-modal="true" aria-label={title}>
        <div className="drawer__header">
          <strong>{title}</strong>
          <button type="button" className="btn btn--sm" onClick={onClose}>
            {t('common.close')}
          </button>
        </div>
        <div className="drawer__body">{children}</div>
      </aside>
    </>
  );
}

export function Row({ label, value }: { label: ReactNode; value: ReactNode }) {
  const { locale } = useSession();
  return (
    <div className="row">
      <span className="row__label">{label}</span>
      {/* A count reads in the page's own digits; text (a phone, a code) stays as it is. */}
      <span className="row__value">{typeof value === 'number' && locale === 'bn' ? toBnDigits(String(value)) : value}</span>
    </div>
  );
}

/** The ecomsbd bag mark, the same artwork as the app icon. */
export function BrandMark({ size = 30 }: { size?: number }) {
  return (
    <Image
      src="/brand/logo-mark.png"
      alt=""
      width={size}
      height={size}
      unoptimized
      priority
      className="brandmark"
    />
  );
}

/** English / বাংলা, as two buttons rather than a dropdown: one click, always visible. */
export function LocaleToggle() {
  const { locale, setLocale, t } = useSession();
  return (
    <span className="segmented" role="group" aria-label={t('common.language')}>
      <button
        type="button"
        lang="en"
        aria-pressed={locale === 'en'}
        onClick={() => setLocale('en')}
      >
        EN
      </button>
      <button
        type="button"
        lang="bn"
        aria-pressed={locale === 'bn'}
        onClick={() => setLocale('bn')}
      >
        বাং
      </button>
    </span>
  );
}
