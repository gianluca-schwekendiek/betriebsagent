import { PenLine } from 'lucide-react'
import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { api, type AccessTags, type Article } from '../api/client'
import { Alert, Button } from '../components/ui'
import { Panel, PlainText } from '../work/components'
import { revealHidden } from '../work/hidden'
import { ACTION_LABEL, accessLabel, AREA_LABEL, documentPath, ROLE_LABEL, SOURCE_LABEL } from '../work/knowledge'
import { formatTime } from '../work/labels'
import { MarkdownText } from '../work/markdown'
import { useKnowledgeDocument, useReloadWork } from '../work/queries'
import { INPUT as FIELD } from '../work/styles'

/** Title and Markdown text with a preview; the preview shows what the page will show. */
function TextFields(props: {
  title: string
  text: string
  onTitle: (value: string) => void
  onText: (value: string) => void
}) {
  const [preview, setPreview] = useState(false)
  return (
    <div className="space-y-2">
      <label className="block text-sm text-ink">
        Titel
        <input className={FIELD} value={props.title} onChange={(e) => props.onTitle(e.target.value)} maxLength={300} />
      </label>
      <label className="block text-sm text-ink">
        Text (Markdown)
        <textarea
          className={`${FIELD} font-mono`}
          rows={14}
          value={props.text}
          onChange={(e) => props.onText(e.target.value)}
        />
      </label>
      <label className="flex items-center gap-2 text-sm text-ink">
        <input type="checkbox" checked={preview} onChange={(e) => setPreview(e.target.checked)} />
        Vorschau zeigen
      </label>
      {preview && (
        <section aria-label="Vorschau" className="rounded-md border border-dashed border-line p-3">
          <MarkdownText text={props.text} />
        </section>
      )}
    </div>
  )
}

/** Public, or roles and areas; the server checks them again and refuses rights that lock you out. */
function AccessFields({ access, onChange }: { access: AccessTags; onChange: (value: AccessTags) => void }) {
  const toggle = (list: string[], value: string) =>
    list.includes(value) ? list.filter((item) => item !== value) : [...list, value]
  return (
    <fieldset className="space-y-1 text-sm text-ink">
      <legend className="font-medium text-ink">Wer darf lesen?</legend>
      <label className="flex items-center gap-2">
        <input
          type="checkbox"
          checked={access.public}
          onChange={(e) => onChange({ ...access, public: e.target.checked })}
        />
        Öffentlich (alle, auch Anrufer am Telefon)
      </label>
      {!access.public && (
        <div className="flex flex-wrap gap-x-4 gap-y-1">
          {Object.entries(ROLE_LABEL).map(([role, label]) => (
            <label key={role} className="flex items-center gap-1">
              <input
                type="checkbox"
                checked={access.roles.includes(role)}
                onChange={() => onChange({ ...access, roles: toggle(access.roles, role) })}
              />
              {label}
            </label>
          ))}
          {Object.entries(AREA_LABEL).map(([area, label]) => (
            <label key={area} className="flex items-center gap-1">
              <input
                type="checkbox"
                checked={access.areas.includes(area)}
                onChange={() => onChange({ ...access, areas: toggle(access.areas, area) })}
              />
              Bereich {label}
            </label>
          ))}
        </div>
      )}
    </fieldset>
  )
}

function ArticleView({ article }: { article: Article }) {
  const [editing, setEditing] = useState(false)
  const [title, setTitle] = useState(article.title)
  const [text, setText] = useState(article.text)
  const [access, setAccess] = useState<AccessTags>(article.access)
  const [archiving, setArchiving] = useState(false)
  const reload = useReloadWork()
  const navigate = useNavigate()
  // The version the page showed: if someone saved meanwhile, the server refuses (409).
  const save = useMutation({
    mutationFn: () => api.editArticle(article.id, title, text, article.version),
    onSuccess: () => setEditing(false),
    onSettled: reload,
  })
  const rights = useMutation({
    mutationFn: () => api.changeArticleAccess(article.id, access, article.version),
    onSettled: reload,
  })
  const revert = useMutation({
    mutationFn: (version: number) => api.revertArticle(article.id, version, article.version),
    onSettled: reload,
  })
  const archive = useMutation({
    mutationFn: () => api.archiveArticle(article.id, article.version),
    onSuccess: () => navigate('/wissen'),
    onSettled: reload,
  })
  const error = save.error ?? rights.error ?? revert.error ?? archive.error
  return (
    <>
      <p className="text-xs text-muted">
        Artikel · {accessLabel(article.access)} · Version {article.version}, {formatTime(article.updated_at)}
        {article.updated_by_name !== null && ` von ${article.updated_by_name}`}
      </p>
      {error !== null && <Alert>{error.message}</Alert>}
      {editing ? (
        <form
          className="mt-3 space-y-3"
          onSubmit={(event) => {
            event.preventDefault()
            save.mutate()
          }}
        >
          <TextFields title={title} text={text} onTitle={setTitle} onText={setText} />
          <div className="flex gap-3">
            <Button small type="submit" disabled={save.isPending}>
              Speichern
            </Button>
            <Button small type="button" onClick={() => setEditing(false)}>
              Abbrechen
            </Button>
          </div>
        </form>
      ) : (
        <>
          <MarkdownText text={article.text} />
          {article.may_edit_text && (
            <div className="mt-3">
              <Button small type="button" onClick={() => setEditing(true)} aria-label="Bearbeiten" title="Bearbeiten">
                <PenLine size={16} />
              </Button>
            </div>
          )}
        </>
      )}
      {article.may_manage && (
        <section className="mt-6 space-y-3 border-t border-line pt-4">
          <h3 className="font-medium text-ink">Nur für die Leitung</h3>
          <form
            className="space-y-2"
            onSubmit={(event) => {
              event.preventDefault()
              rights.mutate()
            }}
          >
            <AccessFields access={access} onChange={setAccess} />
            <Button small type="submit" disabled={rights.isPending}>
              Rechte speichern
            </Button>
          </form>
          {archiving ? (
            <p className="flex flex-wrap items-center gap-3 text-sm text-ink">
              Der Artikel verschwindet aus Seite und Suche; der Verlauf bleibt.
              <Button small type="button" disabled={archive.isPending} onClick={() => archive.mutate()}>
                Wirklich archivieren
              </Button>
              <Button small type="button" onClick={() => setArchiving(false)}>
                Abbrechen
              </Button>
            </p>
          ) : (
            <Button small type="button" onClick={() => setArchiving(true)}>
              Archivieren
            </Button>
          )}
        </section>
      )}
      <section className="mt-6 border-t border-line pt-4">
        <h3 className="font-medium text-ink">Verlauf</h3>
        <ul className="divide-y divide-line text-sm text-ink">
          {article.history.map((change) => (
            <li key={change.version} className="flex flex-wrap items-center gap-x-3 py-2">
              <span>
                Version {change.version}: {ACTION_LABEL[change.action] ?? change.action},{' '}
                {formatTime(change.changed_at)}
                {change.changed_by_name !== null && ` von ${change.changed_by_name}`}
              </span>
              {article.may_edit_text && change.version !== article.version && change.action !== 'access' && (
                <Button small type="button" disabled={revert.isPending} onClick={() => revert.mutate(change.version)}>
                  Zurück zu dieser Version
                </Button>
              )}
            </li>
          ))}
        </ul>
      </section>
    </>
  )
}

