import { BarElement, CategoryScale, Chart as ChartJS, Legend, LinearScale, Tooltip } from 'chart.js'
import { CircleAlert, Clock, MessageSquarePlus, Upload, type LucideIcon } from 'lucide-react'
import { useState } from 'react'
import { Bar } from 'react-chartjs-2'
import { Link } from 'react-router'
import { api, type CaseCount, type Currency, type DayCosts, type DayHistory, type Overview } from '../api/client'
import { useSession } from '../auth/session'
import { actionSummary } from './actions'
import { ButtonGroup, GroupButton, PlainText, StatusIcon, type Tone } from './components'
import { ApprovalBalanceTile, ModelUsageTile, SystemHealthTile, TaskCostsTile } from './insightTiles'
import { CASE_ICON, CASE_STATUS, CASE_TONE, eventLabel, formatTime, taskLabel } from './labels'
import { money as moneyOf, type Money } from './money'
import { useApprovals, useCases, useDashboardHistory, useDashboardLayout, useReloadWork } from './queries'
import { SMALL_ACTION } from './styles'
import { TILE_TITLE } from './tileNames'

ChartJS.register(BarElement, CategoryScale, LinearScale, Tooltip, Legend)
// Graphit (decision 0051): axis text in the muted grey, grid lines like the other lines.
ChartJS.defaults.color = '#a1a1aa'
ChartJS.defaults.borderColor = '#232327'

const MODE: Record<DayCosts['mode'], string> = {
  disabled: 'KI ausgeschaltet',
  scripted: 'Testmodell, kostenlos',
  live: 'Echte Modelle',
}

function Figure(props: { value: number; note: string; tone: Tone; icon: LucideIcon }) {
  return (
    <div className="flex items-center gap-2">
      <span className="text-3xl font-semibold">{props.value}</span>
      {props.value !== 0 && <StatusIcon tone={props.tone} icon={props.icon} label={props.note} />}
    </div>
  )
}

function OpenApprovals({ overview }: { overview: Overview }) {
  return (
    <>
      <Figure value={overview.open_approvals} note="wartet" tone="warn" icon={Clock} />
      <p className="mt-1 text-sm text-muted">
        {overview.open_approvals === 0
          ? 'Keine Freigabe wartet.'
          : `${String(overview.open_approvals)} warten auf eine Entscheidung.`}
      </p>
    </>
  )
}

function Errors({ overview }: { overview: Overview }) {
  const total = overview.problems.reduce((sum, problem) => sum + problem.count, 0)
  return (
    <>
      <Figure value={total} note="Fehler" tone="err" icon={CircleAlert} />
      <p className="mt-1 text-xs text-muted">Letzte {overview.problem_hours} Stunden</p>
      {overview.problems.length === 0 && <p className="mt-1 text-sm text-muted">Keine Fehler.</p>}
      <ul className="mt-1 space-y-0.5 text-sm text-muted">
        {overview.problems.map((problem) => (
          <li key={`${problem.kind} ${problem.code ?? ''}`}>
            {eventLabel(problem.kind)}
            {problem.code !== null && ` (${problem.code})`}: {problem.count}
          </li>
        ))}
      </ul>
    </>
  )
}

function byTask(counts: CaseCount[]): [string, CaseCount[]][] {
  const tasks = new Map<string, CaseCount[]>()
  for (const count of counts) tasks.set(count.task, [...(tasks.get(count.task) ?? []), count])
  return [...tasks]
}

/** Counts per workflow and status; the status as its icon after the number (11.12.2026). */
function CasesByTask({ overview }: { overview: Overview }) {
  if (overview.cases.length === 0) return <p className="text-sm text-muted">Noch keine Vorgänge.</p>
  return (
    <ul className="space-y-1 text-sm">
      {byTask(overview.cases).map(([task, counts]) => (
        <li key={task} className="flex flex-wrap items-center gap-x-2.5">
          <span className="font-medium">{taskLabel(task)}</span>
          {counts.map((count) => (
            <span key={count.status} className="inline-flex items-center gap-1 text-muted">
              {count.count}
              <StatusIcon tone={CASE_TONE[count.status]} icon={CASE_ICON[count.status]} label={CASE_STATUS[count.status]} />
            </span>
          ))}
        </li>
      ))}
    </ul>
  )
}

