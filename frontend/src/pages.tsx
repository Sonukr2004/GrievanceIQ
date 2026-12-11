import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { ArrowRight, AudioLines, CheckCircle2, Clock3, FileText, Languages, Route, ShieldCheck } from 'lucide-react'
import { api, languages, readable, rolePath } from './api'
import type { List, Option, Session, TextPreview, TicketRow, User } from './api'
import { Action, AsyncForm, Empty, ErrorBox, Heading, Panel, TicketList, value } from './components'

export function Landing() {
  return <div className="landing">
    <header className="landing-nav"><Link className="brand" to="/"><AudioLines />GrievanceIQ</Link>
      <Link className="button" to="/login">Sign in <ArrowRight size={15} /></Link></header>
    <main>
      <div className="hero">
        <div><p className="eyebrow">Consumer grievance portal</p><h1>Raise a complaint.<br /><em>In your language.</em></h1>
          <p className="intro">Submit a consumer complaint, follow its progress, and talk to the team handling it from one dashboard.</p>
          <div className="buttons"><Link className="primary" to="/register">Create an account <ArrowRight size={18} /></Link>
            <Link className="button" to="/login">Track a complaint</Link></div>
        </div>
        <div className="hero-card"><Languages size={36} /><h2>Write in the language you use every day</h2>
          <div className="chips">{languages.slice(1).map(([key, name]) => <span key={key}>{name}</span>)}</div>
        </div>
      </div>
      <div className="feature-grid">
        <Panel title="Submit"><FileText /><p>Describe what happened and attach a reference number if you have one.</p></Panel>
        <Panel title="Review and route"><Route /><p>Language tools suggest a category and destination. Reviewers check uncertain cases.</p></Panel>
        <Panel title="Follow up"><ShieldCheck /><p>Read replies, see status changes, and ask for a review if an issue remains unresolved.</p></Panel>
      </div>
      <footer>Independent academic prototype. All organizations and complaint handling are simulated.</footer>
    </main>
  </div>
}

export function SignIn({ register, onSession }: { register?: boolean; onSession: (session: Session) => void }) {
  const navigate = useNavigate()
  return <main className="auth-page"><Link className="brand" to="/"><AudioLines />GrievanceIQ</Link>
    <Panel title={register ? 'Create a citizen account' : 'Sign in'}>
      <AsyncForm label={register ? 'Create account' : 'Sign in'} action={async data => {
        const credentials = { email: value(data, 'email'), password: String(data.get('password')) }
        if (register) await api('/auth/register', 'POST', { ...credentials, name: value(data, 'name') })
        const session = await api<Session>('/auth/login', 'POST', credentials)
        onSession(session)
        navigate('/' + rolePath[session.user.role])
      }}>
        {register && <label>Name<input name="name" required minLength={2} autoComplete="name" /></label>}
        <label>Email<input name="email" type="email" required autoComplete="email" /></label>
        <label>Password<input name="password" type="password" required minLength={register ? 12 : 1}
          autoComplete={register ? 'new-password' : 'current-password'} /></label>
      </AsyncForm>
      <p><Link to={register ? '/login' : '/register'}>{register ? 'Already have an account? Sign in' : 'Create a citizen account'}</Link></p>
    </Panel>
  </main>
}

type Stats = { total: number; overdue: number; status: Record<string, number> } & Record<string, unknown>

