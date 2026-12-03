import { NavLink, Outlet } from 'react-router'
import { useSession } from '../auth/session'

const PAGES = [
  { to: '/', label: 'Start' },
  { to: '/chat', label: 'Chats' },
  { to: '/freigaben', label: 'Freigaben' },
  { to: '/vorgaenge', label: 'Vorgänge' },
]
// Incoming invoices only for the finance area; the server checks the rights again.
const INVOICES = { to: '/rechnungen', label: 'Rechnungen' }

export function AppLayout() {
  const session = useSession().data
  const signedIn = session?.stage === 'authenticated'
  const pages = session?.user?.areas.includes('finance') ? [...PAGES, INVOICES] : PAGES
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
        <Outlet />
      </main>
      <footer className="px-6 py-3 text-xs text-slate-500">
        Hinweis: Dieser Arbeitsbereich enthält KI-Funktionen. Antworten des Agenten erzeugt eine KI.
      </footer>
    </div>
  )
}
