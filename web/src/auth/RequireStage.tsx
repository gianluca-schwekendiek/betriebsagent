import type { ReactNode } from 'react'
import { Navigate } from 'react-router'
import type { Stage } from '../api/client'
import { pathForStage, useSession } from './session'

export function RequireStage({ stage, children }: { stage: Stage; children: ReactNode }) {
  const session = useSession()
  if (session.isPending) return <p className="p-6 text-muted">Lade …</p>
  if (session.isError) {
    return (
      <p role="alert" className="p-6 text-err">
        Die Sitzung konnte nicht geladen werden.
      </p>
    )
  }
  if (session.data.stage !== stage) {
    // A cached stage may be outdated (e.g. right after login): wait for the refetch first.
    if (session.isFetching) return <p className="p-6 text-muted">Lade …</p>
    return <Navigate to={pathForStage(session.data.stage)} replace />
  }
  return children
}
