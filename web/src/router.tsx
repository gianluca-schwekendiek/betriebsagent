import type { ReactNode } from 'react'
import { createBrowserRouter, type RouteObject } from 'react-router'
import { RequireStage } from './auth/RequireStage'
import { AppLayout } from './components/AppLayout'
import { ApprovalPage } from './pages/ApprovalPage'
import { ApprovalsPage } from './pages/ApprovalsPage'
import { BenchmarkPage } from './pages/BenchmarkPage'
import { BenchmarkRunPage } from './pages/BenchmarkRunPage'
import { CasesPage, CaseView } from './pages/CasesPage'
import { ChatPage, ConversationPage } from './pages/ChatPage'
import { HomePage } from './pages/HomePage'
import { InvoicesPage } from './pages/InvoicesPage'
import { MailPage } from './pages/MailPage'
import { KnowledgeDocumentPage, KnowledgeNewPage } from './pages/KnowledgeDocumentPage'
import { KnowledgePage } from './pages/KnowledgePage'
import { LoginPage } from './pages/LoginPage'
import { NotFoundPage } from './pages/NotFoundPage'
import { PasswordPage } from './pages/PasswordPage'
import { PipelinesPage } from './pages/PipelinesPage'
import { SettingsPage } from './pages/SettingsPage'
import { TotpSetupPage } from './pages/TotpSetupPage'
import { TotpVerifyPage } from './pages/TotpVerifyPage'

function signedIn(page: ReactNode) {
  return <RequireStage stage="authenticated">{page}</RequireStage>
}

export const routes: RouteObject[] = [
  {
    element: <AppLayout />,
    children: [
      { path: '/login', element: <LoginPage /> },
      {
        path: '/login/setup',
        element: (
          <RequireStage stage="totp_setup_required">
            <TotpSetupPage />
          </RequireStage>
        ),
      },
      {
        path: '/login/verify',
        element: (
          <RequireStage stage="totp_required">
            <TotpVerifyPage />
          </RequireStage>
        ),
      },
      { path: '/', element: signedIn(<HomePage />) },
      { path: '/chat', element: signedIn(<ChatPage />) },
      { path: '/chat/:id', element: signedIn(<ConversationPage />) },
      { path: '/freigaben', element: signedIn(<ApprovalsPage />) },
      { path: '/freigaben/:id', element: signedIn(<ApprovalPage />) },
      { path: '/vorgaenge', element: signedIn(<CasesPage />) },
      { path: '/vorgaenge/:id', element: signedIn(<CaseView />) },
      { path: '/rechnungen', element: signedIn(<InvoicesPage />) },
      { path: '/mail', element: signedIn(<MailPage />) },
      { path: '/wissen', element: signedIn(<KnowledgePage />) },
      { path: '/wissen/neu', element: signedIn(<KnowledgeNewPage />) },
      // File IDs contain folders: the rest of the path is the ID.
      { path: '/wissen/:source/*', element: signedIn(<KnowledgeDocumentPage />) },
      { path: '/pipelines', element: signedIn(<PipelinesPage />) },
      { path: '/benchmark', element: signedIn(<BenchmarkPage />) },
      { path: '/einstellungen', element: signedIn(<SettingsPage />) },
      { path: '/passwort', element: signedIn(<PasswordPage />) },
      { path: '/benchmark/:id', element: signedIn(<BenchmarkRunPage />) },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
]

export const router = createBrowserRouter(routes)
