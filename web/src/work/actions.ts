import type { ActionArgs, ApprovalAction, TicketArgs } from '../api/client'
import { TICKET_STATUS } from './labels'

/** Label and shown value of every field of an action other than creating a ticket. */
export function changeRows(args: Exclude<ActionArgs, TicketArgs>): [string, string][] {
  if ('text' in args) {
    return [
      ['Ticket', args.ticket_id],
      ['Kommentar', args.text],
    ]
  }
  if ('status' in args) {
    return [
      ['Ticket', args.ticket_id],
      ['Neuer Status', TICKET_STATUS[args.status]],
    ]
  }
  return [
    ['Ticket', args.ticket_id],
    ['Zuständig', `${args.assignee_name} (${args.assignee_id})`],
  ]
}

/** One line about the action, for lists. */
export function actionSummary(approval: ApprovalAction): string {
  const args = approval.proposed_args
  if ('subject' in args) return args.subject
  return changeRows(args)
    .map(([label, shown]) => `${label}: ${shown}`)
    .join(' · ')
}
