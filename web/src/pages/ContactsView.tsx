import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Search } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { api, type ContactEntry, type ContactLevel, type Contacts, type CustomerOption } from '../api/client'
import { Alert, Button } from '../components/ui'
import { ButtonGroup, GroupButton, ListCard } from '../work/components'
import { formatTime } from '../work/labels'
import { FIELD, INPUT, LABEL, LIST_TITLE, SMALL_ACTION } from '../work/styles'

const LEVELS: [ContactLevel, string, string][] = [
  ['blocked', 'Gesperrt', 'Die KI beantwortet keine Mail; ein Mensch übernimmt.'],
  ['public', 'Nur Öffentliches', 'Nur öffentliches Wissen, wie am Telefon. Gilt auch für alle Absender ohne Eintrag.'],
  [
    'own',
    'Eigene Vorgänge',
    'Dazu Tickets, Stammdaten und Mails genau dieses Kunden, wenn das Postfach den Absender bestätigt. Sonst gilt „Nur Öffentliches“.',
  ],
]

function levelLabel(level: ContactLevel | null): string {
  return LEVELS.find(([key]) => key === level)?.[1] ?? '–'
}

const ACTION: Record<string, string> = { create: 'angelegt', update: 'geändert', delete: 'gelöscht' }

/** Chooses a customer of the current CRM by name; the choice, not the typed text, counts. */
function CustomerPicker({ chosen, onChoose }: { chosen: CustomerOption | null; onChoose: (c: CustomerOption | null) => void }) {
  const [query, setQuery] = useState('')
  const search = useMutation({ mutationFn: (text: string) => api.customers(text) })
  return (
    <div className="space-y-2">
      <label className={LABEL}>
        Kunde im CRM
        <span className="mt-1 flex gap-2">
          <input
            className={FIELD}
            value={query}
            maxLength={100}
            placeholder="Name, mindestens zwei Zeichen"
            onChange={(event) => setQuery(event.target.value)}
          />
          <button
            type="button"
            className={SMALL_ACTION}
            disabled={query.trim().length < 2 || search.isPending}
            onClick={() => search.mutate(query.trim())}
          >
            <Search size={15} />
            Suchen
          </button>
        </span>
      </label>
      {search.isError && <Alert>{search.error.message}</Alert>}
      {search.data !== undefined && search.data.length === 0 && <p className="text-xs text-muted">Kein Kunde gefunden.</p>}
      {search.data !== undefined && search.data.length > 0 && (
        <ButtonGroup label="Gefundene Kunden">
          {search.data.map((customer) => (
            <GroupButton
              key={customer.id}
              pressed={chosen?.id === customer.id}
              className="px-3 py-1.5 text-sm"
              onClick={() => onChoose(customer)}
            >
              {customer.name} ({customer.id})
            </GroupButton>
          ))}
        </ButtonGroup>
      )}
      {chosen !== null && (
        <p className="text-sm text-ink">
          Gewählt: {chosen.name} ({chosen.id})
        </p>
      )}
    </div>
  )
}

/** A new entry, or the level of an existing one; the address or domain itself stays. */
function ContactForm({ entry, onDone }: { entry?: ContactEntry; onDone: () => void }) {
  const client = useQueryClient()
  const [pattern, setPattern] = useState('')
  const [level, setLevel] = useState<ContactLevel>(entry?.level ?? 'public')
  const [customer, setCustomer] = useState<CustomerOption | null>(
    entry?.customer_id ? { id: entry.customer_id, name: entry.customer_name ?? entry.customer_id } : null,
  )
  const save = useMutation({
    mutationFn: (): Promise<Contacts> => {
      const customerId = level === 'own' ? (customer?.id ?? null) : null
      return entry === undefined
        ? api.createContact({ pattern, level, customer_id: customerId })
        : api.updateContact(entry.id, { level, customer_id: customerId, version: entry.version })
    },
    onSuccess: (data) => {
      client.setQueryData(['contacts'], data)
      onDone()
    },
  })
  const submit = (event: FormEvent) => {
    event.preventDefault()
    save.mutate()
  }
  const hint = LEVELS.find(([key]) => key === level)?.[2]
  return (
    <form className="space-y-3" onSubmit={submit}>
      {entry === undefined ? (
        <label className={LABEL}>
          Adresse oder Domain
          <input
            className={INPUT}
            value={pattern}
            maxLength={254}
            required
            placeholder="name@kunde.de oder kunde.de"
            onChange={(event) => setPattern(event.target.value)}
          />
        </label>
      ) : (
        <p className="text-sm text-ink">{entry.pattern}</p>
      )}
      <ButtonGroup label="Stufe">
        {LEVELS.map(([key, label]) => (
          <GroupButton key={key} pressed={level === key} className="px-3 py-1.5 text-sm" onClick={() => setLevel(key)}>
            {label}
          </GroupButton>
        ))}
      </ButtonGroup>
      {hint !== undefined && <p className="text-xs text-muted">{hint}</p>}
      {level === 'own' && <CustomerPicker chosen={customer} onChoose={setCustomer} />}
      {save.isError && <Alert>{save.error.message}</Alert>}
      <div className="flex gap-2">
        <Button small type="submit" disabled={save.isPending || (level === 'own' && customer === null)}>
          Speichern
        </Button>
        <button type="button" className={SMALL_ACTION} onClick={onDone}>
          Abbrechen
        </button>
      </div>
    </form>
  )
}

