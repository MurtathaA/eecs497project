import { useEffect, useRef, useState } from 'react';
import { Link, useOutletContext, useSearchParams } from 'react-router-dom';
import { useAuth } from '../auth/Auth.jsx';
import { useResource, ResourceState, message } from '../api/resources.jsx';
import { PageHeading, Field, FormError, ConfirmDialog, EmptyState } from '../components/UI.jsx';

const labels = { draft: 'Draft', pending: 'Pending', sending: 'Sending', accepted: 'Provider accepted', delivered: 'Delivered', partially_failed: 'Partially failed', failed: 'Failed', simulated: 'Simulated · no message sent', cancelled: 'Cancelled', blocked: 'Blocked', uncertain: 'Uncertain · review provider records' };
const statusLabel = (status) => labels[status] || status;
const time = (value) => value ? new Date(value).toLocaleString() : 'Not yet';
const errorMessage = (error) => error.status === 429 ? 'Too many notification actions. Please wait before trying again.'
  : error.status === 413 ? 'This notification is too large. Reduce the recipient selection or message length.'
  : error.status === 409 || error.status === 422 ? `${error.message} ${Object.values(error.fields || {}).filter(v => typeof v === 'string').join(' ')}` : message(error);
const selections = (event) => Array.from(event.target.selectedOptions, option => option.value);
const toggle = (list = [], value) => list.includes(value) ? list.filter(item => item !== value) : [...list, value];

function LegacyNotifications() {
  const { organizationId } = useOutletContext();
  const api = `/api/organizations/${encodeURIComponent(organizationId)}/notifications`;
  const [params, setParams] = useSearchParams();
  const [notice, setNotice] = useState('');
  const view = params.toString();
  useEffect(() => { document.querySelector('.notifications-page h1')?.focus(); }, [view]);
  const options = useResource(`${api}/options`);
  const tab = params.get('tab') || 'history';
  const id = params.get('id'), editing = params.get('edit');
  return <div className="notifications-page">
    <PageHeading title="Notifications" eyebrow="COMMUNICATIONS" actions={<Link className="button primary" to="?compose=1">New Notification</Link>}>Legacy simulation tools. Email and SMS delivery is permanently disabled.</PageHeading>
    <nav className="actions notification-tabs" aria-label="Notification sections">
      {[['history', 'Notification History'], ['compose', 'Compose Notification'], ['templates', 'Message Templates'], ['settings', 'Notification Settings']].map(([key, label]) => <Link key={key} className="button" aria-current={(key === 'compose' ? params.has('compose') || editing : tab === key && !id && !params.has('compose') && !editing) ? 'page' : undefined} to={key === 'compose' ? '?compose=1' : `?tab=${key}`}>{label}</Link>)}
    </nav>
    {notice && <p role="status" className="notice success">{notice}</p>}
    <ResourceState resource={options}>{options.data && <>
      <ProviderNotice providers={options.data.providers} />
      {params.has('compose') || editing ? <Compose key={params.toString()} api={api} options={options.data} params={params} editing={editing} navigate={setParams} />
        : id ? <NotificationDetail key={id} api={api} id={id} options={options.data} navigate={setParams} />
        : tab === 'templates' ? <Templates api={api} options={options.data} refresh={options.retry} />
        : tab === 'settings' ? <Settings key={options.data.settings.revision} api={api} options={options.data} refresh={options.retry} onSaved={() => setNotice('Notification settings saved.')} />
        : <History api={api} options={options.data} />}
    </>}</ResourceState>
  </div>;
}

function ProviderNotice({ providers }) {
  return <aside className="notice" aria-label="Delivery availability"><strong>Delivery mode</strong>{Object.entries(providers).map(([channel, info]) => <p key={channel}>{channel === 'email' ? 'Email' : 'SMS'}: {info.label}</p>)}<p>Simulation records a demonstration attempt and never contacts a real address or phone number. Distribute any real communications yourself outside Volunteer Desk.</p></aside>;
}

