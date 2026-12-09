import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import type { Article, KnowledgeDocumentDetail, KnowledgeList } from '../api/client'
import { renderApp } from '../test/app'

afterEach(() => {
  vi.unstubAllGlobals()
})

const EMPLOYEE = { roles: ['employee'], areas: ['support'] }
const MANAGEMENT = { roles: ['management'], areas: ['support', 'finance'] }
const SUPPORT = { public: false, roles: ['employee', 'management'], areas: ['support'] }

function list(changes: Partial<KnowledgeList> = {}): KnowledgeList {
  return {
    overview: { public: 4, support: 5, finance: 0, management_only: 0, total: 9 },
    documents: [
      {
        source: 'articles',
        external_id: 'a1',
        title: 'Eskalation',
        access: SUPPORT,
        synced_at: '2026-12-06T10:00:00Z',
        editable: true,
      },
      {
        source: 'files',
        external_id: 'oeffentlich/lieferbedingungen.md',
        title: 'lieferbedingungen',
        access: { public: true, roles: [], areas: [] },
        synced_at: '2026-12-06T10:00:00Z',
        editable: false,
      },
    ],
    may_create: false,
    ...changes,
  }
}

function article(changes: Partial<Article> = {}): Article {
  return {
    id: 'a1',
    kind: 'article',
    title: 'Eskalation',
    text: '# Stufen\n\nErst **Support**, dann Leitung.',
    access: SUPPORT,
    version: 2,
    updated_at: '2026-12-06T10:00:00Z',
    updated_by_name: 'Testnutzer Mitarbeiter',
    may_edit_text: true,
    may_manage: false,
    history: [
      {
        version: 2,
        action: 'edit',
        title: 'Eskalation',
        text: '# Stufen\n\nErst **Support**, dann Leitung.',
        access: SUPPORT,
        changed_at: '2026-12-06T10:00:00Z',
        changed_by_name: 'Testnutzer Mitarbeiter',
      },
      {
        version: 1,
        action: 'create',
        title: 'Eskalation',
        text: 'Alt',
        access: SUPPORT,
        changed_at: '2026-12-05T10:00:00Z',
        changed_by_name: 'Testnutzer Leitung',
      },
    ],
    ...changes,
  }
}

function detail(value: Article): KnowledgeDocumentDetail {
  return {
    document: list().documents[0]!,
    sections: [{ heading: 'Eskalation > Stufen', content: 'Erst Support, dann Leitung.' }],
    article: value,
  }
}

it('shows everyone the knowledge they may read, and management also the sync', async () => {
  const sent: string[] = []
  renderApp(
    '/wissen',
    {
      'GET /api/knowledge/documents': () => ({ body: list() }),
      'GET /api/knowledge/documents?q=Toner': () => {
        sent.push('Toner')
        return { body: list({ documents: [] }) }
      },
    },
    EMPLOYEE,
  )
  const tiles = await screen.findByRole('list', { name: 'Übersicht' })
  expect(within(tiles).getByText('Support').nextSibling).toHaveTextContent('5')
  const documents = screen.getByRole('list', { name: 'Dokumente' })
  expect(within(documents).getByRole('link', { name: 'Eskalation' })).toHaveAttribute('href', '/wissen/articles/a1')
  expect(within(documents).getByRole('link', { name: 'lieferbedingungen' })).toHaveAttribute(
    'href',
    '/wissen/files/oeffentlich/lieferbedingungen.md',
  )
  expect(within(documents).getByText(/Support · bearbeitbar/)).toBeInTheDocument()
  expect(within(documents).getByText(/Öffentlich · nur lesbar/)).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'Neuer Artikel' })).not.toBeInTheDocument()
  expect(screen.queryByText('Abgleich der Quellen')).not.toBeInTheDocument()

  // One row without visible headings: the names stay for screen readers (decision 0051).
  expect(screen.getByLabelText('Quelle')).toHaveDisplayValue('Alle Quellen')
  await userEvent.type(screen.getByLabelText('Suche in Titel und Text'), 'Toner')
  await userEvent.click(screen.getByRole('button', { name: 'Suchen' }))
  expect(await screen.findByText('Nichts gefunden.')).toBeInTheDocument()
  expect(sent).toEqual(['Toner'])
})

