import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter } from 'react-router'
import { RouterProvider } from 'react-router/dom'
import { afterEach, expect, it, vi } from 'vitest'
import { LoginPage } from './LoginPage'

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
}

afterEach(() => {
  vi.unstubAllGlobals()
})

it('navigates to the second factor setup after a successful login', async () => {
  const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input) =>
    input === '/api/auth/login'
      ? json({ stage: 'totp_setup_required' })
      : json({ stage: 'totp_setup_required', csrf_token: 'c', user: null }),
  )
  vi.stubGlobal('fetch', fetchMock)
  const router = createMemoryRouter(
    [
      { path: '/login', element: <LoginPage /> },
      { path: '/login/setup', element: <p>Einrichtung</p> },
    ],
    { initialEntries: ['/login'] },
  )
  render(
    <QueryClientProvider client={new QueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )

  await userEvent.type(screen.getByLabelText('E-Mail'), 'mitarbeiter@beispiel.test')
  await userEvent.type(screen.getByLabelText('Passwort'), 'ein-langes-passwort')
  await userEvent.click(screen.getByRole('button', { name: 'Anmelden' }))

  expect(await screen.findByText('Einrichtung')).toBeInTheDocument()
  const [url, init] = fetchMock.mock.calls[0] ?? []
  expect(url).toBe('/api/auth/login')
  expect(init?.method).toBe('POST')
})
