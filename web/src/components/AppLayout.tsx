import { useMutation, useQueryClient } from '@tanstack/react-query'
import {
  Brain,
  ChartColumn,
  CircleCheck,
  ClipboardList,
  House,
  LogOut,
  Mail,
  MessagesSquare,
  Receipt,
  SlidersHorizontal,
  Workflow,
  type LucideIcon,
} from 'lucide-react'
import { NavLink, Outlet } from 'react-router'
import { api } from '../api/client'
import { SESSION_KEY, useSession } from '../auth/session'
import { LiveUpdates } from '../work/live'
import { useOverview } from '../work/queries'
import { Alert } from './ui'

interface Page {
  to: string
  label: string
  icon: LucideIcon
}

const PAGES: Page[] = [
  { to: '/', label: 'Start', icon: House },
  { to: '/chat', label: 'Chats', icon: MessagesSquare },
  { to: '/freigaben', label: 'Freigaben', icon: CircleCheck },
  { to: '/vorgaenge', label: 'Vorgänge', icon: ClipboardList },
  // Everyone reads the knowledge by their rights (decision 0047).
  { to: '/wissen', label: 'Wissen', icon: Brain },
  // The agent's mailbox, for all employees (decision 0060).
  { to: '/mail', label: 'Mail', icon: Mail },
]
// Incoming invoices only for the finance area; the server checks the rights again.
const INVOICES: Page = { to: '/rechnungen', label: 'Rechnungen', icon: Receipt }
// Pipelines and the benchmark concern all areas: only for management (decisions 0040, 0041).
// Admins connect systems on the page Pipelines (decision 0053), so they see it as well.
const PIPELINES: Page = { to: '/pipelines', label: 'Pipelines', icon: Workflow }
const BENCHMARK: Page = { to: '/benchmark', label: 'Benchmark', icon: ChartColumn }
// Operating settings only for the role admin (decision 0046); the server checks it again.
const ADMIN: Page = { to: '/einstellungen', label: 'Einstellungen', icon: SlidersHorizontal }

const ROLE_NAMES: Record<string, string> = {
  employee: 'Mitarbeiter',
  accounting: 'Buchhaltung',
  management: 'Leitung',
  admin: 'Admin',
}
const AREA_NAMES: Record<string, string> = { support: 'Support', finance: 'Finanzen' }

function initials(name: string): string {
  const parts = name.split(/\s+/).filter((part) => part !== '')
  return parts
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? '')
    .join('')
}

function RailLink({ page, count }: { page: Page; count?: number | undefined }) {
  const Icon = page.icon
  return (
    <NavLink
      to={page.to}
      end={page.to === '/'}
      className={({ isActive }) =>
        `flex min-h-10 items-center gap-3.5 rounded-lg px-3 py-2.5 text-sm ${
          isActive ? 'bg-raised text-ink' : 'text-muted hover:bg-raised hover:text-ink'
        }`
      }
    >
      <span className="relative flex shrink-0">
        <Icon size={20} strokeWidth={1.8} />
        {count !== undefined && count > 0 && (
          // The number is visible on the icon even when the rail is closed; the link keeps its name.
          <span
            aria-hidden="true"
            className="absolute -top-1.5 -right-2.5 rounded-full bg-warn px-1.5 text-[11px] leading-4 font-bold text-ground"
          >
            {count}
          </span>
        )}
      </span>
      <span className="rail-label">{page.label}</span>
    </NavLink>
  )
}

/** The navigation: a rail of icons that stays in place and opens over the content (decision 0051). */
function Rail() {
  const user = useSession().data?.user
  const queryClient = useQueryClient()
  const overview = useOverview()
  // No manual redirect: RequireStage sends the user to /login once the stage is "anonymous".
  // If logout fails, the session stays valid and the error is shown instead.
  const logout = useMutation({
    mutationFn: api.logout,
    onSettled: () => queryClient.invalidateQueries({ queryKey: SESSION_KEY }),
  })
  const pages = [...PAGES, ...(user?.areas.includes('finance') ? [INVOICES] : [])]
  const extra = [
    ...(user?.roles.includes('management') || user?.roles.includes('admin') ? [PIPELINES] : []),
    ...(user?.roles.includes('management') ? [BENCHMARK] : []),
    ...(user?.roles.includes('admin') ? [ADMIN] : []),
  ]
  const open = overview.data?.open_approvals
  return (
    <div className="rail sticky top-0 z-20 h-screen w-16 shrink-0">
      <div className="rail-nav absolute inset-y-0 left-0 flex flex-col overflow-hidden border-r border-line bg-rail px-2.5 py-4">
        <div className="flex items-center gap-3 px-1.5 pb-5">
          <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-ink text-[13px] font-bold text-ground">
            BA
          </span>
          <span className="rail-label font-semibold">Betriebs-Agent</span>
        </div>
        <nav aria-label="Hauptnavigation" className="flex flex-col gap-0.5">
          {pages.map((page) => (
            <RailLink key={page.to} page={page} count={page.to === '/freigaben' ? open : undefined} />
          ))}
          {extra.length > 0 && <span aria-hidden="true" className="mx-2 my-2.5 border-t border-line" />}
          {extra.map((page) => (
            <RailLink key={page.to} page={page} />
          ))}
        </nav>
        <div className="mt-auto flex items-center gap-3 border-t border-line px-1 pt-3">
          <span
            aria-hidden="true"
            className="flex size-9 shrink-0 items-center justify-center rounded-full bg-raised text-[13px] font-semibold"
          >
            {initials(user?.display_name ?? '')}
          </span>
          {/* A fixed width: the lines wrap as in the open rail, also while it is closed. */}
          <div className="rail-label rail-wrap w-[8.25rem] shrink-0">
            <div className="truncate text-sm">{user?.display_name}</div>
            <div className="text-xs leading-snug text-ink/80">{user?.roles.map((r) => ROLE_NAMES[r] ?? r).join(', ')}</div>
            <div className="text-xs leading-snug text-ink/80">{user?.areas.map((a) => AREA_NAMES[a] ?? a).join(', ')}</div>
          </div>
          <button
            type="button"
            className="rail-label flex size-9 shrink-0 items-center justify-center rounded-lg text-muted hover:bg-raised hover:text-ink disabled:opacity-50"
            aria-label="Abmelden"
            title="Abmelden"
            onClick={() => logout.mutate()}
            disabled={logout.isPending}
          >
            <LogOut size={16} />
          </button>
        </div>
        {logout.isError && <Alert>{logout.error.message}</Alert>}
      </div>
    </div>
  )
}

export function AppLayout() {
  const signedIn = useSession().data?.stage === 'authenticated'
  return (
    <div className="flex min-h-screen bg-ground text-ink">
      {signedIn && <Rail />}
      <div className="flex min-w-0 flex-1 flex-col">
        {!signedIn && (
          <header className="flex items-center gap-3 border-b border-line px-4 py-3 sm:px-6">
            <span
              aria-hidden="true"
              className="flex size-8 items-center justify-center rounded-lg bg-ink text-[13px] font-bold text-ground"
            >
              BA
            </span>
            <span className="font-semibold">Betriebs-Agent</span>
          </header>
        )}
        <main className="flex-1 px-4 pb-6">
          {signedIn ? (
            <LiveUpdates>
              <Outlet />
            </LiveUpdates>
          ) : (
            <Outlet />
          )}
        </main>
        <footer className="px-6 py-3 text-xs text-muted">
          Hinweis: Dieser Arbeitsbereich enthält KI-Funktionen. Antworten des Agenten erzeugt eine KI.
        </footer>
      </div>
    </div>
  )
}
