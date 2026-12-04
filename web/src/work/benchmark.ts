import type { BenchmarkRun, TestSet } from '../api/client'

export const TEST_SETS: { id: TestSet; label: string; task: string }[] = [
  { id: 'wissen', label: 'Wissensfragen', task: 'Ticket-Triage im Chat' },
  { id: 'werkzeuge', label: 'Tool-Aufgaben', task: 'Ticket-Triage im Chat' },
  { id: 'rechnungen', label: 'Rechnungen', task: 'Eingangsrechnungen' },
  { id: 'telefon', label: 'Telefon (nur Text)', task: 'Telefon' },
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

export function figure(value: string | number | null, unit = ''): string {
  return value === null ? '–' : `${String(value)}${unit}`
}