/** $ or €; euro only with a rate on the settings page. The choice is saved for the person. */
function CurrencySwitch({ money }: { money: Money }) {
  const reload = useReloadWork()
  const [saving, setSaving] = useState(false)
  const choose = async (currency: Currency) => {
    setSaving(true)
    try {
      await api.setCurrency(currency)
      await reload()
    } finally {
      setSaving(false)
    }
  }
  const option = (currency: Currency, symbol: string) => (
    <GroupButton
      pressed={money.currency === currency}
      onClick={() => void choose(currency)}
      disabled={saving || (currency === 'EUR' && money.rate === null)}
      title={currency === 'EUR' && money.rate === null ? 'Kein Kurs eingetragen (Seite Einstellungen)' : undefined}
      className="px-2 py-0.5 text-xs"
    >
      {symbol}
    </GroupButton>
  )
  return (
    <ButtonGroup label="Währung">
      {option('USD', '$')}
      {option('EUR', '€')}
    </ButtonGroup>
  )
}

function Costs({ overview, money }: { overview: Overview; money: Money }) {
  const costs = overview.costs
  if (costs === null) return <p className="text-sm text-muted">Nur für die Leitung.</p>
  const estimated = costs.estimated_usd === null ? null : Number(costs.estimated_usd)
  const limit = costs.limit_usd === null ? null : Number(costs.limit_usd)
  const share = estimated !== null && limit !== null && limit > 0 ? Math.min(100, (estimated / limit) * 100) : null
  return (
    <>
      <div className="flex items-start justify-between gap-2">
        <div className="text-3xl font-semibold">
          {costs.estimated_usd === null ? 'nicht schätzbar' : money.format(costs.estimated_usd)}
        </div>
        <CurrencySwitch money={money} />
      </div>
      {share !== null && (
        <div aria-hidden="true" className="mt-2 h-1.5 rounded bg-raised">
          <div className="h-1.5 rounded bg-ink" style={{ width: `${String(share)}%` }} />
        </div>
      )}
      {/* One short line, so the tile fits three rows without a scroll bar. */}
      <p className="mt-2 text-xs text-muted">
        Grenze {costs.limit_usd === null ? 'keine' : money.format(costs.limit_usd)} · {MODE[costs.mode]}
        {money.currency === 'EUR' && money.rate !== null && (
          <> · Kurs {money.rate.toLocaleString('de-DE')} € je $</>
        )}
      </p>
    </>
  )
}

function Waiting() {
  const approvals = useApprovals('open')
  const items = approvals.data?.slice(0, 5) ?? []
  if (approvals.data !== undefined && items.length === 0) return <p className="text-sm text-muted">Nichts wartet.</p>
  return (
    <ul className="divide-y divide-line text-sm">
      {items.map((approval) => (
        <li key={approval.id} className="flex items-center gap-2 py-2">
          <StatusIcon tone="warn" icon={Clock} label="wartet" />
          <Link className="min-w-0 flex-1 truncate" to={`/freigaben/${approval.id}`}>
            <PlainText text={actionSummary(approval)} />
          </Link>
          <span className="text-xs text-muted">{formatTime(approval.created_at)}</span>
        </li>
      ))}
    </ul>
  )
}

function Recent() {
  const cases = useCases()
  const items = cases.data?.slice(0, 5) ?? []
  if (cases.data !== undefined && items.length === 0) return <p className="text-sm text-muted">Noch keine Vorgänge.</p>
  return (
    <ul className="divide-y divide-line text-sm">
      {items.map((item) => (
        <li key={item.id} className="flex items-center gap-2 py-2">
          <StatusIcon tone={CASE_TONE[item.status]} icon={CASE_ICON[item.status]} label={CASE_STATUS[item.status]} />
          <Link className="min-w-0 flex-1 truncate" to={`/vorgaenge/${item.id}`}>
            <PlainText text={item.title} />
          </Link>
        </li>
      ))}
    </ul>
  )
}