it('offers management a new article and the sync of the sources', async () => {
  renderApp(
    '/wissen',
    {
      'GET /api/knowledge/documents': () => ({ body: list({ may_create: true }) }),
      'GET /api/knowledge/status': () => ({ body: [] }),
    },
    MANAGEMENT,
  )
  expect(await screen.findByRole('link', { name: 'Neuer Artikel' })).toHaveAttribute('href', '/wissen/neu')
  expect(await screen.findByText('Abgleich der Quellen')).toBeInTheDocument()
})

it('edits the text with a preview and the version the page showed', async () => {
  const sent = renderApp(
    '/wissen/articles/a1',
    {
      'GET /api/knowledge/documents/articles/a1': () => ({ body: detail(article()) }),
      'POST /api/knowledge/articles/a1': () => ({ body: article({ version: 3 }) }),
    },
    EMPLOYEE,
  )
  expect(await screen.findByText('Support', { selector: 'strong' })).toBeInTheDocument()
  expect(screen.queryByText('Nur für die Leitung')).not.toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Bearbeiten' }))
  const text = screen.getByLabelText('Text (Markdown)')
  await userEvent.clear(text)
  await userEvent.type(text, 'Neu mit **Fett**')
  await userEvent.click(screen.getByLabelText('Vorschau zeigen'))
  const preview = screen.getByRole('region', { name: 'Vorschau' })
  expect(within(preview).getByText('Fett', { selector: 'strong' })).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Speichern' }))
  expect(sent).toContainEqual({
    path: '/api/knowledge/articles/a1',
    body: { title: 'Eskalation', text: 'Neu mit **Fett**', expected_version: 2 },
  })
})

it('goes back to an earlier version and shows a conflict', async () => {
  const sent = renderApp(
    '/wissen/articles/a1',
    {
      'GET /api/knowledge/documents/articles/a1': () => ({ body: detail(article()) }),
      'POST /api/knowledge/articles/a1/revert': () => ({
        status: 409,
        body: { detail: 'Der Artikel wurde inzwischen geändert. Bitte die Seite neu laden.' },
      }),
    },
    EMPLOYEE,
  )
  const history = (await screen.findByRole('heading', { name: 'Verlauf' })).closest('section') as HTMLElement
  expect(within(history).getByText(/Version 1: angelegt/)).toHaveTextContent('von Testnutzer Leitung')
  // Only earlier versions can be restored.
  expect(within(history).getAllByRole('button', { name: 'Zurück zu dieser Version' })).toHaveLength(1)
  await userEvent.click(within(history).getByRole('button', { name: 'Zurück zu dieser Version' }))
  expect(sent).toContainEqual({ path: '/api/knowledge/articles/a1/revert', body: { version: 1, expected_version: 2 } })
  expect(await screen.findByRole('alert')).toHaveTextContent('inzwischen geändert')
})

it('lets management change the rights and archive after a confirmation', async () => {
  const sent = renderApp(
    '/wissen/articles/a1',
    {
      'GET /api/knowledge/documents/articles/a1': () => ({ body: detail(article({ may_manage: true })) }),
      'POST /api/knowledge/articles/a1/access': () => ({ body: article({ may_manage: true, version: 3 }) }),
      'POST /api/knowledge/articles/a1/archive': () => ({ status: 204, body: null }),
      'GET /api/knowledge/documents': () => ({ body: list() }),
    },
    MANAGEMENT,
  )
  await userEvent.click(await screen.findByLabelText('Bereich Finanzen'))
  await userEvent.click(screen.getByRole('button', { name: 'Rechte speichern' }))
  expect(sent).toContainEqual({
    path: '/api/knowledge/articles/a1/access',
    body: { public: false, roles: ['employee', 'management'], areas: ['support', 'finance'], expected_version: 2 },
  })
  await userEvent.click(screen.getByRole('button', { name: 'Archivieren' }))
  await userEvent.click(screen.getByRole('button', { name: 'Wirklich archivieren' }))
  expect(sent).toContainEqual({ path: '/api/knowledge/articles/a1/archive', body: { expected_version: 2 } })
})

