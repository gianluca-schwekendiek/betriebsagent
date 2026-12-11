import type { CaseEvent } from '../api/client'
import { formatCost } from './labels'

/** Sum of the model calls of a case; unknown costs are named, not counted as zero. */
export function costSummary(events: CaseEvent[]): string | null {
  const calls = events.filter((event) => event.kind === 'model.called')
  if (calls.length === 0) return null
  const priced = calls.filter((event) => event.cost_usd !== null)
  const usd = priced.reduce((sum, event) => sum + Number(event.cost_usd), 0)
  const tokens = calls.reduce((sum, event) => sum + (event.input_tokens ?? 0) + (event.output_tokens ?? 0), 0)
  const ms = calls.reduce((sum, event) => sum + (event.duration_ms ?? 0), 0)
  const unknown = calls.length - priced.length
  const parts = [
    `${String(calls.length)} Modellaufrufe`,
    `geschätzt ${formatCost(usd)}`,
    `${String(tokens)} Tokens`,
    `${String(ms)} ms`,
  ]
  if (unknown > 0) parts.push(`${String(unknown)} ohne Kostenangabe`)
  return parts.join(' · ')
}
