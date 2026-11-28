import { useQuery } from '@tanstack/react-query'
import { api, setCsrfToken, type SessionState, type Stage } from '../api/client'

export const SESSION_KEY = ['session'] as const

export function useSession() {
  return useQuery({
    queryKey: SESSION_KEY,
    queryFn: async (): Promise<SessionState> => {
      const state = await api.session()
      setCsrfToken(state.csrf_token)
      return state
    },
  })
}

export function pathForStage(stage: Stage): string {
  switch (stage) {
    case 'authenticated':
      return '/'
    case 'totp_required':
      return '/login/verify'
    case 'totp_setup_required':
      return '/login/setup'
    case 'anonymous':
      return '/login'
  }
}
