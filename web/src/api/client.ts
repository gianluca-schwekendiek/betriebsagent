export type Stage = 'anonymous' | 'totp_required' | 'totp_setup_required' | 'authenticated'

export interface SessionUser {
  id: string
  email: string
  display_name: string
  roles: string[]
  areas: string[]
}

export interface SessionState {
  stage: Stage
  csrf_token: string | null
  user: SessionUser | null
}

export interface TotpSetup {
  otpauth_uri: string
  secret: string
  qr_svg_data_uri: string
}

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

let csrfToken: string | null = null

export function setCsrfToken(token: string | null): void {
  csrfToken = token
}

async function request<T>(path: string, method: 'GET' | 'POST' = 'GET', body?: unknown): Promise<T> {
  const headers = new Headers({ Accept: 'application/json' })
  if (body !== undefined) headers.set('Content-Type', 'application/json')
  if (method !== 'GET' && csrfToken !== null) headers.set('X-CSRF-Token', csrfToken)
  const init: RequestInit = { method, headers, credentials: 'same-origin' }
  if (body !== undefined) init.body = JSON.stringify(body)

  const response = await fetch(path, init)
  if (!response.ok) {
    let message = `Fehler ${response.status}`
    try {
      const data: unknown = await response.json()
      if (typeof data === 'object' && data !== null && 'detail' in data && typeof data.detail === 'string') {
        message = data.detail
      }
    } catch {
      // response without JSON body
    }
    throw new ApiError(response.status, message)
  }
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

export const api = {
  session: () => request<SessionState>('/api/auth/session'),
  login: (email: string, password: string) =>
    request<{ stage: Stage }>('/api/auth/login', 'POST', { email, password }),
  startTotpSetup: () => request<TotpSetup>('/api/auth/totp/setup', 'POST'),
  confirmTotp: (code: string) =>
    request<{ stage: Stage; recovery_codes: string[] }>('/api/auth/totp/confirm', 'POST', { code }),
  verifyTotp: (input: { code: string } | { recovery_code: string }) =>
    request<{ stage: Stage }>('/api/auth/totp/verify', 'POST', input),
  logout: () => request<undefined>('/api/auth/logout', 'POST'),
}