/** One document of any source; articles can be changed by those who may (decision 0047). */
export function KnowledgeDocumentPage() {
  const params = useParams()
  const source = params.source ?? ''
  const externalId = params['*'] ?? ''
  const detail = useKnowledgeDocument(source, externalId)
  const data = detail.data
  return (
    // Titles and sections come from files, tickets and editors: nothing in them stays invisible.
    <Panel title={data === undefined ? 'Wissen' : revealHidden(data.document.title).map((part) => part.text).join('')}>
      <Link to="/wissen" className="text-sm underline">
        Zurück zur Übersicht
      </Link>
      {detail.error !== null && <Alert>{detail.error.message}</Alert>}
      {detail.isPending && <p className="text-sm text-muted">Lade …</p>}
      {data?.article !== undefined && data.article !== null && (
        // A new key after every save: the form starts again from the stored state.
        <ArticleView key={data.article.version} article={data.article} />
      )}
      {data !== undefined && data.article === null && (
        <>
          <p className="text-xs text-muted">
            {SOURCE_LABEL[data.document.source] ?? data.document.source} · {accessLabel(data.document.access)} · nur
            lesbar, Stand {formatTime(data.document.synced_at)}
          </p>
          {data.sections.map((section, index) => (
            <section key={index} className="mt-3">
              <h3 className="text-sm font-medium text-ink">
                <PlainText text={section.heading.split(' > ').at(-1) ?? ''} />
              </h3>
              <p className="text-sm text-ink">
                <PlainText text={section.content} />
              </p>
            </section>
          ))}
        </>
      )}
    </Panel>
  )
}

/** A new article, only for management; the server checks the rights again. */
export function KnowledgeNewPage() {
  const [kind, setKind] = useState<Article['kind']>('article')
  const [title, setTitle] = useState('')
  const [text, setText] = useState('')
  const [access, setAccess] = useState<AccessTags>({
    public: false,
    roles: ['employee', 'management'],
    areas: ['support'],
  })
  const navigate = useNavigate()
  const reload = useReloadWork()
  const create = useMutation({
    mutationFn: () => api.createArticle({ title, text, kind, ...access }),
    onSuccess: (article) => navigate(documentPath('articles', article.id)),
    onSettled: reload,
  })
  return (
    <Panel title="Neuer Artikel">
      <form
        className="space-y-3"
        onSubmit={(event) => {
          event.preventDefault()
          create.mutate()
        }}
      >
        <p className="text-sm text-ink">Bitte nur Testdaten. Der Agent nutzt den Text für seine Antworten.</p>
        <label className="block text-sm text-ink">
          Art
          <select className={FIELD} value={kind} onChange={(event) => setKind(event.target.value as Article['kind'])}>
            <option value="article">Artikel</option>
            <option value="mail_template">Mailvorlage</option>
          </select>
        </label>
        {kind === 'mail_template' && (
          <p className="text-xs text-muted">
            Eine Mailvorlage nutzt der Agent für Mails; Platzhalter in geschweiften Klammern wie {'{Name}'} füllt er aus.
            Der Titel ist der Betreff.
          </p>
        )}
        <TextFields title={title} text={text} onTitle={setTitle} onText={setText} />
        <AccessFields access={access} onChange={setAccess} />
        {create.error !== null && <Alert>{create.error.message}</Alert>}
        <Button small type="submit" disabled={create.isPending}>
          Anlegen
        </Button>
      </form>
    </Panel>
  )
}