it('shows files read-only with their sections', async () => {
  renderApp(
    '/wissen/files/oeffentlich/lieferbedingungen.md',
    {
      'GET /api/knowledge/documents/files/oeffentlich/lieferbedingungen.md': () => ({
        body: {
          document: list().documents[1],
          sections: [{ heading: 'lieferbedingungen > Versand', content: 'Wir liefern in zwei Werktagen.' }],
          article: null,
        },
      }),
    },
    EMPLOYEE,
  )
  expect(await screen.findByRole('heading', { name: 'Versand' })).toBeInTheDocument()
  expect(screen.getByText('Wir liefern in zwei Werktagen.')).toBeInTheDocument()
  expect(screen.getByText(/nur\s+lesbar/)).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Bearbeiten' })).not.toBeInTheDocument()
})

it('shows hidden characters of files and titles as their code', async () => {
  const hidden = list().documents[1]!
  renderApp(
    '/wissen/files/oeffentlich/lieferbedingungen.md',
    {
      'GET /api/knowledge/documents/files/oeffentlich/lieferbedingungen.md': () => ({
        body: {
          document: { ...hidden, title: 'liefer\u200bbedingungen' },
          sections: [{ heading: 'lieferbedingungen > Ver\u202esand', content: 'Zwei\u200b Werktage.' }],
          article: null,
        },
      }),
    },
    EMPLOYEE,
  )
  expect(await screen.findByRole('heading', { name: 'liefer[U+200B]bedingungen' })).toBeInTheDocument()
  expect(screen.getByRole('heading', { name: 'Ver[U+202E]sand' })).toBeInTheDocument()
  expect(screen.getByText('[U+200B]')).toBeInTheDocument()
})

it('creates an article with its rights and opens it', async () => {
  const sent = renderApp(
    '/wissen/neu',
    {
      'POST /api/knowledge/articles': () => ({ body: article({ id: 'a9', may_manage: true }) }),
      'GET /api/knowledge/documents/articles/a9': () => ({ body: detail(article({ id: 'a9', may_manage: true })) }),
    },
    MANAGEMENT,
  )
  await userEvent.type(await screen.findByLabelText('Titel'), 'Kulanz')
  await userEvent.type(screen.getByLabelText('Text (Markdown)'), 'Bis 30 Tage')
  await userEvent.click(screen.getByLabelText('Öffentlich (alle, auch Anrufer am Telefon)'))
  await userEvent.click(screen.getByRole('button', { name: 'Anlegen' }))
  expect(sent).toContainEqual({
    path: '/api/knowledge/articles',
    body: {
      title: 'Kulanz',
      text: 'Bis 30 Tage',
      kind: 'article',
      public: true,
      roles: ['employee', 'management'],
      areas: ['support'],
    },
  })
  expect(await screen.findByRole('heading', { name: 'Eskalation' })).toBeInTheDocument()
})

it('creates a mail template that the agent and the mail form use (decision 0060)', async () => {
  const sent = renderApp(
    '/wissen/neu',
    {
      'POST /api/knowledge/articles': () => ({ body: article({ id: 'a9', kind: 'mail_template', may_manage: true }) }),
      'GET /api/knowledge/documents/articles/a9': () => ({
        body: detail(article({ id: 'a9', kind: 'mail_template', may_manage: true })),
      }),
    },
    MANAGEMENT,
  )
  await userEvent.selectOptions(await screen.findByLabelText('Art'), 'Mailvorlage')
  expect(screen.getByText(/Platzhalter in geschweiften Klammern/)).toBeInTheDocument()
  await userEvent.type(screen.getByLabelText('Titel'), 'Lieferverzug')
  await userEvent.type(screen.getByLabelText('Text (Markdown)'), 'Guten Tag')
  await userEvent.click(screen.getByRole('button', { name: 'Anlegen' }))
  expect(sent[0]?.body).toMatchObject({ title: 'Lieferverzug', kind: 'mail_template' })
})
