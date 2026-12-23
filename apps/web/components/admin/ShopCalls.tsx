'use client';

import { useState } from 'react';

import { Problem, problem, useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import { CallReport } from '@/components/admin/CallReport';
import { Chip, Facts, List, Loaded, Panel, words, type Tone } from '@/components/admin/parts';
import { when } from '@/lib/admin-promos';

/** A shop's confirmation calls: what it can still use, its own intro recordings, and its calls. */

type Credits = {
  free_launch: boolean;
  has_credit: boolean;
  allowance_limit: number;
  allowance_used: number;
  pack_calls_remaining: number;
  packs: { id: string; calls: number; remaining: number; expires_at: string; source: string; granted_by: string; reason: string }[];
  shop_today: number;
  shop_cap: number;
  global_today: number;
  global_cap: number;
};
type Intros = {
  shop_name: string;
  script: string;
  versions: {
    version: number;
    state: string;
    source: string;
    shop_name: string;
    byte_size: number;
    duration_ms: number | null;
    created_by: string;
    created_at: string;
    approved_at: string | null;
    retired_reason: string | null;
  }[];
};

const INTRO: Record<string, [Tone, string]> = {
  READY: ['warn', 'Waits for the seller to listen'],
  ON: ['good', 'In use'],
  RETIRED: ['neutral', 'Old'],
};

export function ShopCalls({ id }: { id: string }) {
  const { can } = useAdmin();
  const credits = useAdminData<Credits>(can('admin.billing_read') ? `/voice/credits/${id}` : null);
  return (
    <>
      {can('admin.billing_read') ? (
        <Panel title="Calls it can still make">
          <Loaded from={credits}>
            {(row) => (
              <>
                <Facts
                  items={[
                    ['This month', row.free_launch ? 'free for now' : row.allowance_limit < 0 ? 'no limit' : `${row.allowance_used} of ${row.allowance_limit} used`],
                    ['Extra calls left', row.pack_calls_remaining],
                    ['Today', `${row.shop_today} of ${row.shop_cap}`],
                    ['Today, all shops', `${row.global_today} of ${row.global_cap}`],
                  ]}
                />
                {row.has_credit ? null : <p className="admin__effect">No calls left: customers of this shop are not called.</p>}
                {row.packs.length ? (
                  <List
                    rows={row.packs}
                    rowKey={(pack) => pack.id}
                    empty=""
                    columns={[
                      { head: 'Extra calls', cell: (pack) => `${pack.remaining} of ${pack.calls} left` },
                      { head: 'Until', cell: (pack) => when(pack.expires_at) },
                      {
                        head: 'From',
                        wide: true,
                        cell: (pack) => (
                          <>
                            {words(pack.source)}
                            <div className="table__sub">
                              {pack.granted_by}: {pack.reason}
                            </div>
                          </>
                        ),
                      },
                    ]}
                  />
                ) : null}
              </>
            )}
          </Loaded>
        </Panel>
      ) : null}
      <IntroPanel id={id} />
      <CallReport shop={id} />
    </>
  );
}

function IntroPanel({ id }: { id: string }) {
  const { call, can } = useAdmin();
  const intros = useAdminData<Intros>(`/voice/intros/${id}`);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);

  async function upload() {
    if (!file) return;
    const body = new FormData();
    body.append('file', file);
    setBusy(true);
    setFailed(null);
    try {
      await call(`/voice/intros/${id}`, { method: 'PUT', body });
      setFile(null);
      intros.reload();
    } catch (caught) {
      setFailed(problem(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Panel title="Its own words at the start of a call" hint="Customers hear it only after the seller listened to it and turned it on.">
      <Loaded from={intros}>
        {({ script, versions }) => (
          <>
            <Facts items={[['What to say in the recording', <span key="script" className="admin__text">{script}</span>]]} />
            <List
              rows={versions}
              rowKey={(row) => String(row.version)}
              empty="No recording yet. The usual voice says the shop's name."
              testId="intros"
              columns={[
                { head: 'Recording', cell: (row) => `${row.version}, ${row.source === 'UPLOAD' ? 'uploaded' : words(row.source)}` },
                {
                  head: 'State',
                  cell: (row) => {
                    const [tone, text] = INTRO[row.state] ?? ['neutral', words(row.state)];
                    return <Chip tone={tone}>{text}</Chip>;
                  },
                },
                { head: 'Length', cell: (row) => (row.duration_ms === null ? '—' : `${(row.duration_ms / 1000).toFixed(1)} s`) },
                { head: 'Made', cell: (row) => `${row.created_by}, ${when(row.created_at)}` },
              ]}
            />
            {can('admin.voice_audio_write') ? (
              <div className="admin__row">
                <label className="field">
                  <span className="field__label">New recording (WAV or MP3, up to 2 MB)</span>
                  <input key={versions.length} className="input" type="file" accept="audio/wav,audio/mpeg,.wav,.mp3" onChange={(event) => setFile(event.target.files?.[0] ?? null)} data-testid="intro-file" />
                </label>
                <button type="button" className="btn btn--primary" disabled={!file || busy} onClick={() => void upload()} data-testid="intro-upload">
                  Upload
                </button>
              </div>
            ) : null}
            <Problem text={failed} />
          </>
        )}
      </Loaded>
    </Panel>
  );
}
