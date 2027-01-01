import type { ReactNode } from "react"
import { X } from "lucide-react"
import { useI18n } from "@/i18n"
import { useModalBackLock } from "@/hooks/useModalBackLock"
import {
  DIALOG_BODY_CLASS,
  DIALOG_CARD_CLASS,
  DIALOG_FOOTER_CLASS,
  ManualDialog,
} from "@/components/manual/ManualDialog"
import {
  Card,
  CardContent,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/Card"
import { Button } from "@/components/ui/Button"
import { cn } from "@/lib/utils"

interface AlternativeActionDialogProps {
  onClose: () => void
  title: string
  subtitle: string
  confirmText: string
  onConfirm: () => void
  isSubmitting: boolean
  destructive?: boolean
  children: ReactNode
}

export function AlternativeActionDialog({
  onClose,
  title,
  subtitle,
  confirmText,
  onConfirm,
  isSubmitting,
  destructive = false,
  children,
}: AlternativeActionDialogProps) {
  const { t } = useI18n()

  useModalBackLock(isSubmitting)

  return (
    <ManualDialog open onClose={onClose} size="md">
      <Card
        className={DIALOG_CARD_CLASS}
        role="dialog"
        aria-modal="true"
        aria-label={title}
      >
        <CardHeader className="flex shrink-0 flex-row items-start justify-between gap-4 space-y-0">
          <div className="min-w-0 space-y-1">
            <CardTitle className="text-xl">{title}</CardTitle>
            <p className="text-sm text-muted-foreground">{subtitle}</p>
          </div>
          <Button
            variant="ghost"
            size="icon"
            onClick={onClose}
            disabled={isSubmitting}
            aria-label={t.common.close}
          >
            <X className="h-4 w-4" />
          </Button>
        </CardHeader>
        <CardContent className={cn(DIALOG_BODY_CLASS, "space-y-5")}>
          {children}
        </CardContent>
        <CardFooter className={DIALOG_FOOTER_CLASS}>
          <Button variant="outline" onClick={onClose} disabled={isSubmitting}>
            {t.common.cancel}
          </Button>
          <Button
            variant={destructive ? "destructive" : "default"}
            onClick={onConfirm}
            disabled={isSubmitting}
          >
            {confirmText}
          </Button>
        </CardFooter>
      </Card>
    </ManualDialog>
  )
}
