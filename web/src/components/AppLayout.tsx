import { Outlet } from 'react-router'

export function AppLayout() {
  return (
    <div className="flex min-h-screen flex-col bg-slate-50">
      <header className="border-b border-slate-200 bg-white px-6 py-3 font-semibold">Business-Agent</header>
      <main className="flex-1 px-4">
        <Outlet />
      </main>
      <footer className="px-6 py-3 text-xs text-slate-500">
        Hinweis: Dieser Arbeitsbereich enthält KI-Funktionen. Antworten des Agenten erzeugt eine KI.
      </footer>
    </div>
  )
}
