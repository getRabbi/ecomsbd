'use client';

import type { ReactNode } from 'react';

import s from '@/components/login/login.module.css';
import { fill, useWords } from '@/components/login/parts';
import { ApiError } from '@/lib/api';
import { errorMessage } from '@/lib/orders';
import { useSession } from '@/lib/session';
import { setupWords, type SetupWords } from '@/lib/setup-words';

import c from './setup.module.css';

/** What the shop's and the creator's first steps share. */

export function useSetupWords() {
  const { locale, digits } = useWords();
  return { t: setupWords[locale], locale, digits, fill };
}

/** Somebody in the wrong account can leave from here too. */
export function LogOut() {
  const { signOut } = useSession();
  const { t } = useSetupWords();
  return (
    <button type="button" className={c.out} onClick={() => void signOut()}>
      {t.logOut}
    </button>
  );
}

export function Chips({
  legend,
  unseen = false,
  options,
  picked,
  onPick,
  children,
}: {
  legend: string;
  /** The page's heading already asks the question. */
  unseen?: boolean;
  options: readonly { value: string; label: string }[];
  picked: readonly string[];
  onPick: (value: string) => void;
  children?: ReactNode;
}) {
  return (
    <fieldset className={c.chips}>
      <legend className={unseen ? s.unseen : undefined}>{legend}</legend>
      <div>
        {options.map(({ value, label }) => (
          <button key={value} type="button" aria-pressed={picked.includes(value)} onClick={() => onPick(value)}>
            {label}
          </button>
        ))}
        {children}
      </div>
    </fieldset>
  );
}

/** "Here to sell?" and "Here to create content?": the other role, as before. */
export function Swap({ ask, go, onClick }: { ask: string; go: string; onClick: () => void }) {
  return (
    <p className={s.center}>
      {ask}{' '}
      <button type="button" className={s.link} onClick={onClick}>
        {go}
      </button>
    </p>
  );
}

/** What went wrong while saving: the API's own sentence, else the internet. */
export function saveProblem(caught: unknown, t: SetupWords): string {
  if (caught instanceof ApiError && caught.status > 0) return errorMessage(caught) || t.notSaved;
  return t.offline;
}
