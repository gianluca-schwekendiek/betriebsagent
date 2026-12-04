import { createContext, useContext } from 'react'

/** With a live connection the pages still reload now and then, in case a message was missed. */
export const LIVE_SAFETY_MS = 30_000
/** Close code of the server when the session has ended (decision 0040). */
export const SESSION_ENDED = 4401

export const LiveContext = createContext(false)

/** Whether the live connection is open; without it the pages poll as before (decision 0026). */
export function useLiveConnected(): boolean {
  return useContext(LiveContext)
}