function History({ api, options }) {
  const [filters, setFilters] = useState({ q: '', type: '', status: '', channel: '', event_id: '', date_from: '', date_to: '', sort: 'newest' });
  const [offset, setOffset] = useState(0);
  const params = new URLSearchParams(Object.entries({ ...filters, offset, limit: 25 }).filter(([, value]) => value !== ''));
  const resource = useResource(`${api}?${params}`);
  function change(key, value) { setFilters({ ...filters, [key]: value }); setOffset(0); }
  return <ResourceState resource={resource}>{resource.data && <>
    <section className="stats-grid notification-stats" aria-label="Notification summary">
      {[['sent', 'Notifications sent / provider accepted'], ['pending', 'Pending notifications'], ['failed', 'Failed / needs review'], ['drafts', 'Saved drafts'], ['simulated', 'Simulated notifications']].map(([key, label]) => <article className="stat-card" key={key}><span>{label}</span><strong>{resource.data.summary[key]}</strong></article>)}
    </section>
    <section className="panel"><h2>Notification History</h2><div className="notification-filters">
      <Field label="Search notifications"><input type="search" value={filters.q} maxLength={200} onChange={event => change('q', event.target.value)} /></Field>
      <Field label="Notification type"><select value={filters.type} onChange={event => change('type', event.target.value)}><option value="">All types</option>{Object.entries(options.types).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></Field>
      <Field label="Delivery status"><select value={filters.status} onChange={event => change('status', event.target.value)}><option value="">All statuses</option>{Object.entries(labels).filter(([key]) => key !== 'blocked').map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></Field>
      <Field label="Communication channel"><select value={filters.channel} onChange={event => change('channel', event.target.value)}><option value="">All channels</option><option value="email">Email</option><option value="sms">SMS</option></select></Field>
      <Field label="Filter by event"><select value={filters.event_id} onChange={event => change('event_id', event.target.value)}><option value="">All events</option>{options.events.map(e => <option value={e.id} key={e.id}>{e.name}</option>)}</select></Field>
      {['date_from', 'date_to'].map(key => <Field key={key} label={key === 'date_from' ? 'From date (UTC)' : 'Through date (UTC)'}><input type="date" value={filters[key]} onChange={event => change(key, event.target.value)} /></Field>)}
      <Field label="Sort notifications"><select value={filters.sort} onChange={event => change('sort', event.target.value)}>{[['newest', 'Newest first'], ['oldest', 'Oldest first'], ['subject', 'Subject'], ['status', 'Status']].map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></Field>
    </div>
    {resource.data.notifications.length === 0 ? <EmptyState title="No notifications to show" action={<Link className="button primary" to="?compose=1">Compose your first notification</Link>}>Create an announcement or choose recipients from an event or published schedule.</EmptyState> : <div className="table-scroll"><table><thead><tr>{['Subject', 'Type', 'Recipients', 'Channel', 'Created', 'Status'].map(label => <th key={label} scope="col">{label}</th>)}</tr></thead><tbody>{resource.data.notifications.map(n => <tr key={n.id}>
      <td><Link to={`?id=${n.id}`}>{n.subject}</Link></td><td>{options.types[n.type]}</td><td>{n.recipient_count ?? 'Draft · preview recipients'}</td><td>{n.channels.join(' + ')}{n.modes?.includes('simulation') && <small> · Includes simulation</small>}</td><td>{time(n.created_at)}</td><td>{statusLabel(n.status)}</td>
    </tr>)}</tbody></table></div>}
    <div className="actions"><button disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 25))}>Previous notifications</button><span>{resource.data.page.total} notifications</span><button disabled={!resource.data.page.has_more} onClick={() => setOffset(offset + 25)}>Next notifications</button></div>
    </section>
    {options.contexts.length > 0 && <section className="panel"><h2>Workflow notifications ready to compose</h2><p>These are saved workflow changes, not sent messages. Review recipients and content before authorizing delivery.</p><ul>{options.contexts.map(c => <li key={c.id}><Link to={`?compose=1&context=${c.id}&type=${c.type}`}>{c.title}</Link> · {time(c.created_at)}</li>)}</ul></section>}
  </>}</ResourceState>;
}

