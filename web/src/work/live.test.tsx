import { act, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { FakeSocket, renderApp } from '../test/app'
import { SESSION_ENDED } from './liveState'
import { POLL_MS } from './queries'

afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

function counted(body: unknown) {
  const calls = { count: 0 }
  return { calls, answer: () => ((calls.count += 1), { body }) }
}

it('reloads the page at once on a live message and polls only rarely while connected', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const cases = counted([])
  renderApp('/vorgaenge', { 'GET /api/cases': cases.answer })
  expect(await screen.findByText('Noch keine Vorgänge.')).toBeInTheDocument()
  const socket = FakeSocket.latest()
  expect(socket.url).toBe(`ws://${window.location.host}/api/live`)
  act(() => socket.open())
  const before = cases.calls.count

  // Connected: no reload after the usual polling interval.
  await vi.advanceTimersByTimeAsync(POLL_MS + 1000)
  expect(cases.calls.count).toBe(before)

  act(() => socket.receive('{"type":"changed"}'))
  await vi.waitFor(() => expect(cases.calls.count).toBe(before + 1))
})

it('polls as before while the live connection is not open', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const cases = counted([])
  renderApp('/vorgaenge', { 'GET /api/cases': cases.answer })
  expect(await screen.findByText('Noch keine Vorgänge.')).toBeInTheDocument()
  const before = cases.calls.count
  await vi.advanceTimersByTimeAsync(POLL_MS + 1000)
  expect(cases.calls.count).toBeGreaterThan(before)
})

it('connects again after an interruption and asks for the session when it has ended', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const sessions = { count: 0 }
  renderApp('/vorgaenge', {
    'GET /api/cases': () => ({ body: [] }),
  })
  expect(await screen.findByText('Noch keine Vorgänge.')).toBeInTheDocument()
  const first = FakeSocket.latest()
  act(() => first.open())
  act(() => first.serverClose(1006))
  await vi.advanceTimersByTimeAsync(1500)
  const second = FakeSocket.latest()
  expect(second).not.toBe(first)

  vi.stubGlobal(
    'fetch',
    vi.fn<typeof fetch>().mockImplementation(async () => {
      sessions.count += 1
      return new Response(JSON.stringify({ stage: 'anonymous', csrf_token: 'csrf', user: null }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      })
    }),
  )
  act(() => second.serverClose(SESSION_ENDED))
  await vi.waitFor(() => expect(sessions.count).toBeGreaterThan(0))
  await vi.advanceTimersByTimeAsync(5000)
  expect(FakeSocket.latest()).toBe(second)
})
