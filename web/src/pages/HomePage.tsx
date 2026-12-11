import { useMutation } from '@tanstack/react-query'
import { Check, ChevronLeft, ChevronRight, EyeOff, GripVertical, PenLine, Plus, RotateCcw, Scaling } from 'lucide-react'
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import ReactGridLayout, { verticalCompactor, type Layout } from 'react-grid-layout'
import 'react-grid-layout/css/styles.css'
import 'react-resizable/css/styles.css'
import { api, type DashboardLayout, type DashboardTile, type Overview, type SessionUser } from '../api/client'
import { useSession } from '../auth/session'
import { Alert } from '../components/ui'
import { useDashboardLayout, useOverview, useReloadWork } from '../work/queries'
import { FIELD_LOOK, QUIET_BUTTON } from '../work/styles'
import { TILE_TITLE } from '../work/tileNames'
import { TileContent } from '../work/tiles'

const COLUMNS = 12
const ROW_HEIGHT = 40
// Below this width the tiles stand one below the other and cannot be dragged (decision 0051).
const GRID_MIN_WIDTH = 760
const WIDTHS = [3, 6, 12]
const ROLES: Record<string, string> = { employee: 'Mitarbeiter', accounting: 'Buchhaltung', management: 'Leitung' }
const AREAS: Record<string, string> = { support: 'Support', finance: 'Finanzen' }
const BUTTON = `${QUIET_BUTTON} px-3 py-1.5 text-sm`

/** The width of an element; 0 where the browser cannot measure (tests). */
function useWidth(): [(element: HTMLDivElement | null) => void, number] {
  const [width, setWidth] = useState(0)
  const observer = useRef<ResizeObserver | null>(null)
  const ref = useCallback((element: HTMLDivElement | null) => {
    observer.current?.disconnect()
    if (element === null) return
    setWidth(element.clientWidth)
    if (typeof ResizeObserver === 'undefined') return
    observer.current = new ResizeObserver(([entry]) => setWidth(entry?.contentRect.width ?? 0))
    observer.current.observe(element)
  }, [])
  useEffect(() => () => observer.current?.disconnect(), [])
  return [ref, width]
}

function byPosition(tiles: DashboardTile[]): DashboardTile[] {
  return [...tiles].sort((a, b) => a.y - b.y || a.x - b.x)
}

/** A free place at the bottom for a tile that comes back. */
function added(tiles: DashboardTile[], id: string): DashboardTile[] {
  const bottom = tiles.reduce((max, tile) => Math.max(max, tile.y + tile.h), 0)
  const chart = id.endsWith('_chart')
  // Lists of the tiles from 11.12.2026 need half a row and five rows.
  const list = ['model_usage', 'system_health', 'task_costs'].includes(id)
  const size = chart ? { w: 6, h: 6 } : list ? { w: 6, h: 5 } : { w: 3, h: id === 'approval_balance' ? 4 : 3 }
  return [...tiles, { id, x: 0, y: bottom, ...size }]
}

/** Swaps a tile with its neighbour in reading order, for keyboard and screen readers. */
function moved(tiles: DashboardTile[], id: string, step: number): DashboardTile[] {
  const order = byPosition(tiles)
  const index = order.findIndex((tile) => tile.id === id)
  const current = order[index]
  const other = order[index + step]
  if (current === undefined || other === undefined) return tiles
  return tiles.map((tile) => {
    if (tile.id === current.id) return { ...tile, x: other.x, y: other.y }
    if (tile.id === other.id) return { ...tile, x: current.x, y: current.y }
    return tile
  })
}

/** The next of three widths: a quarter, half or the whole row. */
function resized(tiles: DashboardTile[], id: string): DashboardTile[] {
  return tiles.map((tile) => {
    if (tile.id !== id) return tile
    const w = WIDTHS[(WIDTHS.indexOf(tile.w) + 1) % WIDTHS.length] ?? 3
    return { ...tile, w, x: Math.min(tile.x, COLUMNS - w) }
  })
}

function IconButton(props: { label: string; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      aria-label={props.label}
      title={props.label}
      onClick={props.onClick}
      className="flex size-7 items-center justify-center rounded-md text-muted hover:bg-field hover:text-ink"
    >
      {props.children}
    </button>
  )
}

