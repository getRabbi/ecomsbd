'use client';

import { useEffect, useMemo, useState } from 'react';

import { DealVideo } from '@/components/market/DealVideo';
import { useSession } from '@/lib/session';
import { LISTING_VIDEO, videoProblem, type VideoProblem } from '@/lib/video';

/** "Add a video (optional)": checked here first, so a refusal does not cost an upload. */
export function VideoField({
  file,
  saved,
  onPick,
  onRemove,
}: {
  file: File | null;
  saved: string | null;
  onPick: (file: File) => void;
  onRemove: () => void;
}) {
  const { t } = useSession();
  const [problem, setProblem] = useState<VideoProblem | null>(null);
  const [checking, setChecking] = useState(false);
  const preview = useMemo(() => (file ? URL.createObjectURL(file) : null), [file]);
  useEffect(() => () => void (preview && URL.revokeObjectURL(preview)), [preview]);
  const shown = preview ?? saved;
  return (
    <div className="sl-video" data-testid="listing-video">
      <b>{t('ls.video.title')}</b>
      <small className="sl-soft">{t('ls.video.hint')}</small>
      {shown ? <DealVideo src={shown} label={t('ls.video.title')} /> : null}
      <div className="sl-acts">
        <label className="sf-btn" data-field="video" tabIndex={-1}>
          {t(checking ? 'ls.video.checking' : shown ? 'ls.video.replace' : 'ls.video.pick')}
          <input
            type="file"
            accept="video/mp4"
            hidden
            disabled={checking}
            onChange={async (e) => {
              const picked = e.target.files?.[0];
              e.target.value = '';
              if (!picked) return;
              setChecking(true);
              const found = await videoProblem(picked, LISTING_VIDEO);
              setChecking(false);
              setProblem(found);
              if (!found) onPick(picked);
            }}
          />
        </label>
        {shown ? (
          <button type="button" className="sf-btn" onClick={onRemove}>
            {t('ls.video.remove')}
          </button>
        ) : null}
      </div>
      {problem ? (
        <p className="notice notice--warn" role="alert">
          {t(`ls.video.err.${problem}`)}
        </p>
      ) : null}
      {file ? <small className="sl-soft">{t('ls.video.later')}</small> : null}
    </div>
  );
}
