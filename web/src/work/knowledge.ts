import type { AccessTags } from '../api/client'

/** Labels of the knowledge page (decision 0047). */
// Each ticket system has its own source (08.12.2026); "tickets" is the mock ticket system.
export const SOURCE_LABEL: Record<string, string> = {
  articles: 'Artikel',
  files: 'Dateien',
  tickets: 'Tickets',
  tickets_jira: 'Tickets (Jira)',
  tickets_zammad: 'Tickets (Zammad)',
  mails: 'Mails',
  mails_gmail: 'Mails (Gmail)',
  mails_imap: 'Mails (IMAP)',
}
export const ROLE_LABEL: Record<string, string> = {
  employee: 'Mitarbeiter',
  accounting: 'Buchhaltung',
  management: 'Leitung',
}
export const AREA_LABEL: Record<string, string> = { support: 'Support', finance: 'Finanzen' }
export const ACTION_LABEL: Record<string, string> = {
  create: 'angelegt',
  edit: 'geändert',
  access: 'Rechte geändert',
  revert: 'zurückgesetzt',
  archive: 'archiviert',
}

export function accessLabel(access: AccessTags): string {
  if (access.public) return 'Öffentlich'
  const roles = access.roles.map((role) => ROLE_LABEL[role] ?? role).join(', ')
  const areas = access.areas.map((area) => AREA_LABEL[area] ?? area).join(', ')
  return `${roles} · ${areas}`
}

/** File IDs contain folders; each part is encoded on its own and the splat route reads them back. */
export function documentPath(source: string, externalId: string): string {
  return `/wissen/${encodeURIComponent(source)}/${externalId.split('/').map(encodeURIComponent).join('/')}`
}
