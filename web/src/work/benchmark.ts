import type { BenchmarkRun, TestSet } from '../api/client'

export const TEST_SETS: { id: TestSet; label: string; task: string }[] = [
  { id: 'wissen', label: 'Wissensfragen', task: 'Ticket-Triage im Chat' },
  { id: 'werkzeuge', label: 'Tool-Aufgaben', task: 'Ticket-Triage im Chat' },
  { id: 'rechnungen', label: 'Rechnungen', task: 'Eingangsrechnungen' },
  { id: 'telefon', label: 'Telefon', task: 'nur Text' },
]

export const RUN_STATUS: Record<BenchmarkRun['status'], string> = {
  running: 'läuft',
  completed: 'abgeschlossen',
  cost_limit: 'an der Kostengrenze beendet',
  failed: 'fehlgeschlagen',
}

/** The fixed answers of the scripted test model check the plumbing; they are no model to compare. */
const TEST_MODEL = 'scripted'

/**
 * The newest complete run of each model in a test set. Running and failed runs, runs that stopped
 * at their cost limit with only part of the cases, and the scripted test model are not compared.
 */
export function latestPerModel(runs: BenchmarkRun[], testSet: TestSet): BenchmarkRun[] {
  const latest = new Map<string, BenchmarkRun>()
  for (const run of runs) {
    if (run.test_set !== testSet || run.status !== 'completed' || run.model === TEST_MODEL) continue
    const known = latest.get(run.model)
    if (known === undefined || run.started_at > known.started_at) latest.set(run.model, run)
  }
  return [...latest.values()].sort((a, b) => a.model.localeCompare(b.model))
}

/**
 * The runs as a ranking by one figure, the best first (11.12.2026): the highest quality, the lowest
 * cost. Runs without the figure come last.
 */
export function ranked(
  runs: BenchmarkRun[],
  value: (run: BenchmarkRun) => number | null,
  best: 'high' | 'low',
): { run: BenchmarkRun; value: number | null }[] {
  const rows = runs.map((run) => ({ run, value: value(run) }))
  return rows.sort((a, b) => {
    if (a.value === null || b.value === null) return a.value === null ? (b.value === null ? 0 : 1) : -1
    return best === 'high' ? b.value - a.value : a.value - b.value
  })
}

/** The table of a test set in the order of the quality chart. */
export function byQuality(runs: BenchmarkRun[]): BenchmarkRun[] {
  return ranked(runs, (run) => (run.quality_pct === null ? null : Number(run.quality_pct)), 'high').map(
    (row) => row.run,
  )
}

export function figure(value: string | number | null, unit = ''): string {
  return value === null ? '–' : `${String(value)}${unit}`
}
