import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import type { BenchmarkRun, BenchmarkRunDetail } from '../api/client'
import { renderApp } from '../test/app'
import { latestPerModel, ranked } from '../work/benchmark'
import { modelParts } from '../work/modelParts'

// jsdom has no canvas: the chart shows its values as an attribute instead.
vi.mock('react-chartjs-2', () => ({
  Bar: (props: { 'aria-label': string; data: { labels: string[]; datasets: { data: (number | null)[] }[] } }) => (
    <div
      role="img"
      aria-label={props['aria-label']}
      data-labels={props.data.labels.join(',')}
      data-values={JSON.stringify(props.data.datasets[0]?.data)}
    />
  ),
}))

afterEach(() => {
  vi.unstubAllGlobals()
})

const MANAGEMENT = { roles: ['management'], areas: ['support', 'finance'] }

function run(changes: Partial<BenchmarkRun>): BenchmarkRun {
  return {
    id: 'r1',
    test_set: 'wissen',
    model: 'eu.anthropic.claude-sonnet-5-5',
    task: 'triage',
    prompt_version: 'abcdef012345',
    judge_model: 'eu.anthropic.claude-opus-5-5',
    status: 'completed',
    code: null,
    started_at: '2026-12-04T10:00:00Z',
    finished_at: '2026-12-04T10:05:00Z',
    cases_total: 50,
    cases_done: 50,
    max_usd: '3',
    eur_per_usd: '0.9',
    quality_pct: '84.0',
    tool_success_pct: null,
    latency_p50_ms: 2100,
    latency_p95_ms: 5400,
    cost_per_case_eur: '0.004000',
    input_tokens: 250000,
    output_tokens: 9000,
    cost_usd: '0.22',
    judge_cost_usd: '0.11',
    ...changes,
  }
}

const RUNS: BenchmarkRun[] = [
  run({}),
  run({ id: 'r0', started_at: '2026-12-03T10:00:00Z', quality_pct: '10.0' }),
  run({ id: 'r2', model: 'eu.amazon.nova-2-lite-v1:0', quality_pct: '62.0', cost_per_case_eur: '0.000500' }),
  run({ id: 'r3', model: 'eu.anthropic.claude-haiku-4-5-20251001-v1:0', status: 'running', quality_pct: null }),
  run({ id: 'r4', test_set: 'werkzeuge', model: 'scripted', status: 'failed', code: 'RuntimeError' }),
  run({ id: 'r5', test_set: 'werkzeuge', model: 'scripted', status: 'cost_limit', cases_done: 12 }),
  run({ id: 'r6', model: 'scripted', quality_pct: '20.0' }),
]

it('compares only the newest finished run of each model', () => {
  expect(latestPerModel(RUNS, 'wissen').map((r) => r.id)).toEqual(['r2', 'r1'])
  expect(latestPerModel(RUNS, 'werkzeuge')).toEqual([])
})

it('shows the comparison per test set with charts, a table and all runs', async () => {
  renderApp('/benchmark', { 'GET /api/benchmark/runs': () => ({ body: RUNS }) }, MANAGEMENT)
  const knowledge = (await screen.findByRole('heading', { name: /Wissensfragen/ })).closest('section') as HTMLElement
  // Rankings from left to right, the best on top: quality high first, cost low first.
  const quality = within(knowledge).getByRole('figure', { name: 'Qualität in %' })
  const qualityRows = within(quality).getAllByRole('listitem').map((row) => row.textContent)
  expect(qualityRows).toEqual(['EUbleibt in der EUclaude-sonnet-5-5Bedrock84,0 %', 'EUbleibt in der EUnova-2-lite-v1:0Bedrock62,0 %'])
  const cost = within(knowledge).getByRole('figure', { name: 'Kosten je Vorgang in EUR' })
  const costRows = within(cost).getAllByRole('listitem').map((row) => row.textContent)
  expect(costRows[0]).toContain('nova-2-lite-v1:0')
  expect(costRows[0]).toContain('0,0005')
  expect(costRows[1]).toContain('claude-sonnet-5-5')
  // The full ID stays as a tooltip.
  expect(within(quality).getByTitle('eu.amazon.nova-2-lite-v1:0')).toBeInTheDocument()
  expect(within(knowledge).getAllByRole('row')).toHaveLength(3)
  expect(within(knowledge).getAllByRole('row')[1]?.textContent).toContain('claude-sonnet-5-5')
  expect(within(knowledge).getAllByText('2100 ms / 5400 ms')).toHaveLength(2)
  const tools = screen.getByRole('heading', { name: /Tool-Aufgaben/ }).closest('section') as HTMLElement
  expect(within(tools).getByText('Noch kein abgeschlossener Lauf.')).toBeInTheDocument()
  const all = screen.getByRole('heading', { name: 'Alle Läufe' }).closest('section') as HTMLElement
  expect(within(all).getAllByRole('listitem')).toHaveLength(7)
  expect(within(all).getByText(/an der Kostengrenze beendet, 12 von 50 Fällen/)).toBeInTheDocument()
  expect(within(all).getByText(/fehlgeschlagen, 50 von 50 Fällen/)).toBeInTheDocument()
  const nav = screen.getByRole('navigation', { name: 'Hauptnavigation' })
  expect(within(nav).getByRole('link', { name: 'Benchmark' })).toHaveAttribute('href', '/benchmark')
})

