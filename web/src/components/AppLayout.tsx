import { useMutation, useQueryClient } from '@tanstack/react-query'
import {
  Brain,
  ChartColumn,
  CircleCheck,
  ClipboardList,
  House,
  KeyRound,
  LogOut,
  Mail,
  Menu,
  MessagesSquare,
  Receipt,
  SlidersHorizontal,
  Workflow,
  type LucideIcon,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router'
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

/** `labelled`: the name always shows, as in the list "Mehr"; in the rail only when it opens. */
function RailLink({ page, count, labelled = false }: { page: Page; count?: number | undefined; labelled?: boolean }) {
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
      <span className={labelled ? '' : 'rail-label'}>{page.label}</span>
    </NavLink>
  )
}

/** The pages a person may open, the open approvals and the logout; shared by both navigations. */
function useNavigation() {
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
  return { user, logout, pages, extra, open: overview.data?.open_approvals }
}

// Below this width the bar at the bottom replaces the rail (11.12.2026): the rail opens on hover,
// which touch screens do not have.
const NARROW = '(max-width: 767px)'

function useNarrow(): boolean {
  const query = typeof window.matchMedia === 'function' ? window.matchMedia(NARROW) : null
  const [narrow, setNarrow] = useState(query?.matches ?? false)
  useEffect(() => {
    if (query === null) return undefined
    const change = () => setNarrow(query.matches)
    query.addEventListener('change', change)
    return () => query.removeEventListener('change', change)
  }, [query])
  return narrow
}

// The four pages used most on the go; the others sit behind "Mehr".
const BAR_PAGES = new Set(['/', '/chat', '/freigaben', '/vorgaenge'])

function BarLink({ page, count }: { page: Page; count?: number | undefined }) {
  const Icon = page.icon
  return (
    <NavLink
      to={page.to}
      end={page.to === '/'}
      className={({ isActive }) =>
        `flex min-w-0 flex-1 flex-col items-center gap-0.5 py-2 text-[11px] ${isActive ? 'text-ink' : 'text-muted'}`
      }
    >
      <span className="relative flex">
        <Icon size={22} strokeWidth={1.8} />
        {count !== undefined && count > 0 && (
          <span
            aria-hidden="true"
            className="absolute -top-1.5 -right-3 rounded-full bg-warn px-1.5 text-[11px] leading-4 font-bold text-ground"
          >
            {count}
          </span>
        )}
      </span>
      <span className="truncate">{page.label}</span>
    </NavLink>
  )
}

/** The navigation on narrow screens (11.12.2026): four pages at the thumb, the rest behind "Mehr". */
function BottomBar() {
  const { user, logout, pages, extra, open } = useNavigation()
  // The list is open on the page where it was opened: a new page closes it by itself.
  const path = useLocation().pathname
  const [openAt, setOpenAt] = useState<string | null>(null)
  const more = openAt === path
  const setMore = (value: boolean) => setOpenAt(value ? path : null)
  useEffect(() => {
    if (!more) return undefined
    const close = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpenAt(null)
    }
    window.addEventListener('keydown', close)
    return () => window.removeEventListener('keydown', close)
  }, [more])
  const rest = [...pages.filter((page) => !BAR_PAGES.has(page.to)), ...extra]
  return (
    <div className="fixed inset-x-0 bottom-0 z-30 border-t border-line bg-rail pb-[env(safe-area-inset-bottom)]">
      {more && (
        <div id="more-pages" className="absolute inset-x-0 bottom-full border-t border-line bg-rail px-3 py-3">
          <nav aria-label="Weitere Seiten" className="grid grid-cols-2 gap-1">
            {rest.map((page) => (
              <RailLink key={page.to} page={page} labelled />
            ))}
          </nav>
          <div className="mt-3 flex items-center gap-3 border-t border-line px-1 pt-3 text-sm">
            <span className="min-w-0 flex-1 truncate">{user?.display_name}</span>
            <NavLink
              to="/passwort"
              className="flex items-center gap-2 rounded-lg px-3 py-2 text-muted hover:bg-raised hover:text-ink"
            >
              <KeyRound size={16} />
              Passwort
            </NavLink>
            <button
              type="button"
              className="flex items-center gap-2 rounded-lg px-3 py-2 text-muted hover:bg-raised hover:text-ink disabled:opacity-50"
              onClick={() => logout.mutate()}
              disabled={logout.isPending}
            >
              <LogOut size={16} />
              Abmelden
            </button>
          </div>
          {logout.isError && <Alert>{logout.error.message}</Alert>}
        </div>
      )}
      <nav aria-label="Navigation unten" className="flex">
        {pages
          .filter((page) => BAR_PAGES.has(page.to))
          .map((page) => (
            <BarLink key={page.to} page={page} count={page.to === '/freigaben' ? open : undefined} />
          ))}
        <button
          type="button"
          aria-expanded={more}
          aria-controls="more-pages"
          className={`flex min-w-0 flex-1 flex-col items-center gap-0.5 py-2 text-[11px] ${more ? 'text-ink' : 'text-muted'}`}
          onClick={() => setMore(!more)}
        >
          <Menu size={22} strokeWidth={1.8} />
          Mehr
        </button>
      </nav>
    </div>
  )
}

/** The navigation: a rail of icons that stays in place and opens over the content (decision 0051). */
function Rail() {
  const { user, logout, pages, extra, open } = useNavigation()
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
          <div className="rail-label rail-wrap w-[7.5rem] shrink-0">
            <div className="truncate text-sm">{user?.display_name}</div>
            <div className="text-xs leading-snug text-ink/80">{user?.roles.map((r) => ROLE_NAMES[r] ?? r).join(', ')}</div>
            <div className="text-xs leading-snug text-ink/80">{user?.areas.map((a) => AREA_NAMES[a] ?? a).join(', ')}</div>
          </div>
          {/* The own account: change the password (11.12.2026), log out; one above the other. */}
          <div className="rail-label flex shrink-0 flex-col gap-1">
            <NavLink
              to="/passwort"
              className="flex size-8 items-center justify-center rounded-lg text-muted hover:bg-raised hover:text-ink"
              aria-label="Passwort ändern"
              title="Passwort ändern"
            >
              <KeyRound size={16} />
            </NavLink>
            <button
              type="button"
              className="flex size-8 items-center justify-center rounded-lg text-muted hover:bg-raised hover:text-ink disabled:opacity-50"
              aria-label="Abmelden"
              title="Abmelden"
              onClick={() => logout.mutate()}
              disabled={logout.isPending}
            >
              <LogOut size={16} />
            </button>
          </div>
        </div>
        {logout.isError && <Alert>{logout.error.message}</Alert>}
      </div>
    </div>
  )
}

export function AppLayout() {
  const signedIn = useSession().data?.stage === 'authenticated'
  const narrow = useNarrow()
  return (
    <div className="flex min-h-screen bg-ground text-ink">
      {signedIn && !narrow && <Rail />}
      {signedIn && narrow && <BottomBar />}
      {/* Room for the bar at the bottom, so it covers neither content nor the AI notice. */}
      <div className={`flex min-w-0 flex-1 flex-col ${signedIn && narrow ? 'pb-16' : ''}`}>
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
