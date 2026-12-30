import { RefreshCw } from "lucide-react"

import { Button } from "@/components/ui/Button"
import { useI18n } from "@/i18n"
import { cn } from "@/lib/utils"

interface UpdateButtonProps {
  label: string
  isUpdating: boolean
  disabled: boolean
  onClick: () => void
}

export function UpdateButton({
  label,
  isUpdating,
  disabled,
  onClick,
}: UpdateButtonProps) {
  const { t } = useI18n()

  return (
    <Button
      type="button"
      variant="outline"
      size="sm"
      className="shrink-0"
      disabled={disabled}
      aria-busy={isUpdating}
      onClick={onClick}
    >
      <RefreshCw className={cn("mr-2 h-4 w-4", isUpdating && "animate-spin")} />
      {isUpdating ? t.exposure.update.updating : label}
    </Button>
  )
}
