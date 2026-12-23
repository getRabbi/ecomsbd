'use client';

import { useSearchParams } from 'next/navigation';
import { useEffect, useState } from 'react';

import { Problem, problem, useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import { CaseState, SEVERITY, STATUS, TYPES, type Case, type Severity } from '@/components/admin/Cases';
import { Facts, Loaded, PageHead, Panel, ShopLink, words } from '@/components/admin/parts';
import { when } from '@/lib/admin-promos';

/** One case: what was written, the answers and notes, and what to do next. */

type Message = {
  id: string;
  kind: 'REPLY' | 'NOTE';
  body: string;
  author: string;
  delivery: { in_app?: boolean; email?: string };
  created_at: string;
};
type Detail = Case & { messages: Message[]; from_app: { screen?: string; app_version?: string; platform?: string }; has_screenshot: boolean };

const EMAIL: Record<string, string> = {
  SENT: 'e-mail sent',
  NO_EMAIL: 'no e-mail address on the account',
  NOT_CONFIGURED: 'e-mail is not set up',
  REJECTED: 'the e-mail was refused',
};

function delivered({ in_app, email }: Message['delivery']): string {
  return `${in_app ? 'In their app' : 'Not in their app'}, ${EMAIL[email ?? ''] ?? 'the e-mail failed'}.`;
}

export default function CaseOnePage() {
  const id = useSearchParams().get('id') ?? '';
  const known = /^[0-9a-f-]{36}$/i.test(id);
  const found = useAdminData<Detail>(known ? `/support-cases/${id}` : null);
  if (!known) return <Problem text="This link names no case." />;
  return <Loaded from={found}>{(row) => <One key={row.id} row={row} reload={found.reload} />}</Loaded>;
}

function One({ row, reload }: { row: Detail; reload: () => void }) {
  return (
    <>
      <PageHead title={row.subject.length > 90 ? `${row.subject.slice(0, 90)}…` : row.subject} hint={`${row.reference} · opened ${when(row.created_at)}`}>
        <CaseState row={row} />
      </PageHead>
      <div className="admin__split">
        <div className="admin__stack">
          <Panel title="What was written">
            <p className="admin__text">{row.detail ?? row.subject}</p>
            {row.has_screenshot ? <Screenshot id={row.id} /> : null}
          </Panel>
          {row.messages.length ? (
            <Panel title="Answers and notes">
              <ul className="admin__talk" data-testid="case-messages">
                {row.messages.map((message) => (
                  <li key={message.id} data-kind={message.kind}>
                    <p className="admin__text">{message.body}</p>
                    <p className="table__sub">
                      {message.kind === 'REPLY' ? 'Answer to the shop' : 'Note for staff'} · {message.author} · {when(message.created_at)}
                      {message.kind === 'REPLY' ? ` · ${delivered(message.delivery)}` : ''}
                    </p>
                  </li>
                ))}
              </ul>
            </Panel>
          ) : null}
          <Write row={row} reload={reload} />
        </div>
        <div className="admin__stack">
          <Panel title="About it">
            <Facts
              items={[
                ['Shop', <ShopLink key="shop" id={row.tenant_id} name={row.shop_name} />],
                ['Kind', row.case_type === 'FEEDBACK' ? 'Feedback' : (TYPES[row.case_type] ?? words(row.case_type))],
                ['Page', row.from_app.screen],
                ['Sent from', [row.from_app.platform, row.from_app.app_version].filter(Boolean).join(' ')],
                ['Solved', row.resolved_at ? when(row.resolved_at) : null],
                ['How it was solved', row.resolution],
              ]}
            />
          </Panel>
          <Handle row={row} reload={reload} />
        </div>
      </div>
    </>
  );
}

function Screenshot({ id }: { id: string }) {
  const { call } = useAdmin();
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  useEffect(() => {
    let made: string | null = null;
    let live = true;
    call<Blob>(`/feedback/${id}/screenshot`, { as: 'blob' }).then(
      (picture) => {
        if (!live) return;
        made = URL.createObjectURL(picture);
        setUrl(made);
      },
      (caught: unknown) => live && setFailed(problem(caught)),
    );
    return () => {
      live = false;
      if (made) URL.revokeObjectURL(made);
    };
  }, [call, id]);
  if (failed) return <Problem text={failed} />;
  // A picture out of this browser's memory: no image service can fetch it.
  // eslint-disable-next-line @next/next/no-img-element
  return url ? <img className="admin__shot" src={url} alt="The screen the person sent" /> : <p className="card__hint">Loading the picture…</p>;
}

function Write({ row, reload }: { row: Detail; reload: () => void }) {
  const { call } = useAdmin();
  const [kind, setKind] = useState<Message['kind']>(row.tenant_id ? 'REPLY' : 'NOTE');
  const [text, setText] = useState('');
  const [then, setThen] = useState('');
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);

  async function send() {
    setBusy(true);
    setFailed(null);
    try {
      await call(`/support-cases/${row.id}/messages`, { method: 'POST', body: { kind, body: text.trim(), status: then || null } });
      setText('');
      setThen('');
      reload();
    } catch (caught) {
      setFailed(problem(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Panel title="Write">
      <div className="admin__tabs" role="group" aria-label="Who reads it">
        <button type="button" aria-pressed={kind === 'REPLY'} disabled={!row.tenant_id} onClick={() => setKind('REPLY')} data-testid="case-reply">
          Answer to the shop
        </button>
        <button type="button" aria-pressed={kind === 'NOTE'} onClick={() => setKind('NOTE')} data-testid="case-note">
          Note for staff
        </button>
      </div>
      <p className="card__hint">
        {kind === 'REPLY' ? 'They get it in the app and by e-mail. Write in their language. They cannot answer inside the app: they reply to the e-mail or send new feedback.' : 'Only people of this panel read it.'}
      </p>
      <textarea className="input" rows={5} maxLength={2000} aria-label="Your text" value={text} onChange={(event) => setText(event.target.value)} data-testid="case-text" />
      <div className="admin__row">
        <label className="field">
          <span className="field__label">And then</span>
          <select className="input" value={then} onChange={(event) => setThen(event.target.value)} data-testid="case-then">
            <option value="">{row.status === 'OPEN' ? 'It is being looked at' : 'Leave the state as it is'}</option>
            <option value="WAITING_ON_SELLER">{STATUS.WAITING_ON_SELLER}</option>
            <option value="WAITING_ON_PROVIDER">{STATUS.WAITING_ON_PROVIDER}</option>
            <option value="RESOLVED">{STATUS.RESOLVED}</option>
          </select>
        </label>
        <button type="button" className="btn btn--primary" disabled={busy || text.trim().length < 2} onClick={() => void send()} data-testid="case-send">
          {kind === 'REPLY' ? 'Send the answer' : 'Save the note'}
        </button>
      </div>
      <Problem text={failed} />
    </Panel>
  );
}

function Handle({ row, reload }: { row: Detail; reload: () => void }) {
  const { call, identity } = useAdmin();
  const [status, setStatus] = useState(row.status);
  const [severity, setSeverity] = useState<Severity>(row.severity);
  const [who, setWho] = useState(row.assigned_to ?? '');
  const [how, setHow] = useState(row.resolution ?? '');
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const over = status === 'RESOLVED' || status === 'CLOSED';
  const changed = status !== row.status || severity !== row.severity || who.trim() !== (row.assigned_to ?? '') || (over && how.trim() !== (row.resolution ?? ''));

  async function change() {
    setBusy(true);
    setFailed(null);
    try {
      await call(`/support-cases/${row.id}`, { method: 'PATCH', body: { status, severity, assigned_to: who.trim(), ...(over ? { resolution: how.trim() } : {}) } });
      reload();
    } catch (caught) {
      setFailed(problem(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Panel title="Handle it">
      <label className="field">
        <span className="field__label">State</span>
        <select className="input" value={status} onChange={(event) => setStatus(event.target.value)} data-testid="case-state">
          {Object.entries(STATUS).map(([code, name]) => (
            <option key={code} value={code}>
              {name}
            </option>
          ))}
        </select>
      </label>
      {over ? (
        <label className="field">
          <span className="field__label">How it was solved (staff read it)</span>
          <textarea className="input" rows={3} maxLength={4000} value={how} onChange={(event) => setHow(event.target.value)} data-testid="case-how" />
        </label>
      ) : null}
      <label className="field">
        <span className="field__label">How urgent</span>
        <select className="input" value={severity} onChange={(event) => setSeverity(event.target.value as Severity)}>
          {Object.entries(SEVERITY).map(([code, name]) => (
            <option key={code} value={code}>
              {name}
            </option>
          ))}
        </select>
      </label>
      <label className="field">
        <span className="field__label">Who has it</span>
        <input className="input" maxLength={120} autoComplete="off" value={who} onChange={(event) => setWho(event.target.value)} data-testid="case-who" />
      </label>
      <div className="admin__row">
        <button type="button" className="btn btn--primary" disabled={busy || !changed || (over && how.trim().length < 2)} onClick={() => void change()} data-testid="case-save">
          Save
        </button>
        {who.trim() !== identity.label ? (
          <button type="button" className="btn btn--ghost" onClick={() => setWho(identity.label)}>
            I take it
          </button>
        ) : null}
      </div>
      <Problem text={failed} />
    </Panel>
  );
}
