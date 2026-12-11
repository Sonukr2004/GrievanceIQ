export type Role = 'CITIZEN' | 'CENTRAL_ADMIN' | 'ORG_ADMIN' | 'AGENT'
export type User = { id: string; name: string; email: string; role: Role; preferred_language: string; department_id?: string }
export type Session = { access_token: string; csrf: string; user: User }
export type TextPreview = {
  detected_language?: string | null
  confidence: number
  source: string
  english_text?: string | null
  available: boolean
}
export type List<T> = { items: T[]; total?: number }
export type Option = { id: string; name: string; sector?: string }
export type TicketRow = {
  public_id: string; subject: string; status: string; priority?: string;
  analysis_status: string; escalation_status: string; created_at?: string; due_at?: string;
}
export type Ticket = TicketRow & {
  version: number; original_text: string; raw_translation?: string; normalized_english?: string;
  organization_id?: string; department_id?: string; assigned_agent_id?: string;
  preferred_language: string; detected_language?: string; reference_id?: string;
  primary_category?: string; secondary_categories?: { category: string; source: string }[];
  sentiment?: string; priority_reason?: string; sector?: string; review_reasons?: string[];
  organization_candidates?: { organization_id: string; name: string; evidence: string; score: number }[];
  messages: { id: string; author_role: Role; original_body: string; translated_body?: string; visibility: string }[];
  model_metadata?: Record<string, unknown>; entities?: Record<string, string[]>;
  duplicate_candidates?: { public_id: string; similarity: number }[];
}
let active: Session | null = null
let refreshing: Promise<Session> | null = null
const csrfKey = 'grv-csrf'

export function setSession(session: Session | null) {
  active = session
  if (session) sessionStorage.setItem(csrfKey, session.csrf)
  else sessionStorage.removeItem(csrfKey)
}

async function send<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const response = await fetch('/api/v1' + path, {
    method, credentials: 'same-origin',
    headers: {
      ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
      ...(active ? { Authorization: 'Bearer ' + active.access_token } : {}),
      'X-CSRF-Token': active?.csrf || sessionStorage.getItem(csrfKey) || '',
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  const data = await response.json()
  if (!response.ok) {
    const details = Array.isArray(data.details) ? data.details.map(
      (item: { field: string; message: string }) => item.field.replace(/^body\./, '') + ' ' + item.message
    ).join('. ') : ''
    throw Object.assign(new Error([data.message, details].filter(Boolean).join(' ')), { status: response.status })
  }
  return data as T
}

export function recoverSession() {
  if (!refreshing) refreshing = send<Session>('/auth/refresh', 'POST')
    .then(session => { setSession(session); return session })
    .catch(error => { setSession(null); throw error })
    .finally(() => { refreshing = null })
  return refreshing
}

export async function api<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  try {
    return await send<T>(path, method, body)
  } catch (error) {
    if ((error as { status?: number }).status !== 401 || path.startsWith('/auth/') || !active) throw error
    await recoverSession()
    return send<T>(path, method, body)
  }
}

export function readable(value?: string | null) {
  if (!value) return '—'
  return value.replaceAll('_', ' ').toLowerCase().replace(/\b\w/g, character => character.toUpperCase())
}

export const rolePath: Record<Role, string> = {
  CITIZEN: 'citizen', CENTRAL_ADMIN: 'central', ORG_ADMIN: 'org', AGENT: 'agent',
}

export const languages = [
  ['auto', 'Detect automatically'], ['en', 'English'], ['hi', 'हिन्दी · Hindi'],
  ['kn', 'ಕನ್ನಡ · Kannada'], ['ta', 'தமிழ் · Tamil'], ['te', 'తెలుగు · Telugu'],
  ['hinglish', 'Hinglish (experimental)'],
]

export const taxonomy: Record<string, string[]> = {
  ecommerce: ['DAMAGED_PRODUCT', 'WRONG_PRODUCT', 'REFUND_DELAY', 'RETURN_REQUEST', 'DELIVERY_DELAY',
    'MISSING_ORDER', 'PAYMENT_FAILURE', 'DUPLICATE_CHARGE', 'OTHER'],
  banking: ['FAILED_TRANSFER', 'UNAUTHORIZED_TRANSACTION', 'ATM_FAILURE', 'ACCOUNT_ACCESS', 'CARD_ISSUE', 'OTHER'],
  telecom: ['NETWORK_ISSUE', 'INTERNET_OUTAGE', 'RECHARGE_FAILURE', 'BILLING_ISSUE', 'OTHER'],
  utilities: ['POWER_OUTAGE', 'SERVICE_INTERRUPTION', 'BILLING_ISSUE', 'OTHER'],
}
