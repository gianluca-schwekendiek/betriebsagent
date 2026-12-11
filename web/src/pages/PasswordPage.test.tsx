import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import { renderApp } from '../test/app'

afterEach(() => {
  vi.unstubAllGlobals()
})

async function fill(current: string, next: string, repeat: string) {
  await userEvent.type(await screen.findByLabelText('Bisheriges Passwort'), current)
  await userEvent.type(screen.getByLabelText('Neues Passwort'), next)
  await userEvent.type(screen.getByLabelText('Neues Passwort wiederholen'), repeat)
  await userEvent.click(screen.getByRole('button', { name: 'Passwort ändern' }))
}

it('changes the own password after the current one, and says so', async () => {
  const sent = renderApp('/passwort', { 'POST /api/auth/password': () => ({ status: 204, body: null }) })
  await fill('altes-passwort-123', 'ein-ganz-neues-passwort', 'ein-ganz-neues-passwort')
  expect(await screen.findByRole('status')).toHaveTextContent('Passwort geändert. Andere Anmeldungen sind beendet.')
  expect(sent).toContainEqual({
    path: '/api/auth/password',
    body: { current_password: 'altes-passwort-123', new_password: 'ein-ganz-neues-passwort' },
  })
  // The fields are empty again: nothing stays on the screen.
  expect(screen.getByLabelText('Bisheriges Passwort')).toHaveValue('')
})

it('checks length and repetition before sending, and shows the refusal of the server', async () => {
  const sent = renderApp('/passwort', {
    'POST /api/auth/password': () => ({ status: 401, body: { detail: 'Das bisherige Passwort stimmt nicht.' } }),
  })
  await fill('altes-passwort-123', 'zu-kurz', 'zu-kurz')
  expect(await screen.findByRole('alert')).toHaveTextContent('12 bis 128 Zeichen')
  await userEvent.clear(screen.getByLabelText('Neues Passwort'))
  await userEvent.clear(screen.getByLabelText('Neues Passwort wiederholen'))
  await userEvent.type(screen.getByLabelText('Neues Passwort'), 'ein-ganz-neues-passwort')
  await userEvent.type(screen.getByLabelText('Neues Passwort wiederholen'), 'ein-anderes-passwort!')
  await userEvent.click(screen.getByRole('button', { name: 'Passwort ändern' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('stimmen nicht überein')
  expect(sent).toEqual([])

  await userEvent.clear(screen.getByLabelText('Neues Passwort wiederholen'))
  await userEvent.type(screen.getByLabelText('Neues Passwort wiederholen'), 'ein-ganz-neues-passwort')
  await userEvent.click(screen.getByRole('button', { name: 'Passwort ändern' }))
  expect(await screen.findByText('Das bisherige Passwort stimmt nicht.')).toBeInTheDocument()
})

it('links the page from the rail next to the logout', async () => {
  renderApp('/', { 'GET /api/overview': () => ({ body: { cases: [], open_approvals: 0, problems: [], problem_hours: 24, costs: null } }) })
  const nav = await screen.findByRole('navigation', { name: 'Hauptnavigation' })
  const rail = nav.parentElement as HTMLElement
  expect(within(rail).getByRole('link', { name: 'Passwort ändern' })).toHaveAttribute('href', '/passwort')
})
