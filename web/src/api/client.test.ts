import { afterEach, describe, expect, it, vi } from 'vitest'
import { api, setCsrfToken } from './client'

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

describe('api client', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    setCsrfToken(null)
  })

  it('sends the CSRF token on POST only', async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(json(200, { stage: 'anonymous', csrf_token: null, user: null }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
    vi.stubGlobal('fetch', fetchMock)
    setCsrfToken('token-123')

    await api.session()
    await api.logout()

    expect(new Headers(fetchMock.mock.calls[0]?.[1]?.headers).has('X-CSRF-Token')).toBe(false)
    expect(new Headers(fetchMock.mock.calls[1]?.[1]?.headers).get('X-CSRF-Token')).toBe('token-123')
  })

  it('throws ApiError with the server message', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockResolvedValue(json(401, { detail: 'Anmeldung fehlgeschlagen.' })),
    )
    await expect(api.login('a@beispiel.test', 'x')).rejects.toMatchObject({
      status: 401,
      message: 'Anmeldung fehlgeschlagen.',
    })
  })
})
