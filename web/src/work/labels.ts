import {
  CircleCheck,
  CircleQuestionMark,
  CircleSlash,
  CircleX,
  Clock,
  Hourglass,
  LoaderCircle,
  TimerOff,
  Undo2,
  UserRoundArrowLeft,
  type LucideIcon,
} from 'lucide-react'
import type { ActionName, Approval, CaseStatus, Outcome, TicketArgs, TicketStatus } from '../api/client'

export const CASE_STATUS: Record<CaseStatus, string> = {
  new: 'In Arbeit',
  waiting: 'Wartet auf Freigabe oder Ausführung',
  unclear: 'Ergebnis unklar, bitte klären',
  completed: 'Abgeschlossen',
  needs_human: 'An einen Menschen übergeben',
}

/** The colour of a case's badge (decision 0051): waiting and handed over need a person. */
export const CASE_TONE: Record<CaseStatus, 'ok' | 'warn' | 'err' | 'info'> = {
  new: 'info',
  waiting: 'warn',
  unclear: 'err',
  completed: 'ok',
  needs_human: 'warn',
}

export const APPROVAL_STATUS: Record<Approval['status'], string> = {
  pending: 'Wartet auf Entscheidung',
  approved: 'Freigegeben',
  rejected: 'Abgelehnt',
  expired: 'Abgelaufen',
  cancelled: 'Zurückgezogen',
}

export const OUTCOME: Record<Outcome, string> = {
  executed: 'Ausgeführt',
  not_executed: 'Sicher nicht ausgeführt',
  unknown: 'Unklar',
}

/** States as icons in lists and tiles (decision 0051); the text stays their name and tooltip. */
export const CASE_ICON: Record<CaseStatus, LucideIcon> = {
  new: LoaderCircle,
  waiting: Clock,
  unclear: CircleQuestionMark,
  completed: CircleCheck,
  needs_human: UserRoundArrowLeft,
}

export const APPROVAL_ICON: Record<Approval['status'], LucideIcon> = {
  pending: Clock,
  approved: Hourglass,
  rejected: CircleX,
  expired: TimerOff,
  cancelled: Undo2,
}

export const OUTCOME_ICON: Record<Outcome, LucideIcon> = {
  executed: CircleCheck,
  not_executed: CircleSlash,
  unknown: CircleQuestionMark,
}

export const FIELD: Record<keyof TicketArgs, string> = {
  subject: 'Betreff',
  description: 'Beschreibung',
  category: 'Kategorie',
  urgency: 'Dringlichkeit',
  contact_id: 'Kontakt',
}

export const URGENCY: Record<TicketArgs['urgency'], string> = {
  low: 'niedrig',
  normal: 'normal',
  high: 'hoch',
}

export const ACTION_TITLE: Record<ActionName, string> = {
  create_ticket: 'Ticket anlegen',
  comment_ticket: 'Ticket kommentieren',
  set_ticket_status: 'Status ändern',
  assign_ticket: 'Ticket zuweisen',
  book_invoice: 'Rechnung buchen',
  draft_query: 'Rückfrage als Entwurf anlegen',
  send_mail: 'Mail senden',
}

export const TICKET_STATUS: Record<TicketStatus, string> = {
  open: 'offen',
  in_progress: 'in Bearbeitung',
  closed: 'erledigt',
}

/** For an unclear outcome: what to check, and the two possible findings. */
export const ACTION_DONE: Record<ActionName, { check: string; done: string; notDone: string }> = {
  create_ticket: {
    check: 'ob das Ticket angelegt wurde',
    done: 'Das Ticket wurde angelegt',
    notDone: 'Das Ticket wurde nicht angelegt',
  },
  comment_ticket: {
    check: 'ob der Kommentar gespeichert wurde',
    done: 'Der Kommentar wurde gespeichert',
    notDone: 'Der Kommentar wurde nicht gespeichert',
  },
  set_ticket_status: {
    check: 'ob der Status geändert wurde',
    done: 'Der Status wurde geändert',
    notDone: 'Der Status wurde nicht geändert',
  },
  assign_ticket: {
    check: 'ob das Ticket zugewiesen wurde',
    done: 'Das Ticket wurde zugewiesen',
    notDone: 'Das Ticket wurde nicht zugewiesen',
  },
  book_invoice: {
    check: 'ob die Rechnung gebucht und der Beleg abgelegt wurde',
    done: 'Die Rechnung wurde gebucht',
    notDone: 'Die Rechnung wurde nicht gebucht',
  },
  draft_query: {
    check: 'ob der Entwurf im Postfach angelegt wurde',
    done: 'Der Entwurf wurde angelegt',
    notDone: 'Der Entwurf wurde nicht angelegt',
  },
  send_mail: {
    check: 'ob die Mail im Ordner „Gesendet“ des Postfachs liegt',
    done: 'Die Mail wurde gesendet',
    notDone: 'Die Mail wurde nicht gesendet',
  },
}

/** What the external ID of an executed action is called. */
export const EXTERNAL_ID: Record<ActionName, string> = {
  create_ticket: 'Ticketnummer',
  comment_ticket: 'Ticketnummer',
  set_ticket_status: 'Ticketnummer',
  assign_ticket: 'Ticketnummer',
  book_invoice: 'Belegnummer in der Buchhaltung',
  draft_query: 'Nummer des Entwurfs im Postfach',
  send_mail: 'Nummer der Mail im Postfach',
}

/** Where the values of an invoice come from; a model's values are unchecked. */
export const FIELDS_SOURCE: Record<string, string> = {
  xml: 'aus dem XML (XRechnung)',
  zugferd: 'aus dem eingebetteten XML (ZUGFeRD)',
  model: 'von der KI gelesen, ungeprüft',
}

