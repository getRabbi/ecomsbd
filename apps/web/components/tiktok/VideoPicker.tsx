'use client';

import { useCallback, useEffect, useState } from 'react';

import { Drawer, EmptyState, ErrorState, LoadingBlock } from '@/components/ui';
import { api } from '@/lib/api';
import { useSession } from '@/lib/session';
import { given, tiktokProblem, whenLine, type TikTokVideo } from '@/lib/tiktok';

import { Cover } from './Cover';
import styles from './tiktok.module.css';

/** One call to the API takes at most this many. */
const MOST = 20;

interface Page {
  items: TikTokVideo[];
  cursor: number | null;
}

/**
 * The account's own public videos, page by page, straight from TikTok. They are fetched only
 * when asked for (no silent refresh), and only the ticked ones are saved.
 */
export function VideoPicker({ accountId, onClose, onAdded }: { accountId: string; onClose: () => void; onAdded: (text: string) => void }) {
  const { t, locale } = useSession();
  const [videos, setVideos] = useState<TikTokVideo[] | null>(null);
  const [cursor, setCursor] = useState<number | null>(null);
  const [picked, setPicked] = useState<ReadonlySet<string>>(new Set());
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState<unknown>(null);

  /** One page, put after what is already shown. State changes only once TikTok has answered. */
  const load = useCallback((from: number | null, live: () => boolean) =>
    api.get<Page>(`/social/tiktok/${accountId}/videos`, from ? { cursor: from } : undefined).then(
      (page) => {
        if (!live()) return;
        setVideos((before) => {
          const kept = from ? before ?? [] : [];
          const seen = new Set(kept.map((v) => v.video_id));
          return [...kept, ...page.items.filter((v) => !seen.has(v.video_id))];
        });
        setCursor(page.cursor);
        setBusy(false);
      },
      (caught: unknown) => {
        if (!live()) return;
        setError(caught);
        setBusy(false);
      },
    ), [accountId]);

  useEffect(() => {
    let live = true;
    void load(null, () => live);
    return () => { live = false; };
  }, [load]);

  function again(from: number | null) {
    setBusy(true);
    setError(null);
    void load(from, () => true);
  }

  function toggle(id: string) {
    const next = new Set(picked);
    if (!next.delete(id) && next.size < MOST) next.add(id);
    setPicked(next);
  }

  async function add() {
    setBusy(true);
    setError(null);
    try {
      const done = await api.post<{ added: string[]; missing: string[] }>(
        `/social/tiktok/${accountId}/import`, { video_ids: [...picked] },
      );
      const lines = [t('tt.pick.added', { n: given(done.added.length, locale) })];
      if (done.missing.length) lines.push(t('tt.pick.missing', { n: given(done.missing.length, locale) }));
      onAdded(lines.join(' '));
    } catch (caught) {
      setError(caught);
      setBusy(false);
    }
  }

  const known = error ? tiktokProblem(error) : null;
  return (
    <Drawer title={t('tt.pick.title')} onClose={onClose} wide>
      <div className="stack">
        <p className="muted">{t('tt.pick.hint')}</p>
        {error ? (
          known ? <p className="notice notice--warn" role="alert">{t(known)}</p> : <ErrorState error={error} onRetry={() => again(cursor)} />
        ) : null}
        {!videos && busy ? <LoadingBlock rows={3} columns={4} /> : null}
        {videos && !videos.length ? <EmptyState title={t('tt.pick.empty')} /> : null}
        {videos?.length ? (
          <ul className={styles.videos}>
            {videos.map((v) => (
              <li key={v.video_id}>
                <label className={styles.video}>
                  <span style={{ position: 'relative' }}>
                    <Cover url={v.cover_url} seconds={v.duration_seconds} />
                    <input
                      className={styles.tick} type="checkbox" checked={v.item_id !== null || picked.has(v.video_id)}
                      disabled={v.item_id !== null || busy} onChange={() => toggle(v.video_id)}
                    />
                  </span>
                  <span className={styles.caption}>{v.title ?? whenLine(v.published_at, locale)}</span>
                  <span className="muted">
                    {v.item_id !== null ? t('tt.pick.have') : `${given(v.views, locale)} ${t('tt.perf.views')} · ${given(v.likes, locale)} ${t('tt.perf.likes')}`}
                  </span>
                </label>
              </li>
            ))}
          </ul>
        ) : null}
        <div className={`toolbar toolbar--flat ${styles.bar}`}>
          <button type="button" className="btn btn--primary" disabled={busy || !picked.size} onClick={() => void add()}>
            {t('tt.pick.add', { n: given(picked.size, locale) })}
          </button>
          {cursor ? <button type="button" className="btn" disabled={busy} onClick={() => again(cursor)}>{t('tt.pick.more')}</button> : null}
        </div>
      </div>
    </Drawer>
  );
}
