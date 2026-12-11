import { Link, useParams } from 'react-router'
import type { CaseEvent } from '../api/client'
import { Alert } from '../components/ui'
import { actionSummary } from '../work/actions'
import { Field, Panel, PlainText, TestDataNote } from '../work/components'
import { MarkdownText } from '../work/markdown'
import { InvoicePanel } from '../work/invoice'
import { APPROVAL_STATUS, CASE_STATUS, codeText, eventLabel, formatCost, formatTime } from '../work/labels'
import { costSummary } from '../work/costs'
import { documentPath } from '../work/knowledge'
import { useCase } from '../work/queries'

const ACTOR = { user: 'Mensch', agent: 'KI-Agent', system: 'System' } as const

function details(event: CaseEvent): string[] {
  const result: string[] = []
  if (event.tool !== null) result.push(`Tool ${event.tool}`)
  if (event.model !== null) result.push(`Modell ${event.model}`)
  const code = event.code === null ? null : codeText(event.code)
  if (code !== null) result.push(code)
  if (event.duration_ms !== null) result.push(`${event.duration_ms} ms`)
  if (event.kind === 'model.called') {
    result.push(`Tokens ${event.input_tokens ?? 'unbekannt'} / ${event.output_tokens ?? 'unbekannt'}`)
    result.push(event.cost_usd === null ? 'Kosten unbekannt' : `geschätzt ${formatCost(Number(event.cost_usd))}`)
  }
  return result
}

export function CasePage() {
  const { id = '' } = useParams()
  const query = useCase(id)
  if (query.isPending) return <p className="p-6 text-muted">Lade …</p>
  if (query.data === undefined) {
    return (
      <Panel title="Vorgang">
        <Alert>{query.error?.message ?? 'Der Vorgang konnte nicht geladen werden.'}</Alert>
      </Panel>
    )
  }
  const item = query.data

  return (
    <>
      <Panel title="Vorgang">
        {query.error !== null && <Alert>Nicht aktuell: {query.error.message}</Alert>}
        <TestDataNote model={item.model} />
        <dl>
          <Field label="Status">
            {CASE_STATUS[item.status]}
            {item.code !== null && codeText(item.code) !== null && ` (${codeText(item.code) ?? ''})`}
          </Field>
          <Field label="Angefragt von">
            {item.requested_by}, {formatTime(item.created_at)}
          </Field>
          <Field label="Anfrage">
            <PlainText text={item.request_text} />
          </Field>
          {item.answer_text !== null && (
            <Field label="Antwort der KI">
              {/* Formatted like in the chat (decision 0035); the request stays plain text. */}
              <MarkdownText text={item.answer_text} />
            </Field>
          )}
          {item.answer_text !== null && (
            <Field label="Quellen">
              {item.answer_sources.length === 0 ? (
                'Keine Quelle genannt. Die Antwort stützt sich nicht auf die Wissensdatenbank.'
              ) : (
                <ul>
                  {item.answer_sources.map((source) => (
                    <li key={source.label}>
                      [<PlainText text={source.label} />]{' '}
                      <Link className="underline" to={documentPath(source.source, source.external_id)}>
                        <PlainText text={source.heading} /> (<PlainText text={source.external_id} />)
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </Field>
          )}
        </dl>
        {item.approvals.map((approval) => (
          <p key={approval.id} className="mt-3 text-sm">
            <Link className="underline" to={`/freigaben/${approval.id}`}>
              Freigabe: <PlainText text={actionSummary(approval)} />
            </Link>{' '}
            · {APPROVAL_STATUS[approval.status]}
          </p>
        ))}
      </Panel>
      <InvoicePanel caseId={item.id} enabled={item.task === 'invoice'} />
      <Panel title="Verlauf">
        {costSummary(item.events) !== null && (
          <p className="mb-3 text-sm text-ink">Summe: {costSummary(item.events)}</p>
        )}
        <ol className="space-y-3 border-l-2 border-line pl-4">
          {item.events.map((event) => (
            <li key={event.id}>
              <p className="text-sm font-medium text-ink">{eventLabel(event.kind)}</p>
              <p className="text-xs text-muted">
                {formatTime(event.created_at)} · {event.actor_name ?? ACTOR[event.actor]}
              </p>
              {details(event).length > 0 && (
                <p className="text-xs break-words text-muted">{details(event).join(' · ')}</p>
              )}
            </li>
          ))}
        </ol>
      </Panel>
    </>
  )
}
