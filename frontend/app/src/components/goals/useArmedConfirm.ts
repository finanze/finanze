import { useCallback, useEffect, useRef, useState } from "react"

const ARMED_MS = 3000

// Destructive actions run on a second tap within a few seconds of the first
export function useArmedConfirm() {
  const [armed, setArmed] = useState(false)
  const timer = useRef<number | undefined>(undefined)

  useEffect(() => () => window.clearTimeout(timer.current), [])

  const confirm = useCallback(
    (action: () => void) => {
      window.clearTimeout(timer.current)
      if (armed) {
        setArmed(false)
        action()
        return
      }
      setArmed(true)
      timer.current = window.setTimeout(() => setArmed(false), ARMED_MS)
    },
    [armed],
  )

  return { armed, confirm }
}
