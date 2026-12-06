import { useState } from 'react'
import { Link } from 'react-router'
import type { Approval } from '../api/client'
import { Alert } from '../components/ui'
import { actionSummary } from '../work/actions'
import { Panel, PlainText } from '../work/components'
import { ACTION_TITLE, APPROVAL_STATUS, formatTime, OUTCOME } from '../work/labels'
import { useApprovals } from '../work/queries'

function state(approval: Approval): string {
  const execution = approval.execution
  if (execution === null) {
    return approval.status === 'approved' ? 'Freigegeben, wartet auf Ausführung' : APPROVAL_STATUS[approval.status]
  }
  if (execution.resolution !== null) return `${OUTCOME[execution.resolution]} (geklärt)`
  return execution.outcome === null ? 'Wird ausgeführt' : OUTCOME[execution.outcome]
}

export function ApprovalsPage() {
  const [scope, setScope] = useState<'open' | 'all'>('open')
  const approvals = useApprovals(scope)

  return (
    <Panel title="Freigaben">
      <label className="mb-3 flex items-center gap-2 text-sm text-ink">
        <input
          type="checkbox"
          checked={scope === 'all'}
          onChange={(event) => setScope(event.target.checked ? 'all' : 'open')}
        />
        Auch erledigte anzeigen
      </label>
      {approvals.error !== null && <Alert>{approvals.error.message}</Alert>}
      {approvals.isPending && <p className="text-sm text-muted">Lade …</p>}
      {approvals.data?.length === 0 && <p className="text-sm text-muted">Keine Freigaben vorhanden.</p>}
      <ul className="divide-y divide-line">
        {approvals.data?.map((approval) => (
          <li key={approval.id} className="py-3">
            <Link className="font-medium text-ink underline" to={`/freigaben/${approval.id}`}>
              <PlainText text={actionSummary(approval)} />
            </Link>
            <p className="text-sm text-ink">
              {ACTION_TITLE[approval.action]} in {approval.system} · {state(approval)}
            </p>
            <p className="text-xs text-muted">
              Vorgeschlagen am {formatTime(approval.created_at)}, angefragt von {approval.requested_by}
            </p>
          </li>
        ))}
      </ul>
    </Panel>
  )
}
