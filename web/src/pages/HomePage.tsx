import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router'
import { api } from '../api/client'
import { SESSION_KEY, useSession } from '../auth/session'
import type { CaseCount, DayCosts, Overview } from '../api/client'
import { Alert, Button, Card } from '../components/ui'
import { Panel } from '../work/components'
import { CASE_STATUS, eventLabel, formatUsd, taskLabel } from '../work/labels'
import { useOverview } from '../work/queries'

const ROLE_NAMES: Record<string, string> = {
  employee: 'Mitarbeiter',
  accounting: 'Buchhaltung',
  management: 'Leitung',
}
const AREA_NAMES: Record<string, string> = { support: 'Support', finance: 'Finanzen' }
const MODE: Record<DayCosts['mode'], string> = {
  disabled: 'KI ausgeschaltet',
  scripted: 'Testmodell, kostenlos',
  bedrock: 'Bedrock',
}

function byTask(counts: CaseCount[]): [string, CaseCount[]][] {
  const tasks = new Map<string, CaseCount[]>()
  for (const count of counts) tasks.set(count.task, [...(tasks.get(count.task) ?? []), count])
  return [...tasks]
}

function Costs({ costs }: { costs: DayCosts }) {
  return (
    <Panel title="Modellkosten heute (UTC)">
      <dl className="space-y-1 text-sm text-slate-700">
        <div>
          <dt className="inline font-medium">Geschätzt: </dt>
          <dd className="inline">{costs.estimated_usd === null ? 'nicht schätzbar' : formatUsd(costs.estimated_usd)}</dd>
        </div>
        <div>
          <dt className="inline font-medium">Tagesgrenze: </dt>
          <dd className="inline">{costs.limit_usd === null ? 'keine' : formatUsd(costs.limit_usd)}</dd>
        </div>
        <div>
          <dt className="inline font-medium">Modus: </dt>
          <dd className="inline">{MODE[costs.mode]}</dd>
        </div>
      </dl>
    </Panel>
  )
}

/** Counts of the own areas; the navigation leads to the lists. */
function OverviewPanels({ overview }: { overview: Overview }) {
  return (
    <>
      <Panel title="Vorgänge nach Ablauf">
        {overview.cases.length === 0 && <p className="text-sm text-slate-600">Noch keine Vorgänge.</p>}
        <ul className="space-y-2 text-sm text-slate-700">
          {byTask(overview.cases).map(([task, counts]) => (
            <li key={task}>
              <span className="font-medium">{taskLabel(task)}: </span>
              {counts.map((count) => `${String(count.count)} ${CASE_STATUS[count.status]}`).join(' · ')}
            </li>
          ))}
        </ul>
      </Panel>
      <Panel title="Freigaben">
        <p className="text-sm text-slate-700">
          {overview.open_approvals === 0
            ? 'Keine Freigabe wartet.'
            : `${String(overview.open_approvals)} warten auf eine Entscheidung.`}
        </p>
      </Panel>
      <Panel title={`Fehler der letzten ${String(overview.problem_hours)} Stunden`}>
        {overview.problems.length === 0 && <p className="text-sm text-slate-600">Keine Fehler.</p>}
        <ul className="space-y-1 text-sm text-slate-700">
          {overview.problems.map((problem) => (
            <li key={`${problem.kind} ${problem.code ?? ''}`}>
              {eventLabel(problem.kind)}
              {problem.code !== null && ` (${problem.code})`}: {problem.count}
            </li>
          ))}
        </ul>
      </Panel>
      {overview.costs !== null && <Costs costs={overview.costs} />}
    </>
  )
}

export function HomePage() {
  const session = useSession()
  const queryClient = useQueryClient()
  // No manual redirect: RequireStage sends the user to /login once the stage is "anonymous".
  // If logout fails, the session stays valid and the error is shown instead.
  const logout = useMutation({
    mutationFn: api.logout,
    onSettled: () => queryClient.invalidateQueries({ queryKey: SESSION_KEY }),
  })
  const user = session.data?.user
  const overview = useOverview()

  return (
    <>
    <Card title={user ? `Willkommen, ${user.display_name}` : 'Willkommen'}>
      {user && (
        <dl className="mb-4 space-y-1 text-sm text-slate-700">
          <div>
            <dt className="inline font-medium">Rollen: </dt>
            <dd className="inline">{user.roles.map((r) => ROLE_NAMES[r] ?? r).join(', ')}</dd>
          </div>
          <div>
            <dt className="inline font-medium">Bereiche: </dt>
            <dd className="inline">{user.areas.map((a) => AREA_NAMES[a] ?? a).join(', ')}</dd>
          </div>
        </dl>
      )}
      {/* Everything else is in the navigation. */}
      <p className="mb-4 text-sm">
        <Link className="underline" to="/chat">
          + Chat
        </Link>
      </p>
      {logout.isError && <Alert>{logout.error.message}</Alert>}
      <Button onClick={() => logout.mutate()} disabled={logout.isPending}>
        Abmelden
      </Button>
    </Card>
    {overview.error !== null && <Alert>{overview.error.message}</Alert>}
    {overview.data !== undefined && <OverviewPanels overview={overview.data} />}
    </>
  )
}
