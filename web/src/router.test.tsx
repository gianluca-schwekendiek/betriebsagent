import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter } from 'react-router'
import { RouterProvider } from 'react-router/dom'
import { afterEach, expect, it, vi } from 'vitest'
import { routes } from './router'

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
}

afterEach(() => {
  vi.unstubAllGlobals()
})

it('reaches the second factor setup when starting at the start page', async () => {
  let stage = 'anonymous'
  vi.stubGlobal(
    'fetch',
    vi.fn<typeof fetch>().mockImplementation(async (input) => {
      if (input === '/api/auth/login') {
        stage = 'totp_setup_required'
        return json({ stage })
      }
      return json({ stage, csrf_token: 'c', user: null })
    }),
  )
  const router = createMemoryRouter(routes, { initialEntries: ['/'] })
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )

  await userEvent.type(await screen.findByLabelText('E-Mail'), 'mitarbeiter@beispiel.test')
  await userEvent.type(screen.getByLabelText('Passwort'), 'ein-langes-passwort')
  await userEvent.click(screen.getByRole('button', { name: 'Anmelden' }))

  expect(await screen.findByRole('button', { name: 'Einrichtung starten' })).toBeInTheDocument()
})