function Compose({ api, options, params, editing, navigate }) {
  const existing = useResource(editing ? `${api}/${encodeURIComponent(editing)}` : `${api}/options`);
  if (editing) return <ResourceState resource={existing}>{existing.data && (existing.data.notification.status === 'draft'
    ? <Composer key={editing} api={api} options={options} params={params} saved={existing.data.notification} navigate={navigate} />
    : <p role="alert">This notification is already authorized. <Link to={`?id=${editing}`}>Open delivery details</Link>.</p>)}</ResourceState>;
  return <Composer api={api} options={options} params={params} navigate={navigate} />;
}

function Composer({ api, options, params, saved, navigate }) {
  const { client } = useAuth();
  const initialType = params.get('type') in options.types ? params.get('type') : 'custom_announcement';
  const preferred = options.settings.default_templates[initialType] || `builtin:${initialType}`;
  const initialTemplate = options.templates.find(t => t.id === preferred) || options.templates.find(t => t.id === `builtin:${initialType}`);
  const event = params.get('event') || null, context = params.get('context') || null;
  const channel = options.settings.default_channel;
  const [form, setForm] = useState(saved?.payload || { type: initialType, subject: initialTemplate.subject, message: initialTemplate.message,
    channels: channel === 'both' ? ['email', 'sms'] : [channel], event_id: event, role_id: params.get('role') || null, context_id: context,
    recipients: { volunteer_ids: [], group_ids: [], event_ids: event && ['event_reminder', 'assignment_confirmation', 'event_cancellation'].includes(initialType) ? [event] : [], role_ids: [], exclude_ids: [], context: Boolean(context), eligible_unassigned: initialType === 'replacement_request' && Boolean(params.get('role')) } });
  const [templateId, setTemplateId] = useState(preferred), [review, setReview] = useState(null), [confirmed, setConfirmed] = useState(false), [dialog, setDialog] = useState(false);
  const [query, setQuery] = useState(''), [offset, setOffset] = useState(0), [busy, setBusy] = useState(false), [error, setError] = useState(''), [fields, setFields] = useState({});
  const savedRow = useRef(saved), createKey = useRef(crypto.randomUUID()), sendKey = useRef(crypto.randomUUID()), pending = useRef(false);
  const orgApi = api.slice(0, -'/notifications'.length);
  const people = useResource(`${orgApi}/volunteers?${new URLSearchParams({ q: query, limit: 50, offset })}`);
  const roles = options.events.flatMap(e => e.roles.map(r => ({ ...r, event_id: e.id, label: `${e.name} · ${r.name}` })));
  const selectedEvent = options.events.find(e => e.id === form.event_id);
  function change(values) { setForm({ ...form, ...values }); setReview(null); setConfirmed(false); setFields({}); }
  function recipients(values) { change({ recipients: { ...form.recipients, ...values } }); }
  function chooseTemplate(identity) {
    setTemplateId(identity);
    const template = options.templates.find(t => t.id === identity);
    if (template) change({ type: template.type, subject: template.subject, message: template.message });
  }
  async function run(action) {
    if (pending.current) return;
    pending.current = true; setBusy(true); setError(''); setFields({});
    try { await action(); }
    catch (failure) { setError(errorMessage(failure)); setFields(failure.fields || {}); }
    finally { pending.current = false; setBusy(false); }
  }
  async function save() {
    const row = savedRow.current;
    const data = await client.request(row ? `${api}/${row.id}` : api, { method: row ? 'PATCH' : 'POST',
      body: { ...form, ...(row ? { revision: row.revision } : {}) }, headers: row ? {} : { 'Idempotency-Key': createKey.current } });
    savedRow.current = data.notification;
    return data.notification;
  }
  async function send() {
    setDialog(false);
    await run(async () => {
      const row = await save();
      await client.request(`${api}/${row.id}/send`, { method: 'POST', headers: { 'Idempotency-Key': sendKey.current }, body: { revision: row.revision, confirm: true, preview_token: review.preview_token } });
      navigate({ id: row.id });
    });
  }
  return <section className="panel organization-form"><h2>{saved ? 'Edit notification draft' : 'Compose Notification'}</h2>
    <form aria-busy={busy} onSubmit={event => { event.preventDefault(); run(async () => { setReview(await client.request(`${api}/preview`, { method: 'POST', body: form })); setConfirmed(false); }); }}>
      <FormError error={error} />
      <fieldset disabled={busy}><legend>Message</legend>
        <Field label="Message type" hint={fields.type}><select value={form.type} onChange={event => {
          const type = event.target.value, template = options.templates.find(t => t.id === (options.settings.default_templates[type] || `builtin:${type}`));
          setTemplateId(template?.id || ''); change({ type, subject: template?.subject || form.subject, message: template?.message || form.message, context_id: null, recipients: { ...form.recipients, context: false } });
        }}>{Object.entries(options.types).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></Field>
        <Field label="Message template"><select value={templateId} onChange={event => chooseTemplate(event.target.value)}><option value="">Custom message</option>{options.templates.filter(t => t.type === form.type).map(t => <option key={t.id} value={t.id}>{t.name}{t.builtin ? ' · built-in' : ''}</option>)}</select></Field>
        <Field label="Event for message details" hint={fields.event_id}><select value={form.event_id || ''} onChange={event => change({ event_id: event.target.value || null, role_id: null })}><option value="">No event</option>{options.events.map(e => <option key={e.id} value={e.id}>{e.name} · {e.date} · {e.status}</option>)}</select></Field>
        <Field label="Position for message details" hint={fields.role_id}><select value={form.role_id || ''} onChange={event => change({ role_id: event.target.value || null })}><option value="">No position</option>{selectedEvent?.roles.map(r => <option key={r.id} value={r.id}>{r.name}</option>)}</select></Field>
        <Field label="Workflow change" hint={fields.context_id || 'Required for previous and updated assignment placeholders.'}><select value={form.context_id || ''} onChange={event => change({ context_id: event.target.value || null, recipients: { ...form.recipients, context: Boolean(event.target.value) } })}><option value="">No workflow change</option>{options.contexts.filter(c => c.type === form.type).map(c => <option key={c.id} value={c.id}>{c.title} · {time(c.created_at)}</option>)}</select></Field>
        <Field label="Subject" required hint={fields.subject}><input value={form.subject} maxLength={200} required aria-invalid={Boolean(fields.subject)} onChange={event => change({ subject: event.target.value })} /></Field>
        <Field label="Message" required hint={fields.message}><textarea rows={8} value={form.message} maxLength={8000} required aria-invalid={Boolean(fields.message)} onChange={event => change({ message: event.target.value })} /></Field>
        <details><summary>Supported personalized fields</summary><p>Use single braces, for example {'{volunteer_name}'}. Event and assignment fields require matching context. SMS messages allow up to 1,600 personalized characters.</p><p className="notification-placeholders">{options.placeholders.map(p => <code key={p}>{`{${p}}`}</code>)}</p></details>
        <fieldset><legend>Communication channels</legend>{['email', 'sms'].map(c => <label className="qualification-choice" key={c}><input type="checkbox" checked={form.channels.includes(c)} onChange={() => change({ channels: toggle(form.channels, c) })} /> {c === 'email' ? 'Email' : 'SMS'} · {options.providers[c].label}</label>)}</fieldset>
      </fieldset>
      <fieldset disabled={busy}><legend>Recipients</legend><p>Combine criteria below. Each volunteer receives at most one message per selected channel. Only contact information on the volunteer profile is used.</p>
        {form.context_id && <label className="qualification-choice"><input type="checkbox" checked={Boolean(form.recipients.context)} onChange={event => recipients({ context: event.target.checked })} /> Include volunteers affected by this workflow change</label>}
        <label className="qualification-choice"><input type="checkbox" checked={Boolean(form.recipients.all_active)} onChange={event => recipients({ all_active: event.target.checked })} /> All active volunteers</label>
        <Field label="Search individual volunteers"><input type="search" maxLength={200} value={query} onChange={event => { setQuery(event.target.value); setOffset(0); }} /></Field>
        <ResourceState resource={people}><div className="notification-recipient-picker">{people.data?.volunteers.map(v => <label className="qualification-choice" key={v.id}><input type="checkbox" checked={form.recipients.volunteer_ids?.includes(v.id) || false} onChange={() => recipients({ volunteer_ids: toggle(form.recipients.volunteer_ids, v.id) })} /> {v.name} · {v.status}{!v.email && ' · no email'}{!v.sms_notifications && ' · SMS not consented'}</label>)}</div><p>{form.recipients.volunteer_ids?.length || 0} individually selected. Other criteria are counted in the preview.</p><div className="actions"><button type="button" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 50))}>Previous volunteers</button><button type="button" disabled={!people.data?.page.has_more} onClick={() => setOffset(offset + 50)}>Next volunteers</button></div></ResourceState>
        <Field label="Volunteer groups" hint="Select any combination. Use Control or Command to select multiple options."><select multiple value={form.recipients.group_ids || []} onChange={event => recipients({ group_ids: selections(event) })}>{options.groups.map(g => <option key={g.id} value={g.id}>{g.name}</option>)}</select></Field>
        <Field label="Volunteers assigned to events"><select multiple value={form.recipients.event_ids || []} onChange={event => recipients({ event_ids: selections(event) })}>{options.events.map(e => <option key={e.id} value={e.id}>{e.name}</option>)}</select></Field>
        <Field label="Volunteers assigned to positions"><select multiple value={form.recipients.role_ids || []} onChange={event => recipients({ role_ids: selections(event) })}>{roles.map(r => <option key={r.id} value={r.id}>{r.label}</option>)}</select></Field>
        <label className="qualification-choice"><input type="checkbox" checked={Boolean(form.recipients.eligible_unassigned)} onChange={event => recipients({ eligible_unassigned: event.target.checked })} /> Eligible volunteers without an assignment at the selected event and position</label>
        <p>Replacement suggestions reuse scheduling availability, qualification, capacity, and conflict checks. Group decisions still require coordinator review. A request does not create an assignment.</p>
        {form.recipients.exclude_ids?.length > 0 && <p>{form.recipients.exclude_ids.length} recipients deselected. <button type="button" onClick={() => recipients({ exclude_ids: [] })}>Restore deselected recipients</button></p>}
      </fieldset>
      <div className="actions"><button type="submit" disabled={busy}>Preview personalized messages</button><button type="button" disabled={busy} onClick={() => run(async () => { const row = await save(); navigate({ id: row.id }); })}>Save draft</button><Link className="button" to="?tab=history">Cancel</Link></div>
    </form>
    {review && <section className="notification-review" aria-label="Notification preview"><h2>Review before sending</h2><p role="status">{review.recipient_count} selected volunteers · {review.delivery_count} channel deliveries · {review.blocked_count} blocked</p><p>Blocked recipients remain visible in history and will not be contacted.</p>
      {review.recipients.map((r, index) => <details key={`${r.volunteer_id}:${r.channel}`} open={index === 0}><summary>{r.volunteer_name} · {r.channel} · {r.mode === 'simulation' ? 'SIMULATED · no real message' : 'REAL DELIVERY'} · {r.problem || r.destination}</summary>
        <label className="qualification-choice"><input type="checkbox" checked onChange={() => recipients({ exclude_ids: toggle(form.recipients.exclude_ids, r.volunteer_id) })} /> Include {r.volunteer_name}</label><h3>{r.subject}</h3><pre className="notification-message">{r.message}</pre>{r.problem && <p className="notice error">Cannot receive: {r.problem}</p>}
      </details>)}
      <label className="qualification-choice"><input type="checkbox" checked={confirmed} onChange={event => setConfirmed(event.target.checked)} /> I have reviewed the recipients, message content, delivery modes, and blocked recipients</label>
      <button className="primary" disabled={busy || !confirmed || review.blocked_count === review.delivery_count} onClick={() => setDialog(true)}>Confirm and send notification</button>
    </section>}
    {dialog && <ConfirmDialog title="Send this notification?" confirmLabel="Authorize delivery" onCancel={() => setDialog(false)} onConfirm={send}><p>{review.recipient_count} volunteers selected; {review.blocked_count} channel deliveries are blocked. Simulation never sends real messages. External delivery is permanently disabled.</p></ConfirmDialog>}
  </section>;
}