export function Dashboard({ user }: { user: User }) {
  const stats = useQuery({ queryKey: ['analytics'], queryFn: () => api<Stats>('/analytics'), refetchInterval: 6000 })
  const recent = useQuery({ queryKey: ['recent'], queryFn: () => api<List<TicketRow>>('/tickets?limit=5'), refetchInterval: 6000 })
  const citizen = user.role === 'CITIZEN'
  const labels: Record<string, string> = { central: 'Central overview', org: 'Organization overview', agent: 'Agent workspace' }
  return <>
    <Heading title={citizen ? 'My complaints' : labels[rolePath[user.role]]}
      subtitle={citizen ? 'Submit a grievance and track each update in one place.' : 'Monitor cases and service levels across your workspace.'}
      action={citizen && <Link className="primary" to="/citizen/new">New complaint <ArrowRight size={17} /></Link>} />
    {stats.isPending ? <p role="status">Loading dashboard…</p> : stats.isError
      ? <ErrorBox error={stats.error} retry={() => void stats.refetch()} /> : <>
      <div className="summary-grid">
        <Panel><FileText /><small>Total complaints</small><strong>{stats.data.total}</strong></Panel>
        <Panel><Clock3 /><small>Awaiting action</small><strong>{Object.entries(stats.data.status)
          .filter(([status]) => !['RESOLVED', 'CLOSED'].includes(status)).reduce((n, [, count]) => n + count, 0)}</strong></Panel>
        <Panel><CheckCircle2 /><small>Resolved or closed</small><strong>{(stats.data.status.RESOLVED || 0) + (stats.data.status.CLOSED || 0)}</strong></Panel>
        <Panel><Clock3 /><small>Overdue</small><strong>{stats.data.overdue}</strong></Panel>
      </div>
      {!citizen && <div className="charts">
        {(user.role === 'CENTRAL_ADMIN' ? ['status', 'sector', 'organization_id', 'detected_language', 'priority', 'escalation_status']
          : ['status', 'department_id', 'primary_category', 'priority']).map(key => {
          const data = Object.entries((stats.data[key] || {}) as Record<string, number>)
            .map(([name, count]) => ({ name: readable(name), count }))
          const headings: Record<string, string> = { organization_id: 'Organization', department_id: 'Department',
            detected_language: 'Detected language', primary_category: 'Issue category' }
          return <Panel key={key} title={headings[key] || readable(key)}>{!data.length ? <Empty>No data yet.</Empty> :
            <><ResponsiveContainer height={Math.max(130, data.length * 33)} width="100%">
              <BarChart layout="vertical" data={data} margin={{ right: 12 }}>
                <XAxis type="number" allowDecimals={false} /><YAxis width={112} type="category" dataKey="name" tick={{fontSize: 11}} />
                <Tooltip /><Bar dataKey="count" fill="#167667" radius={[0, 5, 5, 0]} />
              </BarChart>
            </ResponsiveContainer><ul className="sr-only">{data.map(row => <li key={row.name}>{row.name} {row.count}</li>)}</ul></>}
          </Panel>
        })}
      </div>}
    </>}
    <Panel title="Recent complaints">{recent.isError ? <ErrorBox error={recent.error} retry={() => void recent.refetch()} />
      : recent.data ? <TicketList role={user.role} rows={recent.data.items} /> : <p role="status">Loading complaints…</p>}</Panel>
  </>
}

export function TicketsPage({ user, kind = 'tickets' }: { user: User; kind?: string }) {
  const [search, setSearch] = useState('')
  const [offset, setOffset] = useState(0)
  useEffect(() => {
    setSearch('')
    setOffset(0)
  }, [kind])
  const path = kind === 'tickets' ? '/tickets?' + new URLSearchParams({ q: search, offset: String(offset), limit: '20' })
    : '/' + rolePath[user.role] + '/' + kind
  const rows = useQuery({ queryKey: ['queue', path], queryFn: () => api<List<TicketRow>>(path), refetchInterval: 5000 })
  return <><Heading title={kind === 'review' ? 'Central review' : kind === 'escalations' ? 'Escalations' : 'Complaints'}
    subtitle={kind === 'review' ? 'Confirm suggested destinations and resolve ambiguous cases.' : undefined} />
    <Panel>{kind === 'tickets' && <div className="filters">
      <label>Search complaints<input value={search} onChange={e => { setSearch(e.target.value); setOffset(0) }} placeholder="Subject or complaint ID" /></label>
    </div>}
    {rows.isError ? <ErrorBox error={rows.error} retry={() => void rows.refetch()} />
      : rows.data ? <TicketList rows={rows.data.items} role={user.role} /> : <p role="status">Loading complaints…</p>}
    {kind === 'tickets' && <div className="buttons pagination">
      <button disabled={!offset} onClick={() => setOffset(offset - 20)}>Previous</button>
      <button disabled={offset + 20 >= (rows.data?.total || 0)} onClick={() => setOffset(offset + 20)}>Next</button>
    </div>}</Panel>
  </>
}

