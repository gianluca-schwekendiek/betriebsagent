import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { api, ApiError } from '../api/client'
import { SESSION_KEY } from '../auth/session'
import { useIsActive } from './activity'
import { WORK_KEY } from './keys'
import { LIVE_SAFETY_MS, useLiveConnected } from './liveState'

/** Without a live connection the pages ask for new data regularly (decision 0026). */
export const POLL_MS = 5000

// gcTime 0: nothing stays in memory after leaving a page, for example for the next user.
const FRESH = { staleTime: 0, gcTime: 0 } as const
const NO_ACCESS = [401, 403, 404]

/** Without access, only the error remains: earlier data must no longer be shown. */
function useWork<T>(key: readonly string[], queryFn: () => Promise<T>) {
  const queryClient = useQueryClient()
  // After a pause, the next input loads new data immediately.
  const enabled = useIsActive()
  // Live messages reload at once (decision 0040); polling stays as a slow safety net.
  const refetchInterval = useLiveConnected() ? LIVE_SAFETY_MS : POLL_MS
  const query = useQuery({ queryKey: [...WORK_KEY, ...key], queryFn, enabled, refetchInterval, ...FRESH })
  const status = query.error instanceof ApiError ? query.error.status : 0
  useEffect(() => {
    // The session has ended: RequireStage leads to the login page.
    if (status === 401) void queryClient.invalidateQueries({ queryKey: SESSION_KEY })
  }, [status, queryClient])
  return {
    data: NO_ACCESS.includes(status) ? undefined : query.data,
    error: query.error,
    isPending: query.isPending,
  }
}

export function useApprovals(scope: 'open' | 'all') {
  return useWork(['approvals', scope], () => api.approvals(scope))
}

export function useApproval(id: string) {
  return useWork(['approval', id], () => api.approval(id))
}

export function useDashboardLayout() {
  return useWork(['dashboard-layout'], api.dashboardLayout)
}

export function useDashboardHistory(days: number) {
  return useWork(['dashboard-history', String(days)], () => api.dashboardHistory(days))
}

export function useModelUsage(days: number) {
  return useWork(['dashboard-models', String(days)], () => api.modelUsage(days))
}

export function useTaskCosts(days: number) {
  return useWork(['dashboard-task-costs', String(days)], () => api.taskCosts(days))
}

export function useApprovalBalance(days: number) {
  return useWork(['dashboard-approvals', String(days)], () => api.approvalBalance(days))
}

export function useCases() {
  return useWork(['cases'], api.cases)
}

export function useCase(id: string) {
  return useWork(['case', id], () => api.case(id))
}

export function useConversations() {
  return useWork(['conversations'], api.conversations)
}

export function useConversation(id: string) {
  return useWork(['conversation', id], () => api.conversation(id))
}

export function useSlackLink() {
  return useWork(['slack-link'], api.slackLink)
}

export function useOverview() {
  return useWork(['overview'], api.overview)
}

export function useKnowledgeStatus() {
  return useWork(['knowledge-status'], api.knowledgeStatus)
}

export function usePipelines() {
  return useWork(['pipelines'], api.pipelines)
}

export function useConnectionTemplates() {
  return useWork(['connection-templates'], api.connectionTemplates)
}

export function useConnections() {
  return useWork(['connections'], api.connections)
}

export function useBenchmarkRuns() {
  return useWork(['benchmark-runs'], api.benchmarkRuns)
}

export function useBenchmarkRun(id: string) {
  return useWork(['benchmark-run', id], () => api.benchmarkRun(id))
}

export function useInvoices() {
  return useWork(['invoices'], api.invoices)
}

export function useInvoice(caseId: string, enabled: boolean) {
  return useWork(['invoice', caseId, String(enabled)], () =>
    enabled ? api.invoice(caseId) : Promise.resolve(null),
  )
}

/** The expense accounts a booking may use; loaded when the form opens, not polled. */
export function useInvoiceOptions() {
  return useQuery({ queryKey: [...WORK_KEY, 'invoice-options'], queryFn: api.invoiceOptions, staleTime: 0, gcTime: 0 })
}

/** The models a person may choose (decision 0054); they change only with a restart, so not polled. */
export function useModels() {
  return useQuery({ queryKey: [...WORK_KEY, 'models'], queryFn: api.models, staleTime: 60_000, gcTime: 0 })
}

/** What the change forms may offer; loaded when a form opens, not polled. */
export function useTicketOptions() {
  return useQuery({ queryKey: [...WORK_KEY, 'ticket-options'], queryFn: api.ticketOptions, staleTime: 0, gcTime: 0 })
}

/** The knowledge the person may read (decision 0047); loaded on demand, not polled, so typing stays calm. */
export function useKnowledgeDocuments(query: string, source: string) {
  return useQuery({
    queryKey: [...WORK_KEY, 'knowledge-documents', query, source],
    queryFn: () => api.knowledgeDocuments(query, source),
    staleTime: 0,
    gcTime: 0,
  })
}

export function useKnowledgeDocument(source: string, externalId: string) {
  return useQuery({
    queryKey: [...WORK_KEY, 'knowledge-document', source, externalId],
    queryFn: () => api.knowledgeDocument(source, externalId),
    staleTime: 0,
    gcTime: 0,
  })
}

/** Operating settings and their history, only for admins; loaded when the page opens, not polled. */
export function useConfig() {
  return useQuery({ queryKey: [...WORK_KEY, 'config'], queryFn: api.config, staleTime: 0, gcTime: 0 })
}

export function useConfigHistory() {
  return useQuery({ queryKey: [...WORK_KEY, 'config-history'], queryFn: api.configHistory, staleTime: 0, gcTime: 0 })
}

/** Reloads everything after an own action, also after a conflict. */
export function useReloadWork(): () => Promise<void> {
  const queryClient = useQueryClient()
  return () => queryClient.invalidateQueries({ queryKey: WORK_KEY })
}
