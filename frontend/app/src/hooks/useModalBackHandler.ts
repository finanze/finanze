import { useEffect, useId, useRef } from "react"
import { useIsPresent } from "framer-motion"
import { useModalRegistry } from "@/context/ModalRegistryContext"

/**
 * Lets the Android back gesture dismiss an open layer. Layers are dismissed in
 * the reverse order they opened, so `onClose` must do what the close button
 * does, confirmations included.
 */
export function useModalBackHandler(isOpen: boolean, onClose: () => void) {
  const { register } = useModalRegistry()
  const id = useId()
  const isPresent = useIsPresent()
  const isActive = isOpen && isPresent
  const onCloseRef = useRef(onClose)
  onCloseRef.current = onClose

  useEffect(() => {
    if (!isActive) return
    return register(id, () => onCloseRef.current())
  }, [isActive, register, id])
}
