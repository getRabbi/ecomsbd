'use client';

import { useState } from 'react';

import { toast } from '@/components/glass/toast';
import { api } from '@/lib/api';
import { mayEditShopProfile } from '@/lib/features';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';

/** Asking our team for the blue tick (`POST /network/verification/submit`). */
export function useTick(onSent: () => void) {
  const { t } = useSession();
  const { me, can, reload } = useShop();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  return {
    may: can('settings.manage') || mayEditShopProfile(me, can),
    busy,
    error,
    ask: async () => {
      setBusy(true);
      setError(null);
      try {
        await api.post('/network/verification/submit');
        toast(t('s.shop.asked'));
        onSent();
        reload();
      } catch (caught) {
        setError(caught);
      } finally {
        setBusy(false);
      }
    },
  };
}
