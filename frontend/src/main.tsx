import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Link, Navigate, NavLink, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { AudioLines, Bell, ClipboardList, LayoutDashboard, LogOut, Settings } from 'lucide-react'
import { api, recoverSession, rolePath, setSession } from './api'
import type { Session, User } from './api'
import { Action, Heading } from './components'
import { Audit, ModelMetrics, Registry } from './admin'
import { Detail } from './detail'
import { Dashboard, Landing, NewComplaint, Notifications, Profile, SignIn, TicketsPage } from './pages'
import './styles.css'

const query = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 1000 } } })

function Workspace({ user, setUser }: { user: User; setUser: (user: User | null) => void }) {
  const role = rolePath[user.role]
  const root = '/' + role
  const extras = role === 'central'
    ? [['review','Central review'],['organizations','Organizations'],['org-admins','Organization admins'],
       ['escalations','Escalations'],['model-evaluation','Model evaluation'],['audit','Audit log']]
    : role === 'org' ? [['departments','Departments'],['agents','Agents'],['routing-rules','Routing rules'],
      ['escalations','Escalations']] : role === 'citizen' ? [['new','New complaint']] : []
  const roleLabels: Record<string, string> = { citizen: 'Citizen portal', central: 'Central authority', org: 'Organization admin', agent: 'Support team' }
  return <div className="shell">
    <aside className="sidebar">
      <Link className="brand" to={root}><AudioLines />GrievanceIQ</Link>
      <p className="workspace-label">{roleLabels[role]}</p>
      <nav aria-label="Workspace">
        <NavLink end to={root}><LayoutDashboard size={17} /> Overview</NavLink>
        <NavLink to={root + '/tickets'}><ClipboardList size={17} /> Complaints</NavLink>
        {extras.map(([path, label]) => <NavLink key={path} to={root + '/' + path}>{label}</NavLink>)}
        <NavLink to={root + '/notifications'}><Bell size={17} /> Notifications</NavLink>
        <NavLink to={root + '/profile'}><Settings size={17} /> Profile</NavLink>
      </nav>
      <div className="sidebar-footer"><LogOut size={16} /><Action label="Sign out" action={async () => {
        await api('/auth/logout', 'POST')
        setSession(null)
        query.clear()
        setUser(null)
      }} /></div>
    </aside>
    <div className="workspace">
      <header className="topbar"><span>Academic demonstration</span><span>{user.name}</span></header>
      <main className="workspace-main">
        <Routes>
          <Route index element={<Dashboard user={user} />} />
          <Route path="tickets" element={<TicketsPage user={user} />} />
          <Route path="tickets/:id" element={<Detail user={user} />} />
          <Route path="notifications" element={<Notifications user={user} />} />
          <Route path="profile" element={<Profile user={user} update={setUser} />} />
          {role === 'citizen' && <Route path="new" element={<NewComplaint user={user} />} />}
          {role === 'central' && <>
            <Route path="review" element={<TicketsPage user={user} kind="review" />} />
            <Route path="model-evaluation" element={<ModelMetrics />} />
            <Route path="audit" element={<Audit />} />
          </>}
          {['central', 'org'].includes(role) && <Route path="escalations" element={<TicketsPage user={user} kind="escalations" />} />}
          {(role === 'central' ? ['organizations','org-admins'] : role === 'org' ? ['departments','agents','routing-rules'] : [])
            .map(kind => <Route key={kind} path={kind} element={<Registry key={kind} kind={kind} owner={role} />} />)}
          <Route path="*" element={<Heading title="Page not found" action={<Link to={root}>Return to overview</Link>} />} />
        </Routes>
      </main>
    </div>
  </div>
}

function App() {
  const [user, setUser] = useState<User | null>(null)
  const [initializing, setInitializing] = useState(true)
  useEffect(() => {
    if (!sessionStorage.getItem('grv-csrf')) { setInitializing(false); return }
    recoverSession().then(result => setUser(result.user)).catch(() => setUser(null))
      .finally(() => setInitializing(false))
  }, [])
  const signedIn = (session: Session) => {
    query.clear()
    setSession(session)
    setUser(session.user)
  }
  if (initializing) return <main className="auth-page"><p role="status">Restoring your session…</p></main>
  return <Routes>
    <Route path="/" element={user ? <Navigate to={'/' + rolePath[user.role]} replace /> : <Landing />} />
    <Route path="/login" element={<SignIn onSession={signedIn} />} />
    <Route path="/register" element={<SignIn register onSession={signedIn} />} />
    {user && <Route path={'/' + rolePath[user.role] + '/*'} element={<Workspace user={user} setUser={setUser} />} />}
    <Route path="*" element={<Navigate to={user ? '/' + rolePath[user.role] : '/login'} replace />} />
  </Routes>
}

createRoot(document.getElementById('root')!).render(
  <QueryClientProvider client={query}><BrowserRouter><App /></BrowserRouter></QueryClientProvider>,
)