it('shows a run with its cases and the answers for the sample by hand', async () => {
  const detail: BenchmarkRunDetail = {
    ...run({}),
    results: [
      {
        case_id: 'W01',
        ok: true,
        score: '1',
        outcome: 'answer',
        code: 'ok',
        detail: 'Prüfmodell: same_facts (ok); Quelle getroffen',
        latency_ms: 2000,
        input_tokens: 5000,
        output_tokens: 200,
        cost_usd: '0.01',
        answer: 'Montag bis Freitag von 8 bis 17 Uhr.',
      },
    ],
  }
  renderApp('/benchmark/r1', { 'GET /api/benchmark/runs/r1': () => ({ body: detail }) }, MANAGEMENT)
  expect(await screen.findByText(/W01: richtig \(answer, ok\), 2000 ms/)).toBeInTheDocument()
  expect(screen.getByText(/Quelle getroffen/)).toBeInTheDocument()
  await userEvent.click(screen.getByText('Antwort'))
  expect(screen.getByText('Montag bis Freitag von 8 bis 17 Uhr.')).toBeInTheDocument()
  expect(screen.getByText(/Version abcdef012345/)).toBeInTheDocument()
})

it('shortens model IDs to the name, with the provider and whether they stay in the EU', () => {
  expect(modelParts('eu.amazon.nova-2-lite-v1:0')).toEqual({ name: 'nova-2-lite-v1:0', provider: 'Bedrock', eu: true })
  expect(modelParts('eu.anthropic.claude-haiku-4-5-20251001-v1:0').name).toBe('claude-haiku-4-5-20251001-v1:0')
  expect(modelParts('eu.mistral.pixtral-large-2502-v1:0').name).toBe('pixtral-large-2502-v1:0')
  // Directly in Frankfurt (decision 0052): no prefix, still in the EU.
  expect(modelParts('openai.gpt-oss-120b-1:0')).toEqual({ name: 'gpt-oss-120b-1:0', provider: 'Bedrock', eu: true })
  expect(modelParts('global.openai.gpt-5.5')).toEqual({ name: 'gpt-5.5', provider: 'Bedrock', eu: false })
  expect(modelParts('vertex:eu:claude-haiku-5-5')).toEqual({ name: 'claude-haiku-5-5', provider: 'Vertex', eu: true })
  expect(modelParts('scripted')).toEqual({ name: 'Testmodell', provider: null, eu: false })
})

it('ranks the best first and puts runs without a figure last', () => {
  const runs = [run({ id: 'a', quality_pct: '50.0' }), run({ id: 'b', quality_pct: null }), run({ id: 'c', quality_pct: '90.0' })]
  const quality = (r: BenchmarkRun) => (r.quality_pct === null ? null : Number(r.quality_pct))
  expect(ranked(runs, quality, 'high').map((row) => row.run.id)).toEqual(['c', 'a', 'b'])
  expect(ranked(runs, quality, 'low').map((row) => row.run.id)).toEqual(['a', 'c', 'b'])
})
