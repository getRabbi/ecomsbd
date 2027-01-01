'use client';

import Link from 'next/link';
import { useId, useRef, useState } from 'react';

import { toast } from '@/components/glass/toast';
import { forgetShopCode, keptShopCode } from '@/components/login/arrival';
import { Frame, Title } from '@/components/login/Frame';
import s from '@/components/login/login.module.css';
import { Form, Go, Note } from '@/components/login/parts';
import { Steps } from '@/components/login/SignUp';
import { useRequest } from '@/components/login/use-request';
import { api, ApiError } from '@/lib/api';
import { createPayload, initialShopValues, updatePayload, type BusinessCategory, type ShopDetails } from '@/lib/shop-form';

import { Chips, LogOut, saveProblem, Swap, useSetupWords } from './parts';
import c from './setup.module.css';

/** The order of the design: what most shops sell comes first. */
const KINDS: readonly BusinessCategory[] = ['CLOTHING', 'COSMETICS', 'ELECTRONICS', 'HOME', 'FOOD', 'JEWELLERY', 'BABY', 'BOOKS', 'OTHER'];

/**
 * The code from a shop's invite link (`/signup?ref=`), now that there is a shop to keep it. The
 * API decides whether it counts. A refused code goes; without an answer it stays, and the
 * referral card in the settings has it in its box.
 */
async function keepInvite(): Promise<boolean> {
  const code = keptShopCode();
  if (!code) return false;
  try {
    await api.post('/referrals/apply', { code });
    forgetShopCode();
    return true;
  } catch (caught) {
    if (caught instanceof ApiError && caught.status >= 400 && caught.status < 500 && caught.status !== 429) forgetShopCode();
    return false;
  }
}

/**
 * Two questions open a shop (D25). `shop` is one whose setup was never finished, started on
 * the phone perhaps: its answers are here already.
 */
export function ShopSetupPage({
  shop,
  fromStudio = false,
  onDone,
  onCreator,
}: {
  shop: ShopDetails | null;
  /** A creator opens a shop beside the Studio: no sign-up steps, and a way back. */
  fromStudio?: boolean;
  /** `tenantId`: the shop just made; null for one that was there. */
  onDone: (tenantId: string | null) => void;
  onCreator?: () => void;
}) {
  const { t } = useSetupWords();
  const { run } = useRequest();
  const [name, setName] = useState(shop?.name ?? '');
  const [kind, setKind] = useState<string | null>(shop?.business_category ?? null);
  const [problem, setProblem] = useState<'name' | 'kind' | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  // Trying again after the second request failed must not open a second shop.
  const made = useRef<string | null>(null);
  const box = useRef<HTMLInputElement>(null);
  const kinds = useRef<HTMLDivElement>(null);
  const id = useId();

  async function open() {
    const given = name.trim();
    if (given.length < 2) {
      setProblem('name');
      box.current?.focus();
      return;
    }
    if (!kind) {
      setProblem('kind');
      kinds.current?.querySelector('button')?.focus();
      return;
    }
    setProblem(null);
    setFailure(null);
    await run(async () => {
      try {
        const values = { ...initialShopValues(shop), name: given, business_category: kind };
        if (!shop && !made.current) {
          made.current = (await api.post<{ tenant_id: string }>('/tenants', createPayload(values))).tenant_id;
        }
        await api.patch('/tenant', { ...(shop ? updatePayload(initialShopValues(shop), values) : {}), onboarding_step: 'COMPLETE' });
      } catch (caught) {
        setFailure(saveProblem(caught, t));
        return;
      }
      if (await keepInvite()) toast(t.shop.invited);
      onDone(made.current);
    });
  }

  const shown = name.trim() || t.shop.unnamed;
  const kindName = kind ? t.shop.kinds[kind as BusinessCategory] : null;
  return (
    <Frame
      foot={<LogOut />}
      aside={{
        label: t.shop.preview,
        card: (
          <div className={c.preview}>
            <div className={c.cover} />
            <div className={c.about}>
              <span className={c.letter} aria-hidden="true">
                {Array.from(shown)[0]!.toUpperCase()}
              </span>
              <h2>{shown}</h2>
              {kindName ? <p>{kindName}</p> : null}
              <p className={c.first}>{t.shop.product}</p>
            </div>
          </div>
        ),
      }}
    >
      {fromStudio ? null : <Steps at={2} role="seller" />}
      <Title moved line={t.shop.line}>
        {t.shop.title}
      </Title>
      <Form tall data-testid="shop-setup" onSend={open}>
        <div>
          <label htmlFor={id}>{t.shop.name}</label>
          <input
            ref={box}
            id={id}
            className={s.box}
            autoComplete="organization"
            maxLength={80}
            placeholder={t.shop.same}
            aria-invalid={problem === 'name' ? true : undefined}
            aria-describedby={problem === 'name' ? `${id}-problem` : undefined}
            value={name}
            onChange={(event) => {
              setName(event.target.value);
              if (problem === 'name') setProblem(null);
            }}
          />
          {problem === 'name' ? (
            <p id={`${id}-problem`} className={s.missing} role="alert">
              {t.shop.noName}
            </p>
          ) : null}
        </div>
        <div ref={kinds}>
          <Chips
            legend={t.shop.sell}
            options={KINDS.map((value) => ({ value, label: t.shop.kinds[value] }))}
            picked={kind ? [kind] : []}
            onPick={(value) => {
              setKind(value);
              if (problem === 'kind') setProblem(null);
            }}
          />
          {problem === 'kind' ? (
            <p className={s.missing} role="alert">
              {t.shop.noKind}
            </p>
          ) : null}
        </div>
        {failure ? <Note tone="bad">{failure}</Note> : null}
        <Go>{t.shop.go}</Go>
        <p className={s.small}>{t.shop.later}</p>
      </Form>
      {fromStudio ? (
        <p className={s.center}>
          <Link href="/studio" className={s.link}>
            {t.shop.toStudio}
          </Link>
        </p>
      ) : null}
      {onCreator ? <Swap ask={t.shop.swap} go={t.shop.swapGo} onClick={onCreator} /> : null}
    </Frame>
  );
}