export function NewComplaint({ user }: { user: User }) {
  const navigate = useNavigate()
  const query = useQueryClient()
  const orgs = useQuery({ queryKey: ['public-orgs'], queryFn: () => api<List<Option>>('/organizations/public') })
  const [complaint, setComplaint] = useState('')
  const [language, setLanguage] = useState(user.preferred_language)
  const [preview, setPreview] = useState<TextPreview | null>(null)
  useEffect(() => {
    if (complaint.trim().length < 10) { setPreview(null); return }
    const timer = window.setTimeout(async () => {
      try { setPreview(await api<TextPreview>('/text-preview', 'POST', { text: complaint, language })) }
      catch { setPreview(null) }
    }, 500)
    return () => window.clearTimeout(timer)
  }, [complaint, language])
  return <><Heading title="New complaint" subtitle="Tell us what happened. You can write in your preferred language." />
    <Panel><AsyncForm label="Submit complaint" action={async data => {
      const response = await api<{ public_id: string }>('/tickets', 'POST', {
        subject: value(data, 'subject'), complaint: value(data, 'complaint'), language: value(data, 'language'),
        organization_id: value(data, 'organization') || null, reference_id: value(data, 'reference') || null,
      })
      void query.invalidateQueries()
      navigate('/citizen/tickets/' + response.public_id)
    }}>
      <label>Subject<input name="subject" required minLength={3} maxLength={160} /></label>
      <label>Organization (optional)<select name="organization"><option value="">I’ll let the reviewers identify it</option>
        {orgs.data?.items.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      {orgs.isError && <ErrorBox error={orgs.error} retry={() => void orgs.refetch()} />}
      <label>Complaint language<select name="language" value={language} onChange={event => setLanguage(event.target.value)}>
        {languages.map(([code, name]) => <option key={code} value={code}>{name}</option>)}</select></label>
      <label>What happened?<textarea name="complaint" required minLength={10} maxLength={4000} rows={7}
        value={complaint} onChange={event => setComplaint(event.target.value)} aria-describedby="complaint-help" /></label>
      {preview && <Panel title="Text detection">
        <dl className="facts">
          <div><dt>Detected language</dt><dd>{languages.find(([code]) => code === preview.detected_language)?.[1] || 'Uncertain'}</dd></div>
          <div><dt>Confidence</dt><dd>{preview.confidence ? `${Math.round(preview.confidence * 100)}%` : 'Manual review'}</dd></div>
        </dl>
        <h3>Converted English text</h3>
        <p className="complaint-text">{preview.available ? preview.english_text : 'Conversion unavailable until the analysis model is running.'}</p>
      </Panel>}
      <p className="muted" id="complaint-help">10–4,000 characters. Keep passwords, OTPs, and card numbers out of your complaint.</p>
      <label>Order or service reference (optional)<input name="reference" maxLength={80} /></label>
    </AsyncForm></Panel>
  </>
}

type Notice = { id: string; type: string; read_at?: string; created_at: string; public_id?: string }

export function Notifications({ user }: { user: User }) {
  const notices = useQuery({ queryKey: ['notices'], queryFn: () => api<List<Notice>>('/notifications') })
  return <><Heading title="Notifications" /><Panel>
    {notices.isError ? <ErrorBox error={notices.error} retry={() => void notices.refetch()} /> : !notices.data
      ? <p role="status">Loading notifications…</p> : !notices.data.items.length ? <Empty>No notifications yet.</Empty>
      : notices.data.items.map(item => <div key={item.id} className="notice">
        <div><strong>{readable(item.type)}</strong><p>{new Date(item.created_at).toLocaleString()}</p>
          {item.public_id && <Link to={'/' + rolePath[user.role] + '/tickets/' + item.public_id}>Open {item.public_id}</Link>}</div>
        {!item.read_at && <Action label="Mark as read" action={async () => {
          await api('/notifications/' + item.id + '/read', 'PATCH')
          await notices.refetch()
        }} />}
      </div>)}
  </Panel></>
}

export function Profile({ user, update }: { user: User; update: (u: User) => void }) {
  return <><Heading title="Profile" subtitle={user.email} /><Panel><AsyncForm label="Save profile" action={async data => {
    update(await api<User>('/auth/me', 'PATCH', { name: value(data, 'name'), preferred_language: value(data, 'language') }))
  }}><label>Name<input name="name" required minLength={2} defaultValue={user.name} /></label>
    <label>Preferred language<select name="language" defaultValue={user.preferred_language}>
      {languages.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
    </select></label></AsyncForm></Panel></>
}
