/** A part of a text: shown as it is, or a hidden character shown as its code. */
export interface TextPart {
  text: string
  hidden: boolean
}

// Control, format, separator, private, unassigned and surrogate characters.
const HIDDEN_CATEGORIES = /[\p{Cc}\p{Cf}\p{Zl}\p{Zp}\p{Co}\p{Cn}\p{Cs}]/u

// More characters without a visible shape: special spaces, fillers and variation selectors.
// Numbers instead of the characters themselves, so this file contains no hidden characters.
const HIDDEN_RANGES: readonly (readonly [first: number, last: number])[] = [
  [0xa0, 0xa0],
  [0x34f, 0x34f],
  [0x115f, 0x1160],
  [0x1680, 0x1680],
  [0x17b4, 0x17b5],
  [0x180b, 0x180f],
  [0x2000, 0x200a],
  [0x202f, 0x202f],
  [0x205f, 0x205f],
  [0x2800, 0x2800],
  [0x3000, 0x3000],
  [0x3164, 0x3164],
  [0xfe00, 0xfe0f],
  [0xffa0, 0xffa0],
  [0xe0100, 0xe01ef],
]

function isHidden(char: string): boolean {
  if (char === '\n' || char === '\t') return false
  const value = char.codePointAt(0) ?? 0
  return HIDDEN_CATEGORIES.test(char) || HIDDEN_RANGES.some(([first, last]) => value >= first && value <= last)
}

function code(char: string): string {
  const value = char.codePointAt(0) ?? 0
  return `[U+${value.toString(16).toUpperCase().padStart(4, '0')}]`
}

/** Splits a text so that nothing in it stays invisible. Line breaks and tabs are kept. */
export function revealHidden(text: string): TextPart[] {
  const parts: TextPart[] = []
  for (const char of text) {
    const hidden = isHidden(char)
    const last = parts.at(-1)
    if (!hidden && last !== undefined && !last.hidden) last.text += char
    else parts.push({ text: hidden ? code(char) : char, hidden })
  }
  return parts
}
