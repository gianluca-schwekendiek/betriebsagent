import { NavLink, Outlet } from 'react-router'
import { useSession } from '../auth/session'
import { LiveUpdates } from '../work/live'

const PAGES = [
  { to: '/', label: 'Start' },
  { to: '/chat', label: 'Chats' },
  { to: '/freigaben', label: 'Freigaben' },
  { to: '/vorgaenge', label: 'Vorgänge' },
  // Everyone reads the knowledge by their rights (decision 0047).
  { to: '/wissen', label: 'Wissen' },
]
// Incoming invoices only for the finance area; the server checks the rights again.
const INVOICES = { to: '/rechnungen', label: 'Rechnungen' }
// Pipelines and the benchmark concern all areas: only for management (decisions 0040, 0041).
const MANAGEMENT = [
  { to: '/pipelines', label: 'Pipelines' },
  { to: '/benchmark', label: 'Benchmark' },
]
// Operating settings only for the role admin (decision 0046); the server checks it again.
const ADMIN = { to: '/einstellungen', label: 'Einstellungen' }

export function AppLayout() {
  const session = useSession().data
  const signedIn = session?.stage === 'authenticated'
  const user = session?.user
  const pages = [
    ...PAGES,
    ...(user?.areas.includes('finance') ? [INVOICES] : []),
    ...(user?.roles.includes('management') ? MANAGEMENT : []),
    ...(user?.roles.includes('admin') ? [ADMIN] : []),
  ]
  return (
    <div className="flex min-h-screen flex-col bg-slate-50">
      <header className="flex flex-wrap items-center gap-x-6 gap-y-2 border-b border-slate-200 bg-white px-4 py-3 sm:px-6">
        <span className="font-semibold">Business-Agent</span>
        {signedIn && (
          <nav aria-label="Hauptnavigation" className="flex gap-4 text-sm">
            {pages.map((page) => (
              <NavLink
                key={page.to}
                to={page.to}
                className={({ isActive }) => (isActive ? 'font-semibold underline' : 'hover:underline')}
                end={page.to === '/'}
              >
                {page.label}
              </NavLink>
            ))}
          </nav>
        )}
      </header>
      <main className="flex-1 px-4 pb-6">
        {signedIn ? (
          <LiveUpdates>
            <Outlet />
          </LiveUpdates>
        ) : (
          <Outlet />
        )}
      </main>
      <footer className="px-6 py-3 text-xs text-slate-500">
        Hinweis: Dieser Arbeitsbereich enthält KI-Funktionen. Antworten des Agenten erzeugt eine KI.
      </footer>
    </div>
  )
}
