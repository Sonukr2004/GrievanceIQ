import { useState } from 'react'
import { useParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, languages, readable, taxonomy } from './api'
import type { List, Option, Ticket, User } from './api'
import { Action, AsyncForm, Badge, Empty, ErrorBox, Heading, Panel, value } from './components'

type EventRow = { id: string; action: string; created_at: string }
const priorities = ['low', 'medium', 'high']

function Priority({ initial }: { initial?: string }) {
  return <label>Priority<select name="priority" defaultValue={initial || 'medium'}>
    {priorities.map(priority => <option key={priority} value={priority}>{readable(priority)}</option>)}
  </select></label>
}

function Category({ sector, initial }: { sector?: string; initial?: string }) {
  const choices = sector ? taxonomy[sector] : [...new Set(Object.values(taxonomy).flat())]
  return <label>Category<select name="category" key={sector} defaultValue={initial && choices.includes(initial) ? initial : 'OTHER'}>
    {choices.map(item => <option key={item} value={item}>{readable(item)}</option>)}
  </select></label>
}

function Routing({ row, run }: { row: Ticket; run: (suffix: string, method: string, data: object) => Promise<void> }) {
  const orgs = useQuery({ queryKey: ['public-orgs'], queryFn: () => api<List<Option>>('/organizations/public') })
  const [org, setOrg] = useState(row.organization_id || row.organization_candidates?.[0]?.organization_id || '')
  const sector = orgs.data?.items.find(item => item.id === org)?.sector
  if (orgs.isError) return <ErrorBox error={orgs.error} retry={() => void orgs.refetch()} />
  if (!orgs.data) return <p role="status">Loading organizations…</p>
  return <AsyncForm label={row.organization_id && org !== row.organization_id ? 'Transfer complaint' : 'Route complaint'}
    action={async data => run('/route', 'POST', {
      organization_id: org, category: value(data, 'category'), priority: value(data, 'priority'), reason: value(data, 'reason'),
    })}>
    <label>Destination organization<select required value={org} onChange={e => setOrg(e.target.value)}>
      <option value="">Select an organization</option>{orgs.data.items.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
    </select></label>
    <Category sector={sector} initial={row.primary_category} /><Priority initial={row.priority} />
    <label>Routing reason<input name="reason" minLength={3} maxLength={500} required /></label>
  </AsyncForm>
}

function Conversation({ row, staff, run, path }: { row: Ticket; staff: boolean; path: string;
  run: (suffix: string, method: string, data: object, version?: boolean) => Promise<void> }) {
  const [body, setBody] = useState('')
  const [target, setTarget] = useState('')
  const [preview, setPreview] = useState<{ preview_id: string; translated_body: string } | null>(null)
  return <Panel title="Conversation">
    {row.messages.length === 0 && <Empty>No messages yet.</Empty>}
    {row.messages.map(message => <div className="message" key={message.id}>
      {message.visibility !== 'PUBLIC' && <Badge status={message.visibility} />}
      <p dir="auto">{message.original_body}</p>
      {message.translated_body && <blockquote dir="auto">{message.translated_body}</blockquote>}
    </div>)}
    {row.status !== 'CLOSED' && <AsyncForm label="Send public reply" action={async () => {
      if (target && !preview) throw new Error('Preview the translation before sending.')
      await run('/messages', 'POST', { body, preview_id: preview?.preview_id || null }, false)
      setBody('')
      setPreview(null)
    }}>
      <label>Public reply<textarea required value={body} rows={3} maxLength={4000}
        onChange={e => { setBody(e.target.value); setPreview(null) }} /></label>
      {staff && <>
        <label>Reply translation<select value={target} onChange={e => { setTarget(e.target.value); setPreview(null) }}>
          <option value="">Send original text</option>
          {languages.filter(([code]) => ['hi', 'kn', 'ta', 'te'].includes(code))
            .map(([code, name]) => <option key={code} value={code}>{name}</option>)}
        </select></label>
        {target && body.trim() && <Action label="Preview translation" action={async () => {
          setPreview(await api(path + '/translate-reply', 'POST', { body, language: target }))
        }} />}
        {preview && <blockquote dir="auto">{preview.translated_body}</blockquote>}
      </>}
    </AsyncForm>}
  </Panel>
}

type Agent = Option & { department_id: string; active: boolean }

function Assignment({ row, run }: { row: Ticket; run: (suffix: string, method: string, data: object) => Promise<void> }) {
  const agents = useQuery({ queryKey: ['agents'], queryFn: () => api<List<Agent>>('/org/agents') })
  if (agents.isError) return <ErrorBox error={agents.error} retry={() => void agents.refetch()} />
  if (!agents.data) return <p role="status">Loading agents…</p>
  const eligible = agents.data.items.filter(agent => agent.active && agent.department_id === row.department_id)
  if (!eligible.length) return <Empty>No active agents in this department.</Empty>
  return <AsyncForm label="Assign agent" action={async data => run('/assign', 'POST', { agent_id: value(data, 'agent') })}>
    <label>Agent<select required name="agent" defaultValue={row.assigned_agent_id || ''}>
      <option value="">Choose an agent</option>{eligible.map(agent => <option key={agent.id} value={agent.id}>{agent.name}</option>)}
    </select></label>
  </AsyncForm>
}

function MoveDepartment({ row, run }: { row: Ticket; run: (suffix: string, method: string, data: object) => Promise<void> }) {
  const departments = useQuery({ queryKey: ['department-options'],
    queryFn: () => api<List<Option & { active: boolean }>>('/org/departments') })
  if (departments.isError) return <ErrorBox error={departments.error} retry={() => void departments.refetch()} />
  if (!departments.data) return <p role="status">Loading departments…</p>
  const options = departments.data.items.filter(item => item.active && item.id !== row.department_id)
  if (!options.length) return null
  return <details><summary>Move to another department</summary>
    <AsyncForm label="Move complaint" action={async data => run('/move-department', 'POST', {
      department_id: value(data, 'department'), reason: value(data, 'reason'),
    })}>
      <label>Destination department<select name="department" required defaultValue="">
        <option value="">Choose a department</option>
        {options.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select></label>
      <label>Move reason<input name="reason" required minLength={3} maxLength={500} /></label>
    </AsyncForm></details>
}

export function Detail({ user }: { user: User }) {
  const { id } = useParams()
  const client = useQueryClient()
  const path = '/tickets/' + encodeURIComponent(id || '')
  const detail = useQuery({ queryKey: ['ticket', id], queryFn: () => api<Ticket>(path), refetchInterval: 4000 })
  const events = useQuery({ queryKey: ['events', id], queryFn: () => api<List<EventRow>>(path + '/events') })
  if (detail.isError) return <ErrorBox error={detail.error} retry={() => void detail.refetch()} />
  if (!detail.data) return <p role="status">Loading complaint…</p>
  const row = detail.data
  const citizen = user.role === 'CITIZEN'
  const central = user.role === 'CENTRAL_ADMIN'
  const agent = user.role === 'AGENT'
  const canReply = !agent || row.assigned_agent_id === user.id
  const terminal = ['RESOLVED', 'CLOSED'].includes(row.status)
  async function run(suffix: string, method: string, data: object, version = true) {
    try {
      await api(path + suffix, method, version ? { ...data, version: row.version } : data)
    } finally {
      await client.invalidateQueries()
    }
  }
  const status = (next: string) => run('/status', 'PATCH', { status: next })
  return <>
    <Heading title={row.subject} subtitle={row.public_id} action={<div className="badges">
      <Badge status={row.status} /><Badge status={row.analysis_status} /></div>} />
    <div className="detail-grid">
      <div className="stack">
        <Panel title="Complaint text">
          <div className="text-grid"><div><h3>Original</h3><p className="complaint-text" dir="auto">{row.original_text}</p></div>
            <div><h3>Raw English translation</h3><p>{row.raw_translation || 'No English translation available.'}</p></div>
            <div><h3>Standardized English</h3><p>{row.normalized_english || 'Awaiting analysis or manual review.'}</p></div></div>
        </Panel>
        <Panel title="Complaint progress">
          <ol className="progress-steps">
            <li className="complete"><strong>1. Complaint received</strong><small>{row.created_at ? new Date(row.created_at).toLocaleString() : 'Recorded'}</small></li>
            <li className={row.analysis_status === 'PENDING' || row.analysis_status === 'RUNNING' ? 'active' : 'complete'}><strong>2. Language and analysis</strong><small>{row.analysis_status === 'SUCCEEDED' ? 'Analysis complete' : readable(row.analysis_status)}</small></li>
            <li className={row.organization_id ? 'complete' : row.status === 'CENTRAL_REVIEW' ? 'active' : ''}><strong>3. Organization routing</strong><small>{row.organization_id ? 'Organization assigned' : 'Waiting for central review'}</small></li>
            <li className={['RESOLVED', 'CLOSED'].includes(row.status) ? 'complete' : row.status === 'IN_PROGRESS' || row.status === 'WAITING_FOR_CITIZEN' ? 'active' : ''}><strong>4. Resolution</strong><small>{readable(row.status)}</small></li>
          </ol>
        </Panel>
        <Panel title="Analysis suggestions">
          <dl className="facts">
            <div><dt>Language</dt><dd>{languages.find(([code]) => code === row.detected_language)?.[1] || 'Undetermined'}</dd></div>
            <div><dt>Category</dt><dd>{readable(row.primary_category)}</dd></div>
            <div><dt>Sentiment</dt><dd>{readable(row.sentiment)}</dd></div>
            <div><dt>Priority</dt><dd>{readable(row.priority)}</dd></div>
            <div><dt>Reference</dt><dd>{row.reference_id || '—'}</dd></div>
            <div><dt>Demo SLA due</dt><dd>{row.due_at ? new Date(row.due_at).toLocaleString() : '—'}</dd></div>
          </dl>
          {row.priority_reason && <p>{row.priority_reason}</p>}
          {!!row.secondary_categories?.length && <p>Secondary issue suggestions: {row.secondary_categories.map(item => readable(item.category)).join(', ')}</p>}
          {!!row.organization_candidates?.length && <ul>{row.organization_candidates.map(org =>
            <li key={org.organization_id}>{org.name} · evidence “{org.evidence}” · score {org.score.toFixed(2)}</li>)}</ul>}
          {!!row.review_reasons?.length && <div className="chips">{row.review_reasons.map(reason => <span key={reason}>{readable(reason)}</span>)}</div>}
          {row.model_metadata && <details><summary>Model provenance and extracted entities</summary>
            <pre>{JSON.stringify({ models: row.model_metadata, entities: row.entities }, null, 2)}</pre></details>}
          {citizen && !!row.duplicate_candidates?.length && <p>Possibly related complaints: {row.duplicate_candidates.map(item => item.public_id).join(', ')}</p>}
        </Panel>
        {canReply ? <Conversation row={row} staff={!citizen} run={run} path={path} /> :
          <Panel title="Conversation"><p>Claim this case to work on it.</p></Panel>}
        {!citizen && canReply && row.status !== 'CLOSED' && <Panel title="Private staff notes">
          <AsyncForm label="Add private note" reset action={async data => run('/notes', 'POST', { body: value(data, 'note') }, false)}>
            <label>Internal note<textarea name="note" required rows={3} maxLength={4000} /></label>
          </AsyncForm>
        </Panel>}
      </div>
      <aside className="stack">
        <Panel title="Case actions">
          <div className="stack">
          {citizen && row.review_reasons?.length === 1 && row.review_reasons[0] === 'confirm_organization'
            && row.organization_candidates?.[0] && <Action label={'Confirm ' + row.organization_candidates[0].name}
            action={() => run('/confirm-organization', 'POST', { organization_id: row.organization_candidates?.[0].organization_id })} />}
          {central && !terminal && <Routing row={row} run={run} />}
          {central && ['FAILED', 'NEEDS_REVIEW', 'SUCCEEDED'].includes(row.analysis_status) &&
            <Action label="Retry NLP analysis" action={() => run('/retry-analysis', 'POST', {}, false)} />}
          {user.role === 'ORG_ADMIN' && !terminal && <>
            <Assignment row={row} run={run} /><MoveDepartment row={row} run={run} />
          </>}
          {agent && row.status === 'OPEN' && !row.assigned_agent_id &&
            <Action label="Claim complaint" action={() => run('/claim', 'POST', {})} />}
          {!citizen && canReply && !terminal && <details><summary>Correct classification</summary>
            <AsyncForm label="Save corrections" action={async data => run('/classification', 'PATCH', {
              category: value(data, 'category'), priority: value(data, 'priority'), reason: value(data, 'reason'),
            })}><Category sector={row.sector} initial={row.primary_category} /><Priority initial={row.priority} />
              <label>Correction reason<input name="reason" required minLength={3} maxLength={500} /></label>
            </AsyncForm></details>}
          {!citizen && canReply && row.status === 'IN_PROGRESS' && <>
            <Action label="Wait for citizen" action={() => status('WAITING_FOR_CITIZEN')} />
            <Action label="Resolve complaint" action={() => status('RESOLVED')} /></>}
          {!citizen && canReply && row.status === 'WAITING_FOR_CITIZEN' &&
            <Action label="Resume work" action={() => status('IN_PROGRESS')} />}
          {citizen && row.status === 'RESOLVED' && <Action label="Confirm resolution" action={() => status('CLOSED')} />}
          {(citizen && row.status === 'RESOLVED' || central && terminal) && <AsyncForm label="Reopen complaint"
            action={async data => run('/reopen', 'POST', { reason: value(data, 'reason') })}>
            <label>Reopening reason<input name="reason" required minLength={3} maxLength={500} /></label></AsyncForm>}
          </div>
        </Panel>
        <Panel title="Escalation">
          <Badge status={row.escalation_status} />
          {row.status !== 'CLOSED' && ['NONE', 'CLEARED'].includes(row.escalation_status) &&
            <AsyncForm label="Request escalation" action={async data => run('/escalate', 'POST', { reason: value(data, 'reason') })}>
              <label>Escalation reason<input name="reason" required minLength={3} maxLength={500} /></label></AsyncForm>}
          {(central || user.role === 'ORG_ADMIN') && ['REQUESTED', 'OVERDUE'].includes(row.escalation_status) &&
            <Action label="Review escalation" action={() => run('/escalate', 'PATCH', { status: 'UNDER_REVIEW' })} />}
          {(central || user.role === 'ORG_ADMIN') && row.escalation_status === 'UNDER_REVIEW' &&
            <Action label="Clear escalation" action={() => run('/escalate', 'PATCH', { status: 'CLEARED' })} />}
        </Panel>
        <Panel title="Timeline">
          {events.isError ? <ErrorBox error={events.error} retry={() => void events.refetch()} /> :
            !events.data ? <p role="status">Loading timeline…</p> : <ol className="timeline">{events.data.items.filter(event =>
              !event.action.startsWith('CENTRAL_')).map(event => <li key={event.id}>
              <strong>{readable(event.action)}</strong><small>{new Date(event.created_at).toLocaleString()}</small></li>)}</ol>}
        </Panel>
      </aside>
    </div>
  </>
}
