import { useModalBackHandler } from "@/hooks/useModalBackHandler"

const keepOpen = () => {}

/** Makes the back gesture do nothing while a layer is busy and cannot close. */
export function useModalBackLock(isLocked: boolean) {
  useModalBackHandler(isLocked, keepOpen)
}
