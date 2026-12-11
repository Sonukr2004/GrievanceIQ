import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api, readable, taxonomy } from './api'
import type { List, Option } from './api'
import { AsyncForm, Badge, Empty, ErrorBox, Heading, Panel, value } from './components'

type RecordRow = {
  id: string; name?: string; email?: string; code?: string; sector?: string; status?: string; active?: boolean;
  aliases?: string[]; sla_hours?: Record<string, number>; organization_id?: string; department_id?: string;
  category?: string;
}
const titles: Record<string, string> = {
  'organizations': 'Organizations', 'org-admins': 'Organization administrators', 'departments': 'Departments',
  'agents': 'Agents', 'routing-rules': 'Routing rules',
}

export function Registry({ kind, owner }: { kind: string; owner: string }) {
  const path = '/' + owner + '/' + kind
  const rows = useQuery({ queryKey: ['registry', path], queryFn: () => api<List<RecordRow>>(path) })
  const orgs = useQuery({ queryKey: ['registry-options', 'orgs'], queryFn: () => api<List<Option>>('/central/organizations'),
    enabled: kind === 'org-admins' })
  const depts = useQuery({ queryKey: ['registry-options', 'departments'], queryFn: () => api<List<RecordRow>>('/org/departments'),
    enabled: ['agents', 'routing-rules'].includes(kind) })
  const [selected, select] = useState<RecordRow | null>(null)
  const registry = kind === 'organizations'
  const department = kind === 'departments'
  const rule = kind === 'routing-rules'
  const staff = kind === 'agents' || kind === 'org-admins'
  const available = depts.data?.items.filter(item => item.active) || []
  function departmentSelect(required = true) {
    return <label>Department<select name="department" required={required} defaultValue={selected?.department_id || ''}>
      <option value="">{required ? 'Choose a department' : 'Keep current department'}</option>
      {available.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
    </select></label>
  }
  return <><Heading title={titles[kind]} /><div className="detail-grid">
    <Panel title="Directory">
      {rows.isError ? <ErrorBox error={rows.error} retry={() => void rows.refetch()} /> :
        !rows.data ? <p role="status">Loading records…</p> : !rows.data.items.length ? <Empty>No records yet.</Empty> :
        rows.data.items.map(item => <div className="notice" key={item.id}>
          <div><strong>{item.name || readable(item.category)}</strong><p>{item.email || readable(item.sector || item.code)}</p>
            <Badge status={item.status || (item.active ? 'ACTIVE' : 'INACTIVE')} /></div>
          <button onClick={() => select(item)}>Edit</button>
        </div>)}
    </Panel>
    <Panel title={selected ? 'Edit record' : 'Add record'}>
      {selected && <button onClick={() => select(null)}>Add another record</button>}
      {orgs.isError && <ErrorBox error={orgs.error} retry={() => void orgs.refetch()} />}
      {depts.isError && <ErrorBox error={depts.error} retry={() => void depts.refetch()} />}
      <AsyncForm key={selected?.id || 'new'} label={selected ? 'Save changes' : 'Create record'} reset={!selected}
        action={async data => {
          let payload: object
          if (registry) payload = { name: value(data, 'name'), code: value(data, 'code'),
            sector: value(data, 'sector'), status: value(data, 'status'), aliases: value(data, 'aliases').split(',').map(s => s.trim()).filter(Boolean),
            sla_hours: { high: Number(value(data, 'high')), medium: Number(value(data, 'medium')), low: Number(value(data, 'low')) } }
          else if (department) payload = { name: value(data, 'name'), code: value(data, 'code'), active: data.has('active') }
          else if (rule) payload = { category: value(data, 'category'), department_id: value(data, 'department'), active: data.has('active') }
          else if (selected) payload = { active: data.has('active'), department_id: value(data, 'department') || null }
          else payload = { name: value(data, 'name'), email: value(data, 'email'), password: String(data.get('password')),
            organization_id: value(data, 'organization') || null, department_id: value(data, 'department') || null }
          await api(path + (selected ? '/' + selected.id : ''), selected ? 'PATCH' : 'POST', payload)
          await rows.refetch()
        }}>
        {(registry || department || (staff && !selected)) &&
          <label>Name<input name="name" required minLength={2} defaultValue={selected?.name} /></label>}
        {(registry || department) &&
          <label>Code<input name="code" required pattern="[a-z0-9\-]{2,32}" defaultValue={selected?.code} /></label>}
        {registry && <>
          <label>Sector<select name="sector" defaultValue={selected?.sector}>
            {Object.keys(taxonomy).map(item => <option key={item} value={item}>{readable(item)}</option>)}</select></label>
          <label>Approval<select name="status" defaultValue={selected?.status || 'PENDING'}>
            {['PENDING','APPROVED','SUSPENDED'].map(item => <option key={item} value={item}>{readable(item)}</option>)}</select></label>
          <label>Aliases (comma separated)<input name="aliases" defaultValue={selected?.aliases?.join(', ')} /></label>
          {Object.entries({ high: 24, medium: 72, low: 120 }).map(([priority, duration]) =>
            <label key={priority}>{readable(priority)} SLA hours<input type="number" name={priority} min={1} max={8760}
              defaultValue={selected?.sla_hours?.[priority] ?? duration} required /></label>)}
        </>}
        {!registry && (!staff || selected) && <label className="checkbox"><input type="checkbox" name="active"
          defaultChecked={selected?.active ?? true} /> Active</label>}
        {staff && !selected && <>
          <label>Email<input name="email" required type="email" /></label>
          <label>Initial password<input name="password" required minLength={12} maxLength={128} type="password" /></label>
          {kind === 'org-admins' && <label>Organization<select name="organization" required>
            <option value="">Choose an organization</option>{orgs.data?.items.map(item =>
              <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>}
        </>}
        {kind === 'agents' && departmentSelect(!selected)}
        {rule && <>
          <label>Issue category<select name="category" defaultValue={selected?.category}>
            {[...new Set(Object.values(taxonomy).flat())].map(item => <option key={item} value={item}>{readable(item)}</option>)}</select></label>
          {departmentSelect()}
        </>}
      </AsyncForm>
    </Panel>
  </div></>
}

type Metrics = { status: string; dataset?: string; split_sha256?: string;
  pipeline_reports?: Record<string, { source: string; language_accuracy: Record<string, { accuracy: number; n: number }>;
    translation?: { bleu: number; chrf: number; pairs: number; missing_outputs: number };
    linking?: { precision: number; recall: number }; department_suggestion_accuracy?: number; manual_review_rate?: number }>;
  models: Record<string, Record<string, {
  macro_f1: number; weighted_f1: number; n: number; labels: string[]; confusion_matrix: number[][];
  latency_ms: { p50: number; p95: number }; manual_review_rate?: number; high_recall?: number;
}>> }

export function ModelMetrics() {
  const result = useQuery({ queryKey: ['metrics'], queryFn: () => api<Metrics>('/central/model-metrics') })
  return <><Heading title="Model evaluation" subtitle="Measured performance on the held-out dataset." />
    {result.isError ? <ErrorBox error={result.error} retry={() => void result.refetch()} /> :
      !result.data ? <p role="status">Loading model results…</p> : <>
        <Panel><Badge status={result.data.status} /><p>{result.data.dataset || 'Training artifacts are unavailable.'}</p>
          {result.data.split_sha256 && <details><summary>Split fingerprint</summary><pre>{result.data.split_sha256}</pre></details>}</Panel>
        {Object.entries(result.data.models).flatMap(([name, sectors]) => Object.entries(sectors).map(([sector, metrics]) =>
          <Panel key={name + sector} title={readable(name) + ' · ' + readable(sector)}>
            <dl className="facts"><div><dt>Macro F1</dt><dd>{metrics.macro_f1.toFixed(3)}</dd></div>
              <div><dt>Weighted F1</dt><dd>{metrics.weighted_f1.toFixed(3)}</dd></div>
              <div><dt>Test examples</dt><dd>{metrics.n}</dd></div>
              <div><dt>CPU p95</dt><dd>{metrics.latency_ms.p95.toFixed(1)} ms</dd></div>
              {metrics.manual_review_rate !== undefined && <div><dt>Review rate</dt><dd>{(100 * metrics.manual_review_rate).toFixed(1)}%</dd></div>}
              {metrics.high_recall !== undefined && <div><dt>High urgency recall</dt><dd>{metrics.high_recall.toFixed(3)}</dd></div>}
            </dl><details><summary>Confusion matrix</summary><div className="table-wrap"><table>
              <thead><tr><th>Actual / predicted</th>{metrics.labels.map(label => <th key={label}>{readable(label)}</th>)}</tr></thead>
              <tbody>{metrics.confusion_matrix.map((line, i) => <tr key={metrics.labels[i]}>
                <th>{readable(metrics.labels[i])}</th>{line.map((count, j) => <td key={metrics.labels[j]}>{count}</td>)}</tr>)}</tbody>
            </table></div></details>
          </Panel>))}
        {Object.entries(result.data.pipeline_reports || {}).map(([name, report]) =>
          <Panel key={name} title={'Pipeline benchmark · ' + readable(name)}>
            <p>{report.source}</p>
            <dl className="facts">{Object.entries(report.language_accuracy).map(([language, score]) =>
              <div key={language}><dt>{language} detection ({score.n} cases)</dt><dd>{(score.accuracy * 100).toFixed(1)}%</dd></div>)}
              {report.translation && <>
                <div><dt>Translation chrF / BLEU</dt><dd>{report.translation.chrf.toFixed(1)} / {report.translation.bleu.toFixed(1)}</dd></div>
                <div><dt>Missing translations</dt><dd>{report.translation.missing_outputs} / {report.translation.pairs}</dd></div>
              </>}
              {report.linking && <div><dt>Linking precision / recall</dt><dd>{report.linking.precision.toFixed(2)} / {report.linking.recall.toFixed(2)}</dd></div>}
              {report.department_suggestion_accuracy !== undefined &&
                <div><dt>Department suggestion accuracy</dt><dd>{(report.department_suggestion_accuracy * 100).toFixed(1)}%</dd></div>}
              {report.manual_review_rate !== undefined &&
                <div><dt>Human review rate</dt><dd>{(report.manual_review_rate * 100).toFixed(1)}%</dd></div>}
            </dl>
          </Panel>)}
      </>}
  </>
}

type AuditRow = { id: string; action: string; created_at: string; ticket_id?: string; reason?: string; before?: object; after?: object }

export function Audit() {
  const [offset, setOffset] = useState(0)
  const result = useQuery({ queryKey: ['audit', offset], queryFn: () => api<List<AuditRow>>('/central/audit?offset=' + offset) })
  return <><Heading title="Audit log" subtitle="Review recorded case, routing, and access events." /><Panel>
    {result.isError ? <ErrorBox error={result.error} retry={() => void result.refetch()} /> : !result.data
      ? <p role="status">Loading audit records…</p> : !result.data.items.length ? <Empty>No audit events.</Empty> :
      result.data.items.map(item => <details key={item.id}><summary>{readable(item.action)} · {new Date(item.created_at).toLocaleString()}</summary>
        <pre>{JSON.stringify({ ticket_id: item.ticket_id, reason: item.reason, before: item.before, after: item.after }, null, 2)}</pre>
      </details>)}
    <div className="buttons pagination"><button disabled={!offset} onClick={() => setOffset(offset - 50)}>Previous</button>
      <button disabled={offset + 50 >= (result.data?.total || 0)} onClick={() => setOffset(offset + 50)}>Next</button></div>
  </Panel></>
}
