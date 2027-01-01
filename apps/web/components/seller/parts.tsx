'use client';

import '@/lib/seller-register';
import '@/components/studio/studio.css';
import './seller.css';
import Link from 'next/link';
import type { ReactNode, Ref } from 'react';

import { Icon, type IconName } from '@/components/icons';
import { Face, Photo } from '@/components/market-v2/Face';
import { Pill, Thumb, useSums, type PillTone } from '@/components/studio/parts';

/** The seller's shared parts (docs/design/seller-final): a job's steps, a creator, a payment,
 *  one thing that waits. They show what they are given; no numbers are made up here. */

/** Offer, Making it, Your review, Posting, Pay (D12). `at` is the step now; 5 = all done. */
export function JobSteps({ names, at }: { names: readonly string[]; at: number }) {
  return (
    <ol className="sf-five">
      {names.map((name, index) => (
        <li key={name} data-state={index < at ? 'done' : index === at ? 'now' : 'next'} aria-current={index === at ? 'step' : undefined}>
          <span className="sf-wide">{name}</span>
        </li>
      ))}
    </ol>
  );
}

/** One row of "Needs you today": a picture or an icon, what it is, why now, one button. */
export function NeedRow({
  picture,
  icon,
  name,
  title,
  detail,
  late = false,
  href,
  action,
  main = false,
  testId,
}: {
  picture?: string | null;
  /** Shown when the thing has no picture of its own. */
  icon?: IconName;
  name: string;
  title: string;
  detail: string;
  late?: boolean;
  href: string;
  action: string;
  /** One strong button per list: its first row. */
  main?: boolean;
  testId?: string;
}) {
  return (
    <li className="sl-need" data-testid={testId}>
      {!picture && icon ? (
        <span className="sl-need__mark" aria-hidden="true">
          <Icon name={icon} size={20} />
        </span>
      ) : (
        <Thumb url={picture ?? null} name={name} size={42} />
      )}
      <span className="sl-need__words">
        <b>{title}</b>
        <small data-tone={late ? 'late' : undefined}>{detail}</small>
      </span>
      <Link className={`sf-btn ${main ? 'sf-btn--main' : 'sf-btn--soft'}`} href={href}>
        {action}
      </Link>
    </li>
  );
}

export interface CreatorCardProps {
  name: string;
  href: string;
  photo: string | null;
  niche?: string | null;
  /** "Instagram, 128K followers". */
  on: string;
  /** Measured numbers only (D10); an unknown one is not passed. */
  facts: { label: string; value: string }[];
  /** Why this creator, in one sentence. */
  why?: string | null;
  tag?: string | null;
  save?: ReactNode;
  children?: ReactNode;
  /** Under the buttons: "Why this creator?" and the like. */
  footer?: ReactNode;
  onOpen?: () => void;
  cardRef?: Ref<HTMLElement>;
  handle?: string;
}

/** A creator as a card: the photo on top, or beside the name on Home (`side`). */
export function CreatorCard({ side = false, name, href, photo, niche, on, facts, why, tag, save, children, footer, onOpen, cardRef, handle }: CreatorCardProps & { side?: boolean }) {
  const words = (
    <div>
      <h3>
        <Link href={href} onClick={onOpen} data-testid="creator-card-open">
          {name}
        </Link>
      </h3>
      <p className="sl-creator__on">{on}</p>
      {side && why ? <p className="sl-creator__proof">{why}</p> : null}
    </div>
  );
  return (
    <article className={side ? 'sl-creator sl-creator--side' : 'sl-creator'} ref={cardRef} data-testid="creator-card" data-handle={handle}>
      {side ? null : (
        <div className="sl-creator__photo">
          <Photo name={name} url={photo} niche={niche} />
          {tag ? <span className="sl-creator__tag">{tag}</span> : null}
          {save ? <span className="sl-creator__save">{save}</span> : null}
        </div>
      )}
      <div className="sl-creator__in">
        {side ? (
          <div className="sl-creator__top">
            <Photo name={name} url={photo} niche={niche} />
            {words}
          </div>
        ) : (
          words
        )}
        {facts.length ? (
          <dl className="sl-facts">
            {facts.map((fact) => (
              <div key={fact.label}>
                <dt>{fact.label}</dt>
                <dd>{fact.value}</dd>
              </div>
            ))}
          </dl>
        ) : null}
        {!side && why ? <p className="sl-creator__why">{why}</p> : null}
        {children ? <div className="sl-creator__end">{children}</div> : null}
        {footer}
      </div>
    </article>
  );
}

const MARKS: Record<string, [string, string]> = {
  BKASH: ['bK', 'sf-mark sf-mark--bkash'],
  NAGAD: ['N', 'sf-mark sf-mark--nagad'],
  BANK: ['B', 'sf-mark'],
};

/** bKash, Nagad or a bank, as its letter in its colour. The number beside it says the rest. */
export function PayMark({ method }: { method: string }) {
  const [letter, className] = MARKS[method.toUpperCase()] ?? [method.slice(0, 1).toUpperCase(), 'sf-mark'];
  return (
    <span className={className} aria-hidden="true">
      {letter}
    </span>
  );
}

/** One creator to pay: who, for what, to which number, by when, how much, and the button. */
export function PaymentRow({
  name,
  photo,
  what,
  method,
  masked,
  state,
  brief,
  paisa,
  children,
}: {
  name: string;
  photo: string | null;
  what: string;
  method?: string | null;
  /** The number as the list may show it: "017••••208". The full one is in the pay panel only (D17). */
  masked?: string | null;
  state: { tone: PillTone; label: string };
  /** What a phone says under the name instead of the rest: how, and by when. */
  brief: string;
  paisa: number;
  children?: ReactNode;
}) {
  const { money, num } = useSums();
  return (
    <li className="sl-pay" data-testid="payment-row">
      <Face name={name} url={photo} size={46} />
      <span className="sl-pay__who">
        <b>{name}</b>
        <span className="sf-soft sf-wide">{what}</span>
        <span className="sf-soft sf-narrow" data-tone={state.tone}>
          {brief}
        </span>
      </span>
      {method ? (
        <span className="sl-pay__to sf-wide">
          <PayMark method={method} />
          {masked ? <span>{num(masked)}</span> : null}
        </span>
      ) : null}
      <span className="sl-pay__state sf-wide">
        <Pill tone={state.tone}>{state.label}</Pill>
      </span>
      <b className="sl-pay__sum">{money(paisa)}</b>
      {children}
    </li>
  );
}
