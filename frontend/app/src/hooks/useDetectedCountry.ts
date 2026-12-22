import { useEffect, useState } from "react"
import { detectCountry, type DetectedCountry } from "@/lib/deviceCountry"

export function useDetectedCountry(): DetectedCountry | null {
  const [country, setCountry] = useState<DetectedCountry | null>(null)

  useEffect(() => {
    let isCurrent = true
    void detectCountry().then(detected => {
      if (isCurrent) setCountry(detected)
    })
    return () => {
      isCurrent = false
    }
  }, [])

  return country
}