function ContactItem({ entry }: { entry: ContactEntry }) {
  const client = useQueryClient()
  const [editing, setEditing] = useState(false)
  const remove = useMutation({
    mutationFn: () => api.deleteContact(entry.id, entry.version),
    onSuccess: (data) => client.setQueryData(['contacts'], data),
  })
  return (
    <ListCard>
      {editing ? (
        <ContactForm entry={entry} onDone={() => setEditing(false)} />
      ) : (
        <div className="flex flex-wrap items-start gap-2">
          <span className={LIST_TITLE}>
            {entry.pattern}
            <span className="block text-xs font-normal text-muted">
              {levelLabel(entry.level)}
              {entry.customer_id !== null && ` · ${entry.customer_name ?? ''} (${entry.customer_id})`}
              {' · '}
              {formatTime(entry.changed_at)}
              {entry.changed_by_name !== null && `, ${entry.changed_by_name}`}
            </span>
          </span>
          <button type="button" className={SMALL_ACTION} onClick={() => setEditing(true)}>
            Ändern
          </button>
          <button type="button" className={SMALL_ACTION} disabled={remove.isPending} onClick={() => remove.mutate()}>
            Löschen
          </button>
          {remove.isError && <Alert>{remove.error.message}</Alert>}
        </div>
      )}
    </ListCard>
  )
}

/** Contacts with levels (decision 0063): what the agent may use when it answers a mail. */
export function ContactsView() {
  const contacts = useQuery({ queryKey: ['contacts'], queryFn: api.contacts })
  const [adding, setAdding] = useState(false)
  if (contacts.isError) return <Alert>{contacts.error.message}</Alert>
  if (contacts.data === undefined) return <p className="text-sm text-muted">Wird geladen …</p>
  return (
    <div className="space-y-6">
      <p className="text-sm text-muted">
        Hier legst du fest, was die KI beim Beantworten einer Mail nutzen darf. Die genaue Adresse gilt vor ihrer
        Domain. Wer keinen Eintrag hat, bekommt nur öffentliches Wissen.
      </p>
      {adding ? (
        <ContactForm onDone={() => setAdding(false)} />
      ) : (
        <button type="button" className={SMALL_ACTION} onClick={() => setAdding(true)}>
          Neuer Eintrag
        </button>
      )}
      {contacts.data.entries.length === 0 ? (
        <p className="text-sm text-muted">Noch keine Einträge.</p>
      ) : (
        <ul className="space-y-1" aria-label="Kontakte">
          {contacts.data.entries.map((entry) => (
            <ContactItem key={entry.id} entry={entry} />
          ))}
        </ul>
      )}
      {contacts.data.history.length > 0 && (
        <section aria-label="Verlauf">
          <h2 className="mb-2 text-sm font-medium text-ink">Verlauf</h2>
          <ul className="space-y-1 text-xs text-muted">
            {contacts.data.history.map((change) => (
              <li key={change.id}>
                {formatTime(change.changed_at)} · {change.pattern} {ACTION[change.action] ?? change.action}
                {change.action === 'update' && `: ${levelLabel(change.old_level)} → ${levelLabel(change.new_level)}`}
                {change.action === 'create' && `: ${levelLabel(change.new_level)}`}
                {change.changed_by_name !== null && ` · ${change.changed_by_name}`}
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}
