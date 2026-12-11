/** Fields like the search on the knowledge page (decision 0051, 08.12.2026): a dark surface without an outline;
 * only keyboard focus shows a faint ring. */
export const FIELD_LOOK =
  'rounded-md bg-raised text-ink placeholder:text-muted focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-muted/50'

/** A field on its own line, for example in settings. */
export const FIELD = `block w-full px-3 py-2 ${FIELD_LOOK}`

/** Form styles shared by the approval page and the chat: a field under its label. */
export const INPUT = `mt-1 ${FIELD}`
export const LABEL = 'block text-sm text-ink'

/** Buttons without an outline that turn light grey on hover: secondary actions such as "Anpassen". */
export const QUIET_BUTTON =
  'inline-flex items-center justify-center gap-2 rounded-md bg-raised text-ink hover:bg-field disabled:opacity-50'

/** A small action like the quick actions of the start page; also "Speichern" in settings. */
export const SMALL_ACTION = `${QUIET_BUTTON} px-3 py-1.5 text-sm`

/** An action in a button group: inverted, white on hover (decision 0051). */
export const GROUP_ACTION = 'bg-raised text-ink hover:bg-ink hover:text-ground'

/** The title of a list entry (decision 0051): a link without underline. */
export const LIST_TITLE = 'min-w-0 flex-1 font-medium text-ink'
