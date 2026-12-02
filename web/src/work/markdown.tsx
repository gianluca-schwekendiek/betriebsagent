import { useEffect, useState, type ReactNode } from 'react'
import Markdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { revealHidden } from './hidden'

/** The part of an HTML tree (hast) the plugin below needs, without importing the unist packages. */
interface TreeNode {
  type: string
  value?: string
  tagName?: string
  properties?: Record<string, unknown>
  children?: TreeNode[]
}

const MARK = 'rounded bg-amber-200 px-1 font-mono text-xs'

function visit(node: TreeNode, visitor: (node: TreeNode) => void): void {
  visitor(node)
  for (const child of node.children ?? []) visit(child, visitor)
}

/** Hidden characters appear as their code, as everywhere in the web UI. Code blocks do this themselves. */
function markHidden() {
  return (tree: TreeNode) => {
    visit(tree, (node) => {
      if (node.children === undefined || node.tagName === 'code') return
      node.children = node.children.flatMap((child) => {
        if (child.type !== 'text' || child.value === undefined) return [child]
        return revealHidden(child.value).map((part) =>
          part.hidden
            ? {
                type: 'element',
                tagName: 'mark',
                properties: { title: 'Unsichtbares Zeichen', className: [MARK] },
                children: [{ type: 'text', value: part.text }],
              }
            : { type: 'text', value: part.text },
        )
      })
    })
  }
}

function revealed(text: string): ReactNode[] {
  return revealHidden(text).map((part, index) =>
    part.hidden ? (
      <mark key={index} title="Unsichtbares Zeichen" className={MARK}>
        {part.text}
      </mark>
    ) : (
      part.text
    ),
  )
}

function textOf(node: TreeNode | undefined): string {
  if (node === undefined) return ''
  if (node.type === 'text') return node.value ?? ''
  return (node.children ?? []).map(textOf).join('')
}

function CopyButton({ text }: { text: string }) {
  const [state, setState] = useState<'idle' | 'copied' | 'failed'>('idle')
  useEffect(() => {
    if (state === 'idle') return
    const timer = setTimeout(() => setState('idle'), 2000)
    return () => clearTimeout(timer)
  }, [state])

  return (
    <button
      type="button"
      className="rounded border border-slate-300 bg-white px-2 py-0.5 text-xs text-slate-700 hover:bg-slate-50"
      onClick={() => {
        // Only over HTTPS; elsewhere the browser offers no clipboard.
        if (!('clipboard' in navigator)) {
          setState('failed')
          return
        }
        navigator.clipboard.writeText(text).then(
          () => setState('copied'),
          () => setState('failed'),
        )
      }}
    >
      {state === 'copied' ? 'Kopiert' : state === 'failed' ? 'Kopieren nicht möglich' : 'Kopieren'}
    </button>
  )
}

/** Something the AI sends on purpose to copy: shown as it is, copied exactly as it is. */
function CodeBlock({ node }: { node: TreeNode | undefined }) {
  const code = node?.children?.find((child) => child.tagName === 'code')
  const raw = textOf(code).replace(/\n$/, '')
  const classes = code?.properties?.className
  const language = Array.isArray(classes)
    ? classes.map(String).find((name) => name.startsWith('language-'))?.slice('language-'.length)
    : undefined
  const hidden = revealHidden(raw).some((part) => part.hidden)

  return (
    <div className="my-2 overflow-hidden rounded-md border border-slate-300">
      <div className="flex items-center justify-between gap-2 bg-slate-100 px-3 py-1 text-xs text-slate-600">
        <span>
          {language ?? 'Text'}
          {hidden && ' · enthält unsichtbare Zeichen, sie werden mitkopiert'}
        </span>
        <CopyButton text={raw} />
      </div>
      <pre className="overflow-x-auto p-3 text-sm">
        <code className="font-mono">{revealed(raw)}</code>
      </pre>
    </div>
  )
}

const HEADING = 'mt-3 mb-1 font-semibold first:mt-0'

const COMPONENTS: Components = {
  p: ({ children }) => <p className="my-2 first:mt-0 last:mb-0">{children}</p>,
  h1: ({ children }) => <p className={`${HEADING} text-base`}>{children}</p>,
  h2: ({ children }) => <p className={`${HEADING} text-base`}>{children}</p>,
  h3: ({ children }) => <p className={HEADING}>{children}</p>,
  h4: ({ children }) => <p className={HEADING}>{children}</p>,
  h5: ({ children }) => <p className={HEADING}>{children}</p>,
  h6: ({ children }) => <p className={HEADING}>{children}</p>,
  ul: ({ children }) => <ul className="my-2 list-disc pl-5">{children}</ul>,
  ol: ({ children }) => <ol className="my-2 list-decimal pl-5">{children}</ol>,
  blockquote: ({ children }) => (
    <blockquote className="my-2 border-l-4 border-slate-300 pl-3 text-slate-600">{children}</blockquote>
  ),
  table: ({ children }) => (
    <div className="my-2 overflow-x-auto">
      <table className="border-collapse text-left">{children}</table>
    </div>
  ),
  th: ({ children }) => <th className="border border-slate-300 bg-slate-50 px-2 py-1 font-semibold">{children}</th>,
  td: ({ children }) => <td className="border border-slate-300 px-2 py-1">{children}</td>,
  hr: () => <hr className="my-3 border-slate-300" />,
  // Text from the model can come from manipulated tickets or documents: links are not clickable, the address
  // stays visible, and images are never loaded.
  a: ({ children, href }) => {
    if (href === undefined || href.startsWith('#') || children === href) return <span>{children}</span>
    return (
      <span>
        {children} <span className="text-slate-500">({href === '' ? 'unsichere Adresse entfernt' : href})</span>
      </span>
    )
  },
  img: ({ alt, src }) => (
    <span className="text-slate-500">
      [Bild nicht geladen{alt !== undefined && alt !== '' && `: ${alt}`}
      {src !== undefined && src !== '' && ` (${src})`}]
    </span>
  ),
  pre: ({ node }) => <CodeBlock node={node} />,
  code: ({ node }) => (
    <code className="rounded bg-slate-100 px-1 font-mono text-[0.9em]">{revealed(textOf(node))}</code>
  ),
}

/** An answer of the AI in Markdown, formatted like in a chat app; code blocks can be copied. Raw HTML stays text:
 * react-markdown escapes it by default, never set `skipHtml` or add `rehype-raw` (the tests check it). */
export function MarkdownText({ text }: { text: string }) {
  return (
    <div className="mt-1 text-sm break-words" dir="ltr">
      <Markdown remarkPlugins={[remarkGfm]} rehypePlugins={[markHidden]} components={COMPONENTS}>
        {text}
      </Markdown>
    </div>
  )
}