interface Series {
  label: string
  color: string
  value: (day: DayHistory) => number
}

const CHARTS: Record<string, Series[]> = {
  cases_chart: [
    { label: 'Neu', color: '#93c5fd', value: (d) => d.cases_created },
    { label: 'Abgeschlossen', color: '#4ade80', value: (d) => d.cases_completed },
  ],
  approvals_chart: [
    { label: 'Freigegeben', color: '#4ade80', value: (d) => d.approved },
    { label: 'Abgelehnt', color: '#f87171', value: (d) => d.rejected },
    { label: 'Abgelaufen oder zurückgezogen', color: '#a1a1aa', value: (d) => d.lapsed },
  ],
  errors_chart: [{ label: 'Fehler', color: '#f87171', value: (d) => d.errors }],
}

/** "2026-12-06" becomes "06.12". */
function dayLabel(day: string): string {
  return day.slice(5).split('-').reverse().join('.')
}

function Chart({ id, money }: { id: string; money: Money }) {
  const [days, setDays] = useState(7)
  const history = useDashboardHistory(days)
  // The costs in the chosen currency (11.12.2026).
  const costs: Series[] = [
    { label: money.currency, color: '#ececee', value: (d) => money.amount(Number(d.costs_usd ?? 0)) },
  ]
  const series = id === 'costs_chart' ? costs : (CHARTS[id] ?? [])
  const rows = history.data ?? []
  const data = {
    labels: rows.map((row) => dayLabel(row.day)),
    datasets: series.map((s) => ({ label: s.label, data: rows.map(s.value), backgroundColor: s.color })),
  }
  const choice = (value: number) => (
    <GroupButton pressed={days === value} onClick={() => setDays(value)} className="px-2.5 py-1 text-xs">
      {value} Tage
    </GroupButton>
  )
  return (
    <div className="flex h-full flex-col gap-2">
      <ButtonGroup label="Zeitraum">
        {choice(7)}
        {choice(30)}
      </ButtonGroup>
      <div className="min-h-0 flex-1">
        <Bar
          data={data}
          options={{ maintainAspectRatio: false, plugins: { legend: { display: series.length > 1 } } }}
          aria-label={`${TILE_TITLE[id] ?? id}, ${String(days)} Tage`}
          role="img"
        />
      </div>
    </div>
  )
}

const ACTION = SMALL_ACTION

function Actions() {
  const user = useSession().data?.user
  return (
    <div className="flex flex-wrap gap-2">
      <Link className={ACTION} to="/chat" aria-label="Neuer Chat">
        <MessageSquarePlus size={16} />
        Chat
      </Link>
      {user?.areas.includes('finance') === true && (
        <Link className={ACTION} to="/rechnungen">
          <Upload size={16} />
          Rechnung hochladen
        </Link>
      )}
    </div>
  )
}

/** The content of one tile; counts come from the overview, the rest loads itself. */
export function TileContent({ id, overview }: { id: string; overview: Overview | undefined }) {
  // Costs in the currency the person chose; the rate comes with the overview (management only).
  const chosen = useDashboardLayout().data?.currency ?? 'USD'
  const money = moneyOf(chosen, overview?.costs)
  if (id.endsWith('_chart')) return <Chart id={id} money={money} />
  if (id === 'waiting') return <Waiting />
  if (id === 'recent') return <Recent />
  if (id === 'actions') return <Actions />
  if (id === 'model_usage') return <ModelUsageTile money={money} />
  if (id === 'system_health') return <SystemHealthTile />
  if (id === 'approval_balance') return <ApprovalBalanceTile />
  if (id === 'task_costs') return <TaskCostsTile money={money} />
  if (overview === undefined) return <p className="text-sm text-muted">Lade …</p>
  if (id === 'open_approvals') return <OpenApprovals overview={overview} />
  if (id === 'errors') return <Errors overview={overview} />
  if (id === 'case_status') return <CasesByTask overview={overview} />
  if (id === 'costs') return <Costs overview={overview} money={money} />
  return null
}
