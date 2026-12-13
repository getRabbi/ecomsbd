'use client';
import type { ReactNode } from 'react';
import { useKit } from './runtime';
import { TONE, type Tone } from './tones';

type Props = { children: ReactNode; tone?: Tone; onClick?: () => void; disabled?: boolean; type?: 'button' | 'submit' };

/** One glass button. Lite: plain CSS with the same box (40 px, pill). Full: the kit's GlassButton. */
export function Button({ children, tone, onClick, disabled, type = 'button' }: Props) {
  const kit = useKit();
  const label = typeof children === 'string' ? <span>{children}</span> : children;
  if (!kit) {
    return (
      <button type={type} className={`glass-lite${tone ? ` glass-lite--${tone}` : ''}`} onClick={onClick} disabled={disabled}>
        {label}
      </button>
    );
  }
  return (
    <kit.GlassButton type={type} material={tone ? 'tinted' : 'clear'} className={tone ? TONE[tone] : undefined} onClick={onClick} disabled={disabled}>
      {label}
    </kit.GlassButton>
  );
}