const EVENT: Record<string, string> = {
  'case.created': 'Anfrage gestellt',
  'case.waiting': 'Wartet auf Freigabe',
  'case.unclear': 'Ergebnis unklar',
  'case.completed': 'Vorgang abgeschlossen',
  'case.handed_over': 'An einen Menschen übergeben',
  'case.deleted': 'Inhalte gelöscht',
  'model.called': 'Modellaufruf',
  'tool.called': 'Daten gelesen',
  'approval.requested': 'Freigabe angefragt',
  'approval.decided': 'Entscheidung',
  'approval.expired': 'Anfrage abgelaufen',
  'approval.cancelled': 'Anfrage zurückgezogen',
  'execution.started': 'Ausführung gestartet',
  'execution.blocked': 'Ausführung gesperrt',
  'execution.executed': 'Aktion ausgeführt',
  'execution.not_executed': 'Aktion sicher nicht ausgeführt',
  'execution.unknown': 'Ergebnis der Aktion unklar',
  'execution.resolved': 'Ergebnis von einem Menschen geklärt',
  'execution.late_result': 'Spätes Ergebnis, weicht vielleicht von der Klärung ab',
}

/** Unknown kinds are shown with their technical name, so no event is missing. */
export function eventLabel(kind: string): string {
  return EVENT[kind] ?? kind
}

const DATE_TIME = new Intl.DateTimeFormat('de-DE', { dateStyle: 'medium', timeStyle: 'medium' })

export function formatTime(value: string): string {
  return DATE_TIME.format(new Date(value))
}

/** The workflows of phase 1 as the overview names them. */
const TASK: Record<string, string> = {
  support: 'Testanfragen',
  triage: 'Ticket-Triage (Chat, Slack)',
  invoice: 'Eingangsrechnungen',
  phone: 'Telefon',
  mail: 'Mail-Antworten',
}

export function taskLabel(task: string): string {
  return TASK[task] ?? task
}

const PIPELINE_CODE: Record<string, string> = {
  ok: 'erfolgreich',
  not_found: 'erfolgreich, Objekt nicht gefunden',
  invalid_request: 'Anfrage abgelehnt',
  pipeline_error: 'Fehler der Pipeline',
  not_executed: 'Schreiben sicher nicht ausgeführt',
  outcome_unknown: 'Ergebnis des Schreibens unklar',
}

export function pipelineCode(code: string): string {
  return PIPELINE_CODE[code] ?? code
}

const SYNC_CODE: Record<string, string> = {
  source_error: 'Quelle nicht lesbar',
  fetch_failed: 'Einzelne Dokumente nicht lesbar',
}

export function syncCode(code: string | null): string {
  return code === null ? 'erfolgreich' : (SYNC_CODE[code] ?? code)
}

const USD = new Intl.NumberFormat('de-DE', { style: 'currency', currency: 'USD', maximumFractionDigits: 4 })

export function formatUsd(value: string): string {
  return USD.format(Number(value))
}

const SMALL_USD = new Intl.NumberFormat('de-DE', { style: 'currency', currency: 'USD', maximumSignificantDigits: 2 })
const CENTS_USD = new Intl.NumberFormat('de-DE', { style: 'currency', currency: 'USD', minimumFractionDigits: 2 })

/** Costs of model calls: small amounts with two significant digits, so 0,000044 $ is not 0,00 $. */
export function formatCost(usd: number): string {
  return usd > 0 && usd < 0.01 ? SMALL_USD.format(usd) : CENTS_USD.format(usd)
}

const ONE_DECIMAL = new Intl.NumberFormat('de-DE', { maximumFractionDigits: 1 })

/** A duration as people say it: "12 min", "3,5 h" or "2,1 Tage". */
export function formatMinutes(minutes: number): string {
  if (minutes < 60) return `${String(Math.max(1, Math.round(minutes)))} min`
  if (minutes < 48 * 60) return `${ONE_DECIMAL.format(minutes / 60)} h`
  return `${ONE_DECIMAL.format(minutes / (24 * 60))} Tage`
}

/** Codes of cases and their history in words; an unknown code stays as it is, so nothing is lost. */
const CODE: Record<string, string> = {
  answered: 'beantwortet',
  executed: 'ausgeführt',
  approved: 'freigegeben',
  rejected: 'abgelehnt',
  lapsed: 'abgelaufen',
  proposal: 'Vorschlag',
  model_authentication: 'Anmeldung beim Modell abgelehnt',
  model_not_found: 'Modell nicht gefunden',
  model_rate_limit: 'Kontingent des Modells erschöpft',
  model_not_reachable: 'Modell nicht erreichbar',
  model_api_error: 'Fehler beim Modell',
  model_not_available: 'Modell nicht verfügbar',
  limit_reached: 'Grenze des Laufs erreicht',
  daily_limit_reached: 'Tagesgrenze der Kosten erreicht',
  mail_unreadable: 'Mail nicht lesbar',
  contact_blocked: 'Absender gesperrt',
  not_allowed: 'für diesen Absender nicht erlaubt',
  unexpected_model_behavior: 'Unerwartete Antwort des Modells',
  write_tool_called: 'Schreibendes Tool aufgerufen',
  not_found: 'nicht gefunden',
  not_available: 'System nicht erreichbar',
  invalid_request: 'Anfrage abgelehnt',
  timeout: 'Zeitüberschreitung',
  ...ACTION_TITLE,
}

/** Codes that only repeat what the event already says. */
const SILENT_CODES = new Set(['ok', 'approval_requested'])

export function codeText(code: string): string | null {
  if (SILENT_CODES.has(code)) return null
  return CODE[code] ?? `Code ${code}`
}