function NotificationDetail({ api, id, options, navigate }) {
  const { client } = useAuth(), resource = useResource(`${api}/${encodeURIComponent(id)}`);
  const row = resource.data?.notification;
  const [error, setError] = useState(''), [busy, setBusy] = useState(false), [action, setAction] = useState(null);
  const key = useRef(crypto.randomUUID()), pending = useRef(false);
  async function execute(operation) {
    if (pending.current) return;
    pending.current = true; setBusy(true); setError(''); setAction(null);
    try {
      await client.request(`${api}/${id}${operation === 'delete' ? '' : `/${operation}`}`, { method: operation === 'delete' ? 'DELETE' : 'POST', headers: { 'Idempotency-Key': key.current }, body: { revision: row.revision, confirm: true } });
      key.current = crypto.randomUUID();
      if (operation === 'delete') navigate({ tab: 'history' }); else resource.retry();
    } catch (failure) { setError(errorMessage(failure)); }
    finally { pending.current = false; setBusy(false); }
  }
  return <ResourceState resource={resource}>{row && <section className="panel"><PageHeading title={row.subject}>{options.types[row.type]} · {statusLabel(row.status)}</PageHeading><FormError error={error} />
    <p>Created {time(row.created_at)} · Authorized {time(row.authorized_at)}</p>
    <div className="actions">{row.status === 'draft' ? <><Link className="button primary" to={`?edit=${id}`}>Edit and preview draft</Link><button disabled={busy} onClick={() => setAction('delete')}>Delete unsent draft</button></> : <>
      {row.delivery_counts.pending > 0 && <><button className="primary" disabled={busy} onClick={() => execute('process')}>Continue pending deliveries ({row.delivery_counts.pending})</button><button disabled={busy} onClick={() => setAction('cancel')}>Cancel pending deliveries</button></>}
      {row.delivery_counts.sending > 0 && <button disabled={busy} onClick={() => execute('process')}>Check interrupted deliveries</button>}
      {row.delivery_counts.failed > 0 && <button disabled={busy} onClick={() => setAction('retry')}>Retry failed deliveries only</button>}
      {row.recipients.some(r => r.mode === 'live' && r.channel === 'sms' && r.status === 'accepted') && <button disabled={busy} onClick={() => execute('refresh-status')}>Refresh SMS delivery receipts</button>}
    </>}<button disabled={busy} onClick={resource.retry}>Refresh delivery details</button><Link className="button" to="?tab=history">Back to history</Link></div>
    {row.status === 'draft' && <pre className="notification-message">{row.payload.message}</pre>}
    {row.status !== 'draft' && <><p>{row.recipient_count} volunteers. Provider accepted does not confirm delivery. Simulated deliveries never contact real recipients. Uncertain results require provider reconciliation and cannot be retried here.</p>
      {row.recipients.map(r => <details className="notification-delivery" key={r.id}><summary>{r.volunteer_name} · {r.channel} · {statusLabel(r.status)}{r.mode === 'simulation' ? ' · SIMULATION' : ' · REAL DELIVERY'}</summary><p>Destination: {r.destination || 'Missing'} · Completed {time(r.completed_at)}</p><p>{r.detail}</p><h3>{r.subject}</h3><pre className="notification-message">{r.message}</pre>{r.provider_id && <p>Provider reference: {r.provider_id}</p>}<h4>Delivery attempts ({r.attempts.length})</h4>{r.attempts.map((a, index) => <p key={index}>{time(a.created_at)} → {time(a.completed_at)} · {statusLabel(a.status)} · {a.detail}</p>)}</details>)}
    </>}
    {action && <ConfirmDialog title={action === 'delete' ? 'Delete this unsent draft?' : action === 'retry' ? 'Retry failed deliveries?' : 'Cancel pending deliveries?'} confirmLabel={action === 'delete' ? 'Delete draft' : action === 'retry' ? 'Retry failed deliveries' : 'Cancel pending deliveries'} onCancel={() => setAction(null)} onConfirm={() => execute(action)}><p>{action === 'retry' ? 'Only known failed deliveries will be retried. Successful, simulated, blocked, and uncertain deliveries will not be resent. Communication preferences are checked again.' : action === 'cancel' ? 'Only deliveries that have not started can be cancelled. Accepted or in-flight messages cannot be recalled.' : 'This removes only the unsent draft.'}</p></ConfirmDialog>}
  </section>}</ResourceState>;
}

