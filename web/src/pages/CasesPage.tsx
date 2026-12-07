import { useState, type ReactNode } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { api } from '../api/client'
import { Composer, SideLayout } from '../work/chatframe'
import { InfoTip, PlainText, StatusIcon } from '../work/components'
import { CASE_ICON, CASE_STATUS, CASE_TONE, formatTime } from '../work/labels'
import { useCases } from '../work/queries'
import { CasePage } from './CasePage'

/** All cases of the person's areas, newest first; the open one is marked. */
function CaseList({ current }: { current?: string | undefined }) {
  const cases = useCases()
  return (
    <>
      {cases.error !== null && <p className="px-1 text-xs text-muted">{cases.error.message}</p>}
      {cases.isPending && <p className="px-1 text-sm text-muted">Lade …</p>}
      {cases.data?.length === 0 && <p className="px-1 text-sm text-muted">Noch keine Vorgänge.</p>}
      <ul className="flex flex-col gap-0.5">
        {cases.data?.map((item) => (
          // The link carries only the title as its name, as in the list before (decision 0051).
          <li
            key={item.id}
            className={`flex items-start gap-2 rounded-md px-3 py-2 ${item.id === current ? 'bg-raised' : 'hover:bg-raised'}`}
          >
            <StatusIcon tone={CASE_TONE[item.status]} icon={CASE_ICON[item.status]} label={CASE_STATUS[item.status]} />
            <span className="min-w-0 flex-1">
              <Link
                to={`/vorgaenge/${item.id}`}
                aria-current={item.id === current ? 'page' : undefined}
                className="block truncate text-sm text-ink"
              >
                <PlainText text={item.title} />
              </Link>
              <span className="block text-xs text-muted">{formatTime(item.created_at)}</span>
            </span>
          </li>
        ))}
      </ul>
    </>
  )
}

/** The list of cases on the left, the content on the right (decision 0051, 07.12.2026). */
function CasesLayout({ current, children }: { current?: string | undefined; children: ReactNode }) {
  return (
    <SideLayout name="cases" title="Vorgänge" list={<CaseList current={current} />}>
      {children}
    </SideLayout>
  )
}

/** Starts a test run (task support). Ticket triage runs in the chat on /chat and in Slack. */
function NewRequest() {
  const navigate = useNavigate()
  const [model, setModel] = useState<string | null>(null)
  return (
    <section className="flex min-h-0 flex-1 flex-col">
      <header className="px-1 pb-2">
        <h1 className="text-base font-semibold">Testanfrage an die KI</h1>
      </header>
      <div className="flex min-h-0 flex-1 flex-col justify-end overflow-y-auto">
        {/* A div, not a p: the info tip is a <details> element. */}
        <div className="mx-auto w-full max-w-3xl px-2 pb-4 text-sm text-ink">
          Ein KI-Assistent bearbeitet die Anfrage. Bitte nur Testdaten eingeben.{' '}
          <InfoTip>
            Er kann Testsysteme lesen und ein Ticket vorschlagen. Angelegt wird es erst nach einer Freigabe. Jede
            Anfrage wird ein eigener Vorgang.
          </InfoTip>
        </div>
      </div>
      <Composer
        label="Anfrage"
        placeholder="Neue Testanfrage …"
        sendLabel="Anfrage senden"
        disabled={false}
        task="support"
        model={model}
        onModel={setModel}
        send={async (requestId, text, chosen) => {
          const created = await api.createCase(requestId, text, chosen)
          await navigate(`/vorgaenge/${created.id}`)
        }}
      />
    </section>
  )
}

export function CasesPage() {
  return (
    <CasesLayout>
      <NewRequest />
    </CasesLayout>
  )
}

/** An open case: its page stays as it is, with the list beside it. */
export function CaseView() {
  const { id = '' } = useParams()
  return (
    <CasesLayout current={id}>
      <div className="min-h-0 flex-1 overflow-y-auto">
        <CasePage />
      </div>
    </CasesLayout>
  )
}
