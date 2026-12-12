import { useModalBackHandler } from "@/hooks/useModalBackHandler"

// Mount only while the layer is open so the Android back button closes it first
export function BackButtonClose({ onClose }: { onClose: () => void }) {
  useModalBackHandler(true, onClose)
  return null
}
