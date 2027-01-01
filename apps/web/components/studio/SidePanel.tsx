'use client';

import './studio.css';
import type { ReactNode } from 'react';

import { Modal } from '@/components/market-v2/Modal';
import { useSession } from '@/lib/session';

/**
 * The Studio's side panel: from the right on a wide screen, a whole page with a back arrow
 * on a phone. The browser's own dialog keeps the focus inside, closes on Escape and gives
 * the focus back. Who opens it puts it in the address (`usePanel`), so Back closes it too.
 */
export function SidePanel({ title, onClose, children, foot, back }: { title: string; onClose: () => void; children: ReactNode; foot?: ReactNode; /** What the phone's back arrow says; the Studio's goes to Earnings. */ back?: string }) {
  const { t } = useSession();
  return (
    <Modal label={title} className="sf-panel" onClose={onClose}>
      <div className="sf-panel__in">
        <header className="sf-panel__head">
          <button type="button" className="sf-panel__back" onClick={onClose} aria-label={back ?? t('wd.back')}>
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M19 12H5M11 6l-6 6 6 6" />
            </svg>
          </button>
          <h2>{title}</h2>
          <button type="button" className="sf-panel__x" onClick={onClose} aria-label={t('wd.close')}>
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
              <path d="M18 6 6 18M6 6l12 12" />
            </svg>
          </button>
        </header>
        <div className="sf-panel__body">{children}</div>
        {foot ? <footer className="sf-panel__foot">{foot}</footer> : null}
      </div>
    </Modal>
  );
}
