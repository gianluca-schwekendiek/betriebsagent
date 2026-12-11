import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import { renderApp } from '../test/app'

afterEach(() => {
  vi.unstubAllGlobals()
})

const MANAGEMENT = { roles: ['management'], areas: ['support', 'finance'] }
const OVERVIEW = { cases: [], open_approvals: 3, problems: [], problem_hours: 24, costs: null }

/** A phone or a desktop: jsdom knows no CSS, so the width comes from matchMedia. */
function screenWidth(narrow: boolean) {
  vi.stubGlobal('matchMedia', (media: string) => ({
    matches: narrow,
    media,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }))
}

it('shows a bar at the bottom instead of the rail on narrow screens', async () => {
  screenWidth(true)
  renderApp('/', { 'GET /api/overview': () => ({ body: OVERVIEW }) }, MANAGEMENT)
  const bar = await screen.findByRole('navigation', { name: 'Navigation unten' })
  expect(screen.queryByRole('navigation', { name: 'Hauptnavigation' })).not.toBeInTheDocument()
  const links = within(bar).getAllByRole('link').map((link) => link.getAttribute('href'))
  expect(links).toEqual(['/', '/chat', '/freigaben', '/vorgaenge'])
  // The open approvals as a number on the icon, as in the rail.
  expect(await within(bar).findByText('3')).toBeInTheDocument()

  const more = within(bar).getByRole('button', { name: 'Mehr' })
  expect(more).toHaveAttribute('aria-expanded', 'false')
  await userEvent.click(more)
  expect(more).toHaveAttribute('aria-expanded', 'true')
  const rest = screen.getByRole('navigation', { name: 'Weitere Seiten' })
  expect(within(rest).getAllByRole('link').map((link) => link.getAttribute('href'))).toEqual([
    '/wissen',
    '/mail',
    '/rechnungen',
    '/pipelines',
    '/benchmark',
  ])
  expect(screen.getByRole('button', { name: 'Abmelden' })).toBeInTheDocument()
  // The names show without hover: touch screens have none.
  expect(within(rest).getByText('Wissen')).not.toHaveClass('rail-label')

  // Escape closes the list, and so does a new page.
  await userEvent.keyboard('{Escape}')
  expect(screen.queryByRole('navigation', { name: 'Weitere Seiten' })).not.toBeInTheDocument()
  await userEvent.click(more)
  await userEvent.click(within(screen.getByRole('navigation', { name: 'Weitere Seiten' })).getByRole('link', { name: 'Wissen' }))
  expect(screen.queryByRole('navigation', { name: 'Weitere Seiten' })).not.toBeInTheDocument()
})

it('keeps the rail on wide screens', async () => {
  screenWidth(false)
  renderApp('/', { 'GET /api/overview': () => ({ body: OVERVIEW }) }, MANAGEMENT)
  expect(await screen.findByRole('navigation', { name: 'Hauptnavigation' })).toBeInTheDocument()
  expect(screen.queryByRole('navigation', { name: 'Navigation unten' })).not.toBeInTheDocument()
})
