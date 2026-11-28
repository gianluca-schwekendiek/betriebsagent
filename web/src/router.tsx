import { createBrowserRouter, type RouteObject } from 'react-router'
import { RequireStage } from './auth/RequireStage'
import { AppLayout } from './components/AppLayout'
import { HomePage } from './pages/HomePage'
import { LoginPage } from './pages/LoginPage'
import { NotFoundPage } from './pages/NotFoundPage'
import { TotpSetupPage } from './pages/TotpSetupPage'
import { TotpVerifyPage } from './pages/TotpVerifyPage'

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
      {
        path: '/',
        element: (
          <RequireStage stage="authenticated">
            <HomePage />
          </RequireStage>
        ),
      },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
]

export const router = createBrowserRouter(routes)
