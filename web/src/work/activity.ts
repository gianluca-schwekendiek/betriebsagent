import { useEffect, useState } from 'react'

/** Design value: without input for this long, the pages stop asking for new data. */
export const PAUSE_MS = 5 * 60 * 1000

// Not pointermove: it is not certain that browsers only report real movements.
const INPUT_EVENTS = ['keydown', 'pointerdown', 'touchstart', 'wheel'] as const

/**
 * Whether there was input recently. Every request extends the session, so requests without input
 * would prevent the automatic logout.
 */
export function useIsActive(): boolean {
  const [isActive, setIsActive] = useState(true)
  useEffect(() => {
    const startTimer = () => setTimeout(() => setIsActive(false), PAUSE_MS)
    let timer = startTimer()
    const onInput = () => {
      clearTimeout(timer)
      timer = startTimer()
      setIsActive(true)
    }
    for (const name of INPUT_EVENTS) window.addEventListener(name, onInput, { passive: true })
    return () => {
      clearTimeout(timer)
      for (const name of INPUT_EVENTS) window.removeEventListener(name, onInput)
    }
  }, [])
  return isActive
}
