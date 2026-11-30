import type { Approval, CaseStatus, Outcome, TicketArgs } from '../api/client'

export const CASE_STATUS: Record<CaseStatus, string> = {
  new: 'In Arbeit',
  waiting: 'Wartet auf Freigabe oder Ausführung',
  unclear: 'Ergebnis unklar, bitte klären',
  completed: 'Abgeschlossen',
  needs_human: 'An einen Menschen übergeben',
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
