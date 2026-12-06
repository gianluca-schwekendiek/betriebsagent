import { LoaderCircle, Maximize2, Minimize2, type LucideIcon } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import type { Approval } from '../api/client'
import { Alert } from '../components/ui'
import { actionSummary } from '../work/actions'
import { ActionValues, ListCard, Panel, PlainText, StatusIcon, type Tone } from '../work/components'
import { DecisionControls } from '../work/decision'
import { ACTION_TITLE, APPROVAL_ICON, APPROVAL_STATUS, formatTime, OUTCOME, OUTCOME_ICON } from '../work/labels'
import { useApprovals } from '../work/queries'
import { LIST_TITLE } from '../work/styles'

function state(approval: Approval): string {
  const execution = approval.execution
  if (execution === null) {
    return approval.status === 'approved' ? 'Freigegeben, wartet auf Ausführung' : APPROVAL_STATUS[approval.status]
  }
  if (execution.resolution !== null) return `${OUTCOME[execution.resolution]} (geklärt)`
  return execution.outcome === null ? 'Wird ausgeführt' : OUTCOME[execution.outcome]
}

function icon(approval: Approval): LucideIcon {
  const execution = approval.execution
  if (execution === null) return APPROVAL_ICON[approval.status]
  if (execution.resolution !== null) return OUTCOME_ICON[execution.resolution]
  return execution.outcome === null ? LoaderCircle : OUTCOME_ICON[execution.outcome]
}

function tone(approval: Approval): Tone {
  const execution = approval.execution
  if (execution === null) {
    if (approval.status === 'pending') return 'warn'
    return approval.status === 'approved' ? 'info' : 'muted'
  }
  if (execution.resolution !== null) return 'muted'
  if (execution.outcome === null) return 'info'
  return { executed: 'ok', not_executed: 'muted', unknown: 'err' }[execution.outcome] as Tone
}

/** One approval as a card. Deciding needs all values on screen: only an opened card offers it (0026, 0051). */
function ApprovalCard({ approval }: { approval: Approval }) {
  const [open, setOpen] = useState(false)
  const label = open ? 'Zuklappen' : 'Alle Werte zeigen'
  const Icon = open ? Minimize2 : Maximize2
  return (
    <ListCard>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <StatusIcon tone={tone(approval)} icon={icon(approval)} label={state(approval)} />
        <Link className={LIST_TITLE} to={`/freigaben/${approval.id}`}>
          <PlainText text={actionSummary(approval)} />
        </Link>
        <span className="text-xs text-muted">{formatTime(approval.created_at)}</span>
        <button
          type="button"
          className="flex size-8 items-center justify-center rounded-md text-muted hover:bg-field hover:text-ink"
          aria-expanded={open}
          aria-label={label}
          title={label}
          onClick={() => setOpen(!open)}
        >
          <Icon size={16} />
        </button>
      </div>
      <p className="mt-1 text-sm text-muted">
        {ACTION_TITLE[approval.action]} in {approval.system} · angefragt von {approval.requested_by}
      </p>
      {open && (
        <div className="mt-3 border-t border-line pt-3">
          <h3 className="text-sm font-semibold">
            {approval.approved_args === null ? 'Vorgeschlagene Werte' : 'Freigegebene Werte'}
          </h3>
          <ActionValues args={approval.approved_args ?? approval.proposed_args} before={approval.proposed_args} />
          <p className="mt-2 text-sm text-muted">
            Begründung der KI (ungeprüft): <PlainText text={approval.reason} />
          </p>
          {approval.status === 'pending' && approval.can_decide && (
            <DecisionControls approval={approval} small editHref={`/freigaben/${approval.id}`} />
          )}
        </div>
      )}
    </ListCard>
  )
}

export function ApprovalsPage() {
  const [scope, setScope] = useState<'open' | 'all'>('open')
  const approvals = useApprovals(scope)
  const choice = (value: 'open' | 'all', text: string) => (
    <button
      type="button"
      aria-pressed={scope === value}
      onClick={() => setScope(value)}
      className={`rounded-md border px-3 py-1.5 text-sm ${
        scope === value ? 'border-ink bg-ink text-ground' : 'border-line bg-raised text-ink hover:border-field'
      }`}
    >
      {text}
    </button>
  )

  return (
    <Panel title="Freigaben">
      <div role="group" aria-label="Anzeigen" className="mb-4 flex gap-2">
        {choice('open', 'Offen')}
        {choice('all', 'Alle')}
      </div>
      {approvals.error !== null && <Alert>{approvals.error.message}</Alert>}
      {approvals.isPending && <p className="text-sm text-muted">Lade …</p>}
      {approvals.data?.length === 0 && <p className="text-sm text-muted">Keine Freigaben vorhanden.</p>}
      <ul className="space-y-1">
        {approvals.data?.map((approval) => (
          <ApprovalCard key={approval.id} approval={approval} />
        ))}
      </ul>
    </Panel>
  )
}
