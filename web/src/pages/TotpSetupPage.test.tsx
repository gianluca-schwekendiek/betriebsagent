import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter } from 'react-router'
import { RouterProvider } from 'react-router/dom'
import { afterEach, expect, it, vi } from 'vitest'
import { TotpSetupPage } from './TotpSetupPage'

const SETUP_CODE = 'ABCD-EFGH-JKLM-NPQR'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

afterEach(() => {
  vi.unstubAllGlobals()
})

it('shows the QR code only after the setup code from the CLI', async () => {
  const sent: unknown[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn<typeof fetch>().mockImplementation(async (input, init) => {
      if (input !== '/api/auth/totp/setup') return json({ stage: 'totp_setup_required', csrf_token: 'c' })
      const raw = typeof init?.body === 'string' ? init.body : '{}'
      const body = JSON.parse(raw) as { setup_code: string }
      sent.push(body)
      return body.setup_code === SETUP_CODE
        ? json({ otpauth_uri: 'otpauth://totp/x', secret: 'GEHEIM', qr_svg_data_uri: 'data:image/svg+xml,' })
        : json({ detail: 'Einrichtungscode ungültig oder abgelaufen.' }, 401)
    }),
  )
  const router = createMemoryRouter([{ path: '/login/setup', element: <TotpSetupPage /> }], {
    initialEntries: ['/login/setup'],
  })
  render(
    <QueryClientProvider client={new QueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )

  const field = screen.getByLabelText('Einrichtungscode')
  await userEvent.type(field, 'falsch')
  await userEvent.click(screen.getByRole('button', { name: 'Einrichtung starten' }))
  expect(await screen.findByText('Einrichtungscode ungültig oder abgelaufen.')).toBeInTheDocument()
  expect(screen.queryByAltText('QR-Code für die Authenticator-App')).not.toBeInTheDocument()

  await userEvent.clear(field)
  await userEvent.type(field, SETUP_CODE)
  await userEvent.click(screen.getByRole('button', { name: 'Einrichtung starten' }))
  expect(await screen.findByAltText('QR-Code für die Authenticator-App')).toBeInTheDocument()
  expect(sent).toEqual([{ setup_code: 'falsch' }, { setup_code: SETUP_CODE }])
})
