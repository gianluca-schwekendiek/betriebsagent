import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useState, type ReactNode } from 'react'
import { SESSION_KEY } from '../auth/session'
import { useIsActive } from './activity'
import { WORK_KEY } from './keys'
import { LiveContext, SESSION_ENDED } from './liveState'

const RETRY_MS = [1000, 2000, 5000, 10_000, 30_000]

/**
 * Opens the live connection while the user is active. A message carries no content: it only
 * makes the pages reload through the normal API, which checks the rights.
 */
export function LiveUpdates({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const active = useIsActive()
  const [connected, setConnected] = useState(false)

  useEffect(() => {
    if (!active) return
    let socket: WebSocket | undefined
    let retry: ReturnType<typeof setTimeout> | undefined
    let attempt = 0
    let stopped = false
    const connect = () => {
      const scheme = window.location.protocol === 'https:' ? 'wss' : 'ws'
      socket = new WebSocket(`${scheme}://${window.location.host}/api/live`)
      socket.onopen = () => {
        attempt = 0
        setConnected(true)
      }
      socket.onmessage = (event: MessageEvent<unknown>) => {
        if (typeof event.data === 'string' && event.data.includes('"changed"')) {
          void queryClient.invalidateQueries({ queryKey: WORK_KEY })
        }
      }
      socket.onclose = (event: CloseEvent) => {
        setConnected(false)
        if (stopped) return
        if (event.code === SESSION_ENDED) {
          // RequireStage leads to the login page.
          void queryClient.invalidateQueries({ queryKey: SESSION_KEY })
          return
        }
        retry = setTimeout(connect, RETRY_MS[Math.min(attempt, RETRY_MS.length - 1)])
        attempt += 1
      }
    }
    connect()
    return () => {
      stopped = true
      clearTimeout(retry)
      socket?.close()
      setConnected(false)
    }
  }, [active, queryClient])

  return <LiveContext.Provider value={connected}>{children}</LiveContext.Provider>
}
