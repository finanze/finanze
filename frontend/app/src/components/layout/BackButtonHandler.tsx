import { useEffect, useRef } from "react"
import { useLocation, useNavigate } from "react-router-dom"
import { useModalRegistry } from "@/context/ModalRegistryContext"
import { canNavigateBack } from "@/lib/mobile/backNavigation"
import { isAndroid } from "@/lib/platform"

export function BackButtonHandler() {
  const navigate = useNavigate()
  const location = useLocation()
  const { dismissTop } = useModalRegistry()
  const locationRef = useRef(location)
  locationRef.current = location
  const navigateRef = useRef(navigate)
  navigateRef.current = navigate

  useEffect(() => {
    if (!isAndroid()) return

    let cleanup: (() => void) | undefined
    let mounted = true

    import("@capacitor/app").then(({ App }) => {
      if (!mounted) return

      const listener = App.addListener("backButton", () => {
        if (dismissTop()) return
        const { pathname, state } = locationRef.current
        if (canNavigateBack(pathname, state)) {
          navigateRef.current(-1)
          return
        }
        App.minimizeApp()
      })

      cleanup = () => {
        listener.then(l => l.remove())
      }
    })

    return () => {
      mounted = false
      cleanup?.()
    }
  }, [dismissTop])

  return null
}
