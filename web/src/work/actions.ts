import type {
  ActionArgs,
  ApprovalAction,
  BookInvoiceArgs,
  DraftQueryArgs,
  SendMailArgs,
  TicketArgs,
} from '../api/client'
import { TICKET_STATUS } from './labels'

function bookingRows(args: BookInvoiceArgs): [string, string][] {
  return [
    ['Lieferant', `${args.supplier_name} (${args.supplier_id})`],
    ['Rechnungsnummer', args.invoice_number],
    ['Rechnungsdatum', args.invoice_date],
    ['Fällig am', args.due_date],
    ['Bestellung', args.order_reference ?? '(keine)'],
    ['Netto', `${args.net_total} ${args.currency}`],
    ['Umsatzsteuer', `${args.tax_total} ${args.currency}`],
    ['Brutto', `${args.gross_total} ${args.currency}`],
    ['Sachkonto', `${args.account} ${args.account_name}`],
    ...args.lines.map((line, index): [string, string] => [
      `Position ${index + 1}`,
      `${line.description}: ${line.quantity} × ${line.unit_price} (USt ${line.tax_rate} %)`,
    ]),
    ['Beleg', `${args.file_name} (SHA-256 ${args.file_sha256.slice(0, 12)}…)`],
  ]
}

function queryRows(args: DraftQueryArgs): [string, string][] {
  return [
    ['An', args.recipient],
    ['Betreff', args.subject],
    ['Text', args.text],
  ]
}

function mailRows(args: SendMailArgs): [string, string][] {
  return [
    ['An', args.recipients.join(', ')],
    ['CC', args.cc.length > 0 ? args.cc.join(', ') : '(keine)'],
    ['Antwort auf', args.in_reply_to ?? '(neue Mail)'],
    ['Betreff', args.subject],
    ['Text', args.text],
  ]
}

/** A new ticket: the only action with a subject that is neither about an invoice nor a mail. */
export function isTicket(args: ActionArgs): args is TicketArgs {
  return 'subject' in args && !('invoice_id' in args) && !('recipients' in args)
}

/** Label and shown value of every field of an action other than creating a ticket. */
export function changeRows(args: Exclude<ActionArgs, TicketArgs>): [string, string][] {
  if ('recipients' in args) return mailRows(args)
  if ('invoice_id' in args) return 'account' in args ? bookingRows(args) : queryRows(args)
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
  if ('invoice_number' in args) return `Rechnung ${args.invoice_number}, ${args.supplier_name}`
  if ('subject' in args) return args.subject
  return changeRows(args)
    .map(([label, shown]) => `${label}: ${shown}`)
    .join(' · ')
}
