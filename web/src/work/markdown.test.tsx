import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, it } from 'vitest'
import { MarkdownText } from './markdown'

// Hidden characters as numbers, so this file contains none.
const RLO = String.fromCodePoint(0x202e)
const ZWSP = String.fromCodePoint(0x200b)

it('formats bold, italic, lists, headings, quotes and tables', () => {
  const text = '# Titel\n\n**fett** und *kursiv*\n\n- eins\n- zwei\n\n> Zitat\n\n| A | B |\n| - | - |\n| 1 | 2 |'
  render(<MarkdownText text={text} />)
  expect(screen.getByText('fett').tagName).toBe('STRONG')
  expect(screen.getByText('kursiv').tagName).toBe('EM')
  expect(screen.getAllByRole('listitem').map((item) => item.textContent)).toEqual(['eins', 'zwei'])
  expect(screen.getByText('Titel')).toBeInTheDocument()
  expect(screen.getByText('Zitat').closest('blockquote')).not.toBeNull()
  expect(screen.getByRole('cell', { name: '2' })).toBeInTheDocument()
  // Copying is offered only for code blocks.
  expect(screen.queryByRole('button')).not.toBeInTheDocument()
})

it('never runs HTML and keeps it visible as text', () => {
  const html = '<img src=x onerror="alert(1)"><script>alert(2)</script>'
  const { container } = render(<MarkdownText text={`Antwort ${html} [Q1]\n\n<script>alert(3)</script>`} />)
  expect(container.querySelector('img, script')).toBeNull()
  expect(container.textContent).toContain(html)
  expect(container.textContent).toContain('<script>alert(3)</script>')
  expect(container.textContent).toContain('[Q1]')
})

it('loads no images and shows their address', () => {
  const { container } = render(<MarkdownText text="![Logo](https://bilder.example/x.png)" />)
  expect(container.querySelector('img')).toBeNull()
  expect(screen.getByText('[Bild nicht geladen: Logo (https://bilder.example/x.png)]')).toBeInTheDocument()
})

it('shows links with their address and makes none clickable', () => {
  const { container } = render(
    <MarkdownText text={'[Hier anmelden](https://anmeldung.example/login) und [x](javascript:alert(1)) und https://a.example'} />,
  )
  expect(container.querySelector('a')).toBeNull()
  expect(screen.getByText('Hier anmelden')).toBeInTheDocument()
  expect(screen.getByText('(https://anmeldung.example/login)')).toBeInTheDocument()
  expect(screen.getByText('(unsichere Adresse entfernt)')).toBeInTheDocument()
  expect(screen.getByText('https://a.example')).toBeInTheDocument()
})

it('marks hidden characters in formatted text and in code', () => {
  render(<MarkdownText text={`**Rechnung${RLO}gnunhceR** und \`a${ZWSP}b\``} />)
  const marks = screen.getAllByTitle('Unsichtbares Zeichen').map((mark) => mark.textContent)
  expect(marks).toEqual(['[U+202E]', '[U+200B]'])
  expect(screen.getAllByTitle('Unsichtbares Zeichen')[0]?.closest('strong')).not.toBeNull()
})

it('shows a code block as it is and copies exactly its content', async () => {
  const user = userEvent.setup()
  const { container } = render(<MarkdownText text={'Zum Kopieren:\n\n```markdown\n# Titel\n**fett**\n```'} />)
  expect(screen.getByText('markdown')).toBeInTheDocument()
  // Markdown inside a code block stays source text.
  expect(container.querySelector('pre code')?.textContent).toBe('# Titel\n**fett**')
  expect(container.querySelector('strong')).toBeNull()
  await user.click(screen.getByRole('button', { name: 'Kopieren' }))
  expect(await navigator.clipboard.readText()).toBe('# Titel\n**fett**')
  expect(await screen.findByRole('button', { name: 'Kopiert' })).toBeInTheDocument()
})

it('copies hidden characters of a code block as they are and says so', async () => {
  const user = userEvent.setup()
  render(<MarkdownText text={`\`\`\`\na${ZWSP}b\n\`\`\``} />)
  expect(screen.getByText(/enthält unsichtbare Zeichen/)).toBeInTheDocument()
  expect(screen.getByText('[U+200B]')).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Kopieren' }))
  expect(await navigator.clipboard.readText()).toBe(`a${ZWSP}b`)
})
