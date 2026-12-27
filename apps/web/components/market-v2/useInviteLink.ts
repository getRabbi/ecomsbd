'use client';

import { useState } from 'react';

import { toast } from '@/components/glass/toast';
import { api } from '@/lib/api';
import { useSession } from '@/lib/session';

/** The shop's own invite link, made at the first press and copied. */
export function useInviteLink() {
  const { t } = useSession();
  const [url, setUrl] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<unknown>(null);

  async function copy() {
    setBusy(true);
    setProblem(null);
    try {
      const link = url ?? (await api.post<{ url: string }>('/network/invite-link', {})).url;
      setUrl(link);
      // Some browsers refuse a copy that comes this long after the press: then the link is shown.
      await navigator.clipboard.writeText(link).then(
        () => {
          setCopied(true);
          toast(t('mv.h.copied'));
        },
        () => setCopied(false),
      );
    } catch (caught) {
      setProblem(caught);
    } finally {
      setBusy(false);
    }
  }

  return { url, copied, busy, problem, copy };
}
