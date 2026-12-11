import { modelParts } from './modelParts'

/** A small neutral badge: colours stay for states (decision 0051). */
function EuBadge() {
  return (
    <span
      title="bleibt in der EU"
      className="shrink-0 rounded-sm bg-raised px-1 text-[10px] leading-4 font-semibold text-muted"
    >
      <span aria-hidden="true">EU</span>
      <span className="sr-only">bleibt in der EU</span>
    </span>
  )
}

/** In one line, cut with "…" (charts), or with `wrap` broken over lines (tables). */
export function ModelName({ id, wrap = false }: { id: string; wrap?: boolean }) {
  const parts = modelParts(id)
  return (
    <span className={`inline-flex min-w-0 items-center gap-x-1.5 ${wrap ? 'flex-wrap' : ''}`} title={id}>
      {parts.eu && <EuBadge />}
      <span className={wrap ? 'break-all' : 'truncate'}>{parts.name}</span>
      {parts.provider !== null && <span className="shrink-0 text-xs text-muted">{parts.provider}</span>}
    </span>
  )
}