/** Management sets the start layout and the tiles each role may add (decision 0051). */
function RoleDefaults({ tiles }: { tiles: DashboardTile[] }) {
  const [role, setRole] = useState('employee')
  const [allowed, setAllowed] = useState<string[] | null>(null)
  const [saved, setSaved] = useState('')
  const load = useMutation({
    mutationFn: (name: string) => api.roleDefault(name),
    onSuccess: (value) => setAllowed(value.allowed),
  })
  const save = useMutation({
    mutationFn: () => {
      const permitted = allowed ?? []
      return api.saveRoleDefault(
        role,
        tiles.filter((tile) => permitted.includes(tile.id)),
        permitted,
      )
    },
    onSuccess: () => setSaved('Gespeichert. Wer in dieser Rolle nichts selbst angeordnet hat, sieht das jetzt.'),
  })
  const { mutate } = load
  useEffect(() => mutate(role), [mutate, role])
  const toggle = (id: string) =>
    setAllowed((current) => (current?.includes(id) === true ? current.filter((x) => x !== id) : [...(current ?? []), id]))
  // Cost tiles stay with management whatever is ticked here; the server refuses them for others.
  const offered = Object.keys(TILE_TITLE).filter((id) => role === 'management' || !id.startsWith('costs'))
  return (
    <section aria-label="Standard für eine Rolle" className="min-w-0 flex-1 basis-80">
      <h2 className="mb-2 text-sm font-semibold">Nur für die Leitung</h2>
      <label className="block text-sm text-muted">
        Rolle
        <select
          className={`mt-1 block px-3 py-1.5 ${FIELD_LOOK}`}
          value={role}
          onChange={(event) => {
            setSaved('')
            setRole(event.target.value)
          }}
        >
          {Object.entries(ROLES).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </label>
      <fieldset className="mt-3">
        <legend className="text-sm text-muted">Diese Kacheln darf die Rolle hinzufügen:</legend>
        <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-sm">
          {offered.map((id) => (
            <label key={id} className="flex items-center gap-1.5">
              <input type="checkbox" checked={allowed?.includes(id) ?? false} onChange={() => toggle(id)} />
              {TILE_TITLE[id]}
            </label>
          ))}
        </div>
      </fieldset>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <button type="button" disabled={allowed === null || save.isPending} onClick={() => save.mutate()} className={BUTTON}>
          Diese Anordnung als Standard der Rolle speichern
        </button>
        <span role="status" className="text-sm text-ok">
          {saved}
        </span>
      </div>
      {load.error !== null && <Alert>{load.error.message}</Alert>}
      {save.error !== null && <Alert>{save.error.message}</Alert>}
    </section>
  )
}

function Tile(props: {
  tile: DashboardTile
  editing: boolean
  overview: Overview | undefined
  change: (update: (current: DashboardTile[]) => DashboardTile[]) => void
}) {
  const { tile, editing, change } = props
  const title = TILE_TITLE[tile.id] ?? tile.id
  return (
    <section
      aria-label={title}
      // Without an outline (decision 0051); only while editing a line shows where a tile ends.
      className={`flex h-full flex-col gap-2 overflow-hidden rounded-xl bg-card p-4 ${editing ? 'ring-1 ring-field' : ''}`}
    >
      <div className="flex items-center gap-1.5">
        {editing && (
          <span className="tile-handle cursor-grab text-muted" title="Ziehen zum Verschieben">
            <GripVertical size={16} />
          </span>
        )}
        <h2 className="min-w-0 flex-1 truncate text-[13px] font-medium text-muted">{title}</h2>
        {editing && (
          <>
            <IconButton label={`${title} nach vorn`} onClick={() => change((tiles) => moved(tiles, tile.id, -1))}>
              <ChevronLeft size={14} />
            </IconButton>
            <IconButton label={`${title} nach hinten`} onClick={() => change((tiles) => moved(tiles, tile.id, 1))}>
              <ChevronRight size={14} />
            </IconButton>
            <IconButton label={`Größe von ${title} ändern`} onClick={() => change((tiles) => resized(tiles, tile.id))}>
              <Scaling size={14} />
            </IconButton>
            <IconButton
              label={`${title} ausblenden`}
              onClick={() => change((tiles) => tiles.filter((t) => t.id !== tile.id))}
            >
              <EyeOff size={14} />
            </IconButton>
          </>
        )}
      </div>
      <div className="min-h-0 flex-1 overflow-auto">
        <TileContent id={tile.id} overview={props.overview} />
      </div>
    </section>
  )
}

function Dashboard({ layout, user }: { layout: DashboardLayout; user: SessionUser }) {
  const [editing, setEditing] = useState(false)
  const [tiles, setTiles] = useState<DashboardTile[]>(layout.tiles)
  const [ref, width] = useWidth()
  const overview = useOverview()
  const reload = useReloadWork()
  const save = useMutation({ mutationFn: () => api.saveDashboardLayout(tiles), onSettled: reload })
  const reset = useMutation({
    mutationFn: api.resetDashboardLayout,
    onSuccess: (value) => setTiles(value.tiles),
    onSettled: reload,
  })
  const change = (update: (current: DashboardTile[]) => DashboardTile[]) => setTiles(update)
  const hidden = layout.allowed.filter((id) => !tiles.some((tile) => tile.id === id))
  const grid = width >= GRID_MIN_WIDTH

  const onLayoutChange = (next: Layout) => {
    if (!editing) return
    setTiles(next.map((item) => ({ id: item.i, x: item.x, y: item.y, w: item.w, h: item.h })))
  }

  return (
    <div className="mx-auto mt-6 w-full max-w-6xl">
      <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Willkommen, {user.display_name}</h1>
          <p className="mt-1 text-sm text-muted">
            {user.roles.map((role) => ROLES[role] ?? role).join(', ')} ·{' '}
            {user.areas.map((area) => AREAS[area] ?? area).join(', ')}
          </p>
        </div>
        <div className="flex gap-2">
          {editing && (
            <button type="button" onClick={() => reset.mutate()} disabled={reset.isPending} className={BUTTON}>
              <RotateCcw size={16} />
              Standard wiederherstellen
            </button>
          )}
          <button
            type="button"
            aria-label={editing ? 'Fertig' : 'Anpassen'}
            title={editing ? 'Fertig' : 'Anpassen'}
            aria-pressed={editing}
            onClick={() => {
              if (editing) save.mutate()
              setEditing(!editing)
            }}
            className={editing ? 'flex size-9 items-center justify-center rounded-md bg-ink text-ground' : `${QUIET_BUTTON} size-9`}
          >
            {editing ? <Check size={16} /> : <PenLine size={16} />}
          </button>
        </div>
      </div>
      {overview.error !== null && <Alert>{overview.error.message}</Alert>}
      {save.error !== null && <Alert>{save.error.message}</Alert>}
      {reset.error !== null && <Alert>{reset.error.message}</Alert>}
      {editing && (
        <div className="mb-4 flex flex-wrap gap-6 rounded-xl border border-dashed border-field bg-card p-4">
          <section aria-label="Ausgeblendete Kacheln" className="min-w-0 flex-1 basis-80">
            <h2 className="mb-2 text-sm font-semibold">Ausgeblendete Kacheln</h2>
            <div className="flex flex-wrap gap-2">
              {hidden.length === 0 && <span className="text-sm text-muted">Keine.</span>}
              {hidden.map((id) => (
                <button key={id} type="button" onClick={() => change((current) => added(current, id))} className={BUTTON}>
                  <Plus size={14} />
                  {TILE_TITLE[id] ?? id}
                </button>
              ))}
            </div>
          </section>
          {layout.may_manage && <RoleDefaults tiles={tiles} />}
        </div>
      )}
      <div ref={ref}>
        {grid ? (
          <ReactGridLayout
            width={width}
            layout={tiles.map((tile) => ({ i: tile.id, x: tile.x, y: tile.y, w: tile.w, h: tile.h, minH: 2, maxH: 12 }))}
            // No padding around the grid: the outer tiles end flush with the buttons above them.
            gridConfig={{ cols: COLUMNS, rowHeight: ROW_HEIGHT, margin: [16, 16], containerPadding: [0, 0] }}
            dragConfig={{ enabled: editing, handle: '.tile-handle' }}
            resizeConfig={{ enabled: editing }}
            compactor={verticalCompactor}
            onLayoutChange={onLayoutChange}
          >
            {tiles.map((tile) => (
              <div key={tile.id}>
                <Tile tile={tile} editing={editing} overview={overview.data} change={change} />
              </div>
            ))}
          </ReactGridLayout>
        ) : (
          <div className="flex flex-col gap-4">
            {byPosition(tiles).map((tile) => (
              <div key={tile.id} style={{ minHeight: `${String(tile.h * ROW_HEIGHT)}px` }}>
                <Tile tile={tile} editing={editing} overview={overview.data} change={change} />
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

export function HomePage() {
  const user = useSession().data?.user
  const layout = useDashboardLayout()
  if (layout.data === undefined && layout.error !== null) return <Alert>{layout.error.message}</Alert>
  if (layout.data === undefined || user === undefined || user === null) return <p className="p-6 text-muted">Lade …</p>
  // A new key after the layout changed elsewhere: the page starts again from the stored state.
  return <Dashboard key={JSON.stringify(layout.data)} layout={layout.data} user={user} />
}