function Templates({ api, options, refresh }) {
  const { client } = useAuth();
  const [form, setForm] = useState(null), [remove, setRemove] = useState(null), [error, setError] = useState(''), [busy, setBusy] = useState(false);
  const pending = useRef(false);
  function edit(template, copy = false) { setError(''); setForm({ ...template, id: copy || template.builtin ? null : template.id, name: copy ? `${template.name} copy` : template.builtin ? `${template.name} custom` : template.name }); }
  async function run(action) {
    if (pending.current) return;
    pending.current = true; setBusy(true); setError('');
    try { await action(); setForm(null); setRemove(null); refresh(); }
    catch (failure) { setError(errorMessage(failure)); }
    finally { pending.current = false; setBusy(false); }
  }
  return <section className="panel organization-form"><h2>Message Templates</h2><FormError error={error} /><button onClick={() => setForm({ name: '', type: 'custom_announcement', subject: '', message: '' })}>Create message template</button>
    {form && <form onSubmit={event => { event.preventDefault(); run(() => client.request(form.id ? `${api}/templates/${form.id}` : `${api}/templates`, { method: form.id ? 'PATCH' : 'POST', body: { name: form.name, type: form.type, subject: form.subject, message: form.message, ...(form.id ? { revision: form.revision } : {}) } })); }} aria-busy={busy}>
      <h3>{form.id ? 'Edit template' : 'New reusable template'}</h3><fieldset disabled={busy}>
        <Field label="Template name" required><input autoFocus value={form.name} required maxLength={200} onChange={event => setForm({ ...form, name: event.target.value })} /></Field>
        <Field label="Template type"><select value={form.type} onChange={event => setForm({ ...form, type: event.target.value })}>{Object.entries(options.types).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></Field>
        <Field label="Template subject" required><input value={form.subject} required maxLength={200} onChange={event => setForm({ ...form, subject: event.target.value })} /></Field>
        <Field label="Template message" required><textarea rows={8} value={form.message} required maxLength={8000} onChange={event => setForm({ ...form, message: event.target.value })} /></Field>
        <p>Insert a personalized field into the message:</p><div className="actions">{options.placeholders.map(p => <button type="button" key={p} onClick={() => setForm({ ...form, message: `${form.message}{${p}}` })}>{`{${p}}`}</button>)}</div>
      </fieldset><div className="actions"><button className="primary" disabled={busy}>Save template</button><button type="button" disabled={busy} onClick={() => setForm(null)}>Cancel template edit</button></div>
    </form>}
    <div className="notification-template-list">{options.templates.map(t => <article className="notification-delivery" key={t.id}><h3>{t.name}</h3><p>{options.types[t.type]} · {t.builtin ? 'Built-in starting template · customize to save your own version' : 'Organization template'}</p><details><summary>Read template</summary><h4>{t.subject}</h4><pre className="notification-message">{t.message}</pre></details><div className="actions"><button onClick={() => edit(t)}>{t.builtin ? 'Customize' : 'Edit'} {t.name}</button><button onClick={() => edit(t, true)}>Duplicate {t.name}</button>{!t.builtin && <button onClick={() => setRemove(t)}>Delete {t.name}</button>}</div></article>)}</div>
    {remove && <ConfirmDialog title="Delete this template?" confirmLabel="Delete template" onCancel={() => setRemove(null)} onConfirm={() => run(() => client.request(`${api}/templates/${remove.id}`, { method: 'DELETE', body: { revision: remove.revision, confirm: true } }))}><p>Saved notifications keep their own message content. This template will be removed from the organization's reusable templates.</p></ConfirmDialog>}
  </section>;
}

function Settings({ api, options, refresh, onSaved }) {
  const { client } = useAuth();
  const [form, setForm] = useState(options.settings), [error, setError] = useState(''), [success, setSuccess] = useState(''), [busy, setBusy] = useState(false);
  const pending = useRef(false);
  async function save(event) {
    event.preventDefault(); if (pending.current) return;
    pending.current = true; setBusy(true); setError(''); setSuccess('');
    try { const result = await client.request(`${api}/settings`, { method: 'PATCH', body: form }); setForm(result.settings); onSaved(); refresh(); }
    catch (failure) { setError(errorMessage(failure)); }
    finally { pending.current = false; setBusy(false); }
  }
  return <form className="panel organization-form" onSubmit={save} aria-busy={busy}><h2>Notification Settings</h2><FormError error={error} />{success && <p role="status">{success}</p>}<fieldset disabled={busy}>
    <Field label="Default communication channel"><select value={form.default_channel} onChange={event => setForm({ ...form, default_channel: event.target.value })}><option value="email">Email</option><option value="sms">SMS</option><option value="both">Email and SMS</option></select></Field>
    {[['offer_publication', 'Offer assignment notifications after schedule publication'], ['offer_changes', 'Offer notifications for changed published assignments'], ['offer_cancellation', 'Offer notifications after event cancellation']].map(([key, label]) => <label className="qualification-choice" key={key}><input type="checkbox" checked={form[key]} onChange={event => setForm({ ...form, [key]: event.target.checked })} /> {label}</label>)}
    <h3>Default message templates</h3>{Object.entries(options.types).map(([key, label]) => <Field key={key} label={`${label} default template`}><select value={form.default_templates[key] || `builtin:${key}`} onChange={event => setForm({ ...form, default_templates: { ...form.default_templates, [key]: event.target.value } })}>{options.templates.filter(t => t.type === key).map(t => <option key={t.id} value={t.id}>{t.name}</option>)}</select></Field>)}
    <p>These settings control suggestions only. Every send requires explicit review and authorization. Reminders are manual because this installation has no reliable reminder scheduler. Individual preferences are recorded on volunteer profiles; SMS starts disabled until consent is granted.</p><p>External email and SMS providers have been removed. These are legacy simulation preferences only.</p>
  </fieldset><button className="primary" disabled={busy}>{busy ? 'Saving settings…' : 'Save notification settings'}</button></form>;
}

export function WorkflowNotificationOffers({ contexts = [] }) {
  const { organizationId } = useOutletContext();
  const options = useResource(`/api/organizations/${encodeURIComponent(organizationId)}/notifications/options`);
  const settings = options.data?.settings;
  if (!settings || !import.meta.env.DEV) return null;
  const visible = contexts.filter(c => c.type === 'assignment_confirmation' ? settings.offer_publication : c.type === 'schedule_change' ? settings.offer_changes : settings.offer_cancellation);
  return visible.length > 0 && <section className="panel"><h2>Notify affected volunteers</h2><p>No messages have been sent. Choose a notification to review and customize its recipients and content.</p><div className="actions">{visible.map(c => <Link key={c.id} className="button" to={`/organizations/${encodeURIComponent(organizationId)}/notifications?compose=1&context=${c.id}&type=${c.type}`}>{c.type === 'schedule_change' ? 'Review schedule change notification' : c.type === 'event_cancellation' ? 'Review cancellation notification' : 'Review assignment confirmations'}</Link>)}</div></section>;
}

export default function Notifications() {
  return import.meta.env.DEV ? <LegacyNotifications/> : <InAppUpdates/>;
}

function InAppUpdates() {
  const {organizationId}=useOutletContext();
  const resource=useResource(`/api/organizations/${encodeURIComponent(organizationId)}/updates`);
  return <><PageHeading title="Notifications">In-application schedule publications and event changes. Email and SMS delivery is disabled.</PageHeading><section className="panel"><h2>Recent organization updates</h2><ResourceState resource={resource}>{resource.data?.updates.length===0&&<p>No schedule publications or event changes yet.</p>}{resource.data?.updates.map(update=><article className="organization-card" key={update.id}><h3>{update.title}</h3><p>{new Date(update.created_at).toLocaleString()}</p><Link className="button" to={`/organizations/${organizationId}/scheduling`}>Review published schedule</Link></article>)}</ResourceState></section></>;
}
