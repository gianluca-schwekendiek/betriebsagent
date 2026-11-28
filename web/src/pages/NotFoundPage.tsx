import { Link } from 'react-router'
import { Card } from '../components/ui'

export function NotFoundPage() {
  return (
    <Card title="Seite nicht gefunden">
      <Link className="text-sm underline" to="/">
        Zur Startseite
      </Link>
    </Card>
  )
}
