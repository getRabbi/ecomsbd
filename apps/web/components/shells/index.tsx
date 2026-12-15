'use client';

import { usePathname, useRouter } from 'next/navigation';
import { useEffect, useRef, useState, type ReactNode } from 'react';

import { AppShell, ShellSkeleton, sharedApp } from '@/components/shell';
import { workspaceKind, type WorkspaceKind } from '@/lib/me';
import { homeHref, type AppName } from '@/lib/nav';
import { rememberedKind, useShop } from '@/lib/shop';

/**
 * Network-first shells (D1–D5, hard rules 2 and 3). Each route group draws its own
 * app's frame: `(seller)` the Network, `(workstation)` the Workstation, `(studio)`
 * the Creator Studio, `(shared)` the app the member came from.
 *
 * The workspace's kind is the one `/me` confirmed; before it answers, the kind this
 * browser last confirmed (`localStorage['ecomsbd.kind']`) may draw the frame at once.
 * With neither, or when the remembered kind does not fit this group, the frame is a
 * skeleton until `/me` answers: never a nav, shop name or brand from defaults. A
 * creator in a seller group goes to the Studio, a seller in the Studio to the Network.
 */
function useKind(): { kind: WorkspaceKind | null; confirmed: boolean } {
  const { me, current, switchingTo } = useShop();
  const [remembered] = useState(rememberedKind);
  // U1: while a switch the person asked for is landing, the frame follows the
  // workspace they chose, unconfirmed. The old /me must not send them to the
  // other app (or, on a Studio page, let R2 switch them straight back).
  if (me && switchingTo) {
    const target = me.tenants.find((tenant) => tenant.id === switchingTo);
    return { kind: target ? workspaceKind(target) : null, confirmed: false };
  }
  if (me) return { kind: workspaceKind(current ?? undefined), confirmed: true };
  return { kind: remembered, confirmed: false };
}

/** A seller may open `/studio` itself: it offers to make their Creator Studio. */
function sellerMayStay(pathname: string): boolean {
  return pathname.replace(/\/+$/, '') === '/studio';
}

export function AppLayout({ app, children }: { app: AppName; children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname() ?? '';
  const { me, switchShop } = useShop();
  const { kind, confirmed } = useKind();
  const want: WorkspaceKind = app === 'studio' ? 'CREATOR' : 'SELLER';
  // R2: a seller who already has a Studio is switched to it on any Studio page.
  const ownStudio =
    app === 'studio' && confirmed && kind === 'SELLER'
      ? (me?.tenants.find((t) => workspaceKind(t) === 'CREATOR') ?? null)
      : null;
  const sellerInStudio = app === 'studio' && kind === 'SELLER' && !ownStudio && sellerMayStay(pathname);
  const wrong = confirmed && kind !== null && kind !== want && !sellerInStudio && !ownStudio;
  const switched = useRef<string | null>(null);

  useEffect(() => {
    if (wrong && kind) router.replace(homeHref(kind));
  }, [wrong, kind, router]);

  useEffect(() => {
    if (!ownStudio || switched.current === ownStudio.id) return;
    switched.current = ownStudio.id;
    void switchShop(ownStudio.id).catch(() => router.replace(homeHref('SELLER')));
  }, [ownStudio, switchShop, router]);

  if (sellerInStudio) {
    return (
      <AppShell app="network" remember={false}>
        {children}
      </AppShell>
    );
  }
  if (kind !== want) return <ShellSkeleton />;
  return <AppShell app={app}>{children}</AppShell>;
}

/** Team, notifications, feedback and plans: inside the app the member came from. */
export function SharedLayout({ children }: { children: ReactNode }) {
  const { kind } = useKind();
  if (!kind) return <ShellSkeleton />;
  return (
    <AppShell app={sharedApp(kind)} remember={false}>
      {children}
    </AppShell>
  );
}
