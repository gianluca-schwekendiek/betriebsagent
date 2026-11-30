import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../api/client'

/** The pages ask for new data regularly; live updates follow in milestone 8. */
export const POLL_MS = 5000

const POLLING = { refetchInterval: POLL_MS, staleTime: 0 } as const
const WORK_KEY = ['work'] as const

export function useApprovals(scope: 'open' | 'all') {
  return useQuery({
    queryKey: [...WORK_KEY, 'approvals', scope],
    queryFn: () => api.approvals(scope),
    ...POLLING,
  })
}

export function useApproval(id: string) {
  return useQuery({ queryKey: [...WORK_KEY, 'approval', id], queryFn: () => api.approval(id), ...POLLING })
}

export function useCases() {
  return useQuery({ queryKey: [...WORK_KEY, 'cases'], queryFn: api.cases, ...POLLING })
}

export function useCase(id: string) {
  return useQuery({ queryKey: [...WORK_KEY, 'case', id], queryFn: () => api.case(id), ...POLLING })
}

/** Reloads everything after an own action, also after a conflict. */
export function useReloadWork(): () => Promise<void> {
  const queryClient = useQueryClient()
  return () => queryClient.invalidateQueries({ queryKey: WORK_KEY })
}
