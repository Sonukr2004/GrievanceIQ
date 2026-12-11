import { useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { AlertTriangle, ArrowRight, CheckCircle2, Inbox } from 'lucide-react'
import { readable, rolePath } from './api'
import type { Role, TicketRow } from './api'

export const value = (data: FormData, field: string) => String(data.get(field) ?? '').trim()

export function Heading({ title, subtitle, action }: { title: string; subtitle?: string; action?: ReactNode }) {
  return <header className="page-heading"><div><h1>{title}</h1>{subtitle && <p>{subtitle}</p>}</div>{action}</header>
}

export function Panel({ title, children }: { title?: string; children: ReactNode }) {
  return <section className="panel">{title && <h2>{title}</h2>}{children}</section>
}

export function ErrorBox({ error, retry }: { error: unknown; retry?: () => void }) {
  return <div role="alert" className="alert"><AlertTriangle size={18} />
    <div>{(error as Error)?.message || 'Something went wrong.'}{retry && <button onClick={retry}>Retry</button>}</div>
  </div>
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty"><Inbox size={24} />{children}</div>
}

export function Badge({ status }: { status?: string }) {
  return <span className={'badge ' + (status || '').toLowerCase()}>{readable(status)}</span>
}

export function AsyncForm({ children, action, label, reset = false, className }: {
  children: ReactNode; action: (data: FormData) => Promise<unknown>; label: string; reset?: boolean; className?: string;
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [success, setSuccess] = useState(false)
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    setError(null)
    setSuccess(false)
    setBusy(true)
    try {
      await action(new FormData(form))
      if (reset) form.reset()
      setSuccess(true)
    } catch (cause) { setError(cause) }
    finally { setBusy(false) }
  }
  return <form className={className || 'form'} onSubmit={submit}>
    <fieldset disabled={busy}>{children}<button className="primary" type="submit">{busy ? 'Working…' : label}</button></fieldset>
    {error != null && <ErrorBox error={error} />}
    {success && <p className="success" role="status"><CheckCircle2 size={16} /> Saved</p>}
  </form>
}

export function Action({ label, action }: { label: string; action: () => Promise<unknown> }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  return <div><button disabled={busy} onClick={async () => {
    setBusy(true)
    setError(null)
    try { await action() } catch (cause) { setError(cause) } finally { setBusy(false) }
  }}>{busy ? 'Working…' : label}</button>{error != null && <ErrorBox error={error} />}</div>
}

export function TicketList({ rows, role }: { rows: TicketRow[]; role: Role }) {
  if (!rows.length) return <Empty>No complaints match this view.</Empty>
  return <div className="ticket-list">{rows.map(row => <Link className="ticket-row" key={row.public_id}
    to={'/' + rolePath[role] + '/tickets/' + row.public_id}>
    <div><small>{row.public_id}</small><strong>{row.subject}</strong></div>
    <div className="badges"><Badge status={row.status} />{row.priority && <Badge status={row.priority} />}</div>
    <ArrowRight size={17} aria-hidden />
  </Link>)}</div>
}
