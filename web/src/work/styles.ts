/** Form styles shared by the approval page and the chat. */
export const INPUT = 'mt-1 block w-full rounded-md border border-field bg-raised px-3 py-2 text-ink'
export const LABEL = 'block text-sm text-ink'

/** Buttons without an outline that turn light grey on hover: secondary actions such as "Anpassen". */
export const QUIET_BUTTON =
  'inline-flex items-center justify-center gap-2 rounded-md bg-raised text-ink hover:bg-field disabled:opacity-50'

/** An action in a button group: inverted, white on hover (decision 0051). */
export const GROUP_ACTION = 'bg-raised text-ink hover:bg-ink hover:text-ground'

/** The title of a list entry (decision 0051): a link without underline. */
export const LIST_TITLE = 'min-w-0 flex-1 font-medium text-ink'
