import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router'
import { api } from '../api/client'
import { SESSION_KEY, useSession } from '../auth/session'
import { Alert, Button, Card } from '../components/ui'

const ROLE_NAMES: Record<string, string> = {
  employee: 'Mitarbeiter',
  accounting: 'Buchhaltung',
  management: 'Leitung',
}
const AREA_NAMES: Record<string, string> = { support: 'Support', finance: 'Finanzen' }

export function HomePage() {
  const session = useSession()
  const queryClient = useQueryClient()
  // No manual redirect: RequireStage sends the user to /login once the stage is "anonymous".
  // If logout fails, the session stays valid and the error is shown instead.
  const logout = useMutation({
    mutationFn: api.logout,
    onSettled: () => queryClient.invalidateQueries({ queryKey: SESSION_KEY }),
  })
  const user = session.data?.user

  return (
    <Card title={user ? `Willkommen, ${user.display_name}` : 'Willkommen'}>
      {user && (
        <dl className="mb-4 space-y-1 text-sm text-slate-700">
          <div>
            <dt className="inline font-medium">Rollen: </dt>
            <dd className="inline">{user.roles.map((r) => ROLE_NAMES[r] ?? r).join(', ')}</dd>
          </div>
          <div>
            <dt className="inline font-medium">Bereiche: </dt>
            <dd className="inline">{user.areas.map((a) => AREA_NAMES[a] ?? a).join(', ')}</dd>
          </div>
        </dl>
      )}
      <ul className="mb-4 space-y-1 text-sm">
        <li>
          <Link className="underline" to="/chat">
            Mit der KI chatten
          </Link>
        </li>
        <li>
          <Link className="underline" to="/freigaben">
            Freigaben prüfen
          </Link>
        </li>
        <li>
          <Link className="underline" to="/vorgaenge">
            Testanfrage senden und Vorgänge ansehen
          </Link>
        </li>
        {user?.areas.includes('finance') && (
          <li>
            <Link className="underline" to="/rechnungen">
              Eingangsrechnungen
            </Link>
          </li>
        )}
      </ul>
      {logout.isError && <Alert>{logout.error.message}</Alert>}
      <Button onClick={() => logout.mutate()} disabled={logout.isPending}>
        Abmelden
      </Button>
    </Card>
  )
}
