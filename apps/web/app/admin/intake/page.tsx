'use client';

import { useState } from 'react';

import { Field, Problem, problem, useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import { Chip, List, Loaded, PageHead, Panel } from '@/components/admin/parts';
import { ReasonAction } from '@/components/admin/ReasonAction';
import { when } from '@/lib/admin-promos';

/** The rules the app and the browser extension read orders from chats with. One version is used everywhere. */

type Version = { version: number; active: boolean; payload: unknown; created_by: string; note: string | null; created_at: string; activated_at: string | null; activated_by: string | null };

export default function IntakePage() {
  const admin = useAdmin();
  const list = useAdminData<Version[]>('/intake-rules');
  const [text, setText] = useState<string | null>(null);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const mayWrite = admin.can('admin.feature_flag_write');

  async function save() {
    let payload: unknown;
    try {
      payload = JSON.parse(text ?? '');
    } catch (caught) {
      setFailed(`This is not valid JSON: ${(caught as Error).message}`);
      return;
    }
    setBusy(true);
    setFailed(null);
    try {
      await admin.call('/intake-rules', { method: 'POST', body: { payload, note: note.trim() || null } });
      setText(null);
      setNote('');
      list.reload();
    } catch (caught) {
      setFailed(problem(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHead title="Order reading" hint="How the app and the browser extension find an order in a chat. When Messenger or WhatsApp changes, a developer writes a new version here." />
      <Panel title="Versions">
        <Loaded from={list}>
          {(rows) => (
            <List
              rows={rows}
              rowKey={(row) => String(row.version)}
              empty="No version yet: the app uses the rules it came with."
              testId="intake-versions"
              columns={[
                {
                  head: 'Version',
                  cell: (row) => (
                    <>
                      <strong>{row.version}</strong> {row.active ? <Chip tone="good">In use</Chip> : null}
                    </>
                  ),
                },
                { head: 'Note', wide: true, cell: (row) => row.note ?? '—' },
                {
                  head: 'Made',
                  cell: (row) => (
                    <>
                      {when(row.created_at)}
                      <div className="table__sub">{row.created_by}</div>
                    </>
                  ),
                },
                { head: 'Last put to use', cell: (row) => (row.activated_at ? `${when(row.activated_at)}, ${row.activated_by}` : 'never') },
                {
                  head: '',
                  cell: (row) => (
                    <div className="admin__row">
                      <button type="button" className="btn btn--ghost btn--sm" onClick={() => setText(JSON.stringify(row.payload, null, 2))}>
                        {mayWrite ? 'Copy to a new one' : 'Look'}
                      </button>
                      {mayWrite && !row.active ? (
                        <ReasonAction
                          label="Use this one"
                          warn="Every phone and browser of every shop reads orders with this version, within some hours. To go back, use the old version again."
                          testId="intake-activate"
                          run={async (reason) => {
                            await admin.call(`/intake-rules/${row.version}/activate`, { method: 'POST', body: { reason } });
                            list.reload();
                          }}
                        />
                      ) : null}
                    </div>
                  ),
                },
              ]}
            />
          )}
        </Loaded>
      </Panel>
      {text !== null ? (
        <Panel title={mayWrite ? 'New version' : 'The rules'} hint={mayWrite ? 'Saving it changes nothing yet. It works when you put it to use.' : undefined}>
          <Field label="Rules (JSON)">
            <textarea className="input admin__code" rows={18} spellCheck={false} readOnly={!mayWrite} value={text} onChange={(event) => setText(event.target.value)} />
          </Field>
          {mayWrite ? (
            <Field label="What is different">
              <input className="input" maxLength={200} value={note} onChange={(event) => setNote(event.target.value)} />
            </Field>
          ) : null}
          <div className="admin__row">
            {mayWrite ? (
              <button type="button" className="btn btn--primary" disabled={busy || note.trim().length < 3} onClick={() => void save()}>
                Save the version
              </button>
            ) : null}
            <button type="button" className="btn btn--ghost" onClick={() => setText(null)}>
              Close
            </button>
          </div>
          <Problem text={failed} />
        </Panel>
      ) : null}
    </>
  );
}
