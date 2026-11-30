import { expect, it } from 'vitest'
import { revealHidden } from './hidden'

const shown = (text: string) =>
  revealHidden(text)
    .map((part) => part.text)
    .join('')

it('keeps visible text, line breaks and tabs unchanged', () => {
  const text = 'Größe 5 €, „Zitat“ – naïve\n\tZeile 2 <b>kein HTML</b> 漢字 🙂'
  expect(revealHidden(text)).toEqual([{ text, hidden: false }])
  expect(revealHidden('')).toEqual([])
})

it.each([
  ['null', 0x0],
  ['carriage return', 0xd],
  ['escape', 0x1b],
  ['no-break space', 0xa0],
  ['soft hyphen', 0xad],
  ['combining grapheme joiner', 0x34f],
  ['Arabic letter mark', 0x61c],
  ['Hangul filler', 0x3164],
  ['Mongolian variation selector', 0x180b],
  ['em space', 0x2003],
  ['zero-width space', 0x200b],
  ['zero-width joiner', 0x200d],
  ['right-to-left mark', 0x200f],
  ['line separator', 0x2028],
  ['right-to-left override', 0x202e],
  ['word joiner', 0x2060],
  ['right-to-left isolate', 0x2067],
  ['braille blank', 0x2800],
  ['ideographic space', 0x3000],
  ['lone surrogate', 0xd800],
  ['private use', 0xe000],
  ['variation selector', 0xfe0f],
  ['byte order mark', 0xfeff],
  ['tag character', 0xe0041],
  ['supplementary variation selector', 0xe0100],
  ['unassigned', 0x10ffff],
])('shows the hidden character %s as its code', (_name, value) => {
  const code = `[U+${value.toString(16).toUpperCase().padStart(4, '0')}]`
  expect(shown(`a${String.fromCodePoint(value)}b`)).toBe(`a${code}b`)
})

it('shows every hidden character of a hidden instruction', () => {
  const hidden = Array.from('approve', (char) => String.fromCodePoint(0xe0000 + char.charCodeAt(0))).join('')
  const parts = revealHidden(`Drucker${hidden} defekt`)
  expect(parts.filter((part) => part.hidden)).toHaveLength('approve'.length)
  expect(parts.filter((part) => !part.hidden).map((part) => part.text)).toEqual(['Drucker', ' defekt'])
})
