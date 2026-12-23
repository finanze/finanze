import { motion, AnimatePresence } from "framer-motion"
import { createPortal } from "react-dom"
import { type ReactNode } from "react"
import { Button } from "@/components/ui/Button"
import { AlertTriangle } from "lucide-react"
import { useModalBackHandler } from "@/hooks/useModalBackHandler"
import { useModalBackLock } from "@/hooks/useModalBackLock"
import {
  Card,
  CardHeader,
  CardTitle,
  CardContent,
  CardFooter,
  CardDescription,
} from "@/components/ui/Card"
import { useI18n } from "@/i18n"

interface ConfirmationDialogProps {
  isOpen: boolean
  title: string
  message: ReactNode
  confirmText: string
  cancelText: string
  onConfirm: () => void
  onCancel: () => void
  isLoading?: boolean
  description?: string
  warning?: ReactNode
  details?: ReactNode
}

export function ConfirmationDialog({
  isOpen,
  title,
  message,
  confirmText,
  cancelText,
  onConfirm,
  onCancel,
  isLoading = false,
  description,
  warning,
  details,
}: ConfirmationDialogProps) {
  const { t } = useI18n()

  useModalBackHandler(isOpen, onCancel)
  useModalBackLock(isOpen && isLoading)

  const dialogContent = (
    <AnimatePresence>
      {isOpen && (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.2 }}
          className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-[18000]"
        >
          <motion.div
            initial={{ opacity: 0, scale: 0.95, y: 10 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.95, y: 10 }}
            transition={{ duration: 0.2, ease: "easeOut" }}
            className="w-full max-w-md mx-auto"
          >
            <Card className="w-full">
              <CardHeader>
                <CardTitle>{title}</CardTitle>
                {description && (
                  <CardDescription>{description}</CardDescription>
                )}
              </CardHeader>
              <CardContent>
                {details}
                <p>{message}</p>
                {warning && (
                  <div className="mt-3 flex items-start gap-2 pl-3 border-l-2 border-yellow-500/60 text-yellow-700 dark:text-yellow-400">
                    <AlertTriangle className="h-4 w-4 mt-0.5 flex-shrink-0" />
                    <div>
                      <div className="font-medium">{t.common.warning}</div>
                      {typeof warning === "string" ? (
                        warning
                          .split(/\n+/)
                          .map(part => part.trim())
                          .filter(Boolean)
                          .map((msg, index) => (
                            <p
                              key={`${msg}-${index}`}
                              className="text-sm opacity-90"
                            >
                              {msg}
                            </p>
                          ))
                      ) : (
                        <div className="text-sm opacity-90">{warning}</div>
                      )}
                    </div>
                  </div>
                )}
              </CardContent>
              <CardFooter className="flex justify-end gap-2">
                <Button
                  variant="outline"
                  onClick={onCancel}
                  disabled={isLoading}
                >
                  {cancelText}
                </Button>
                <Button onClick={onConfirm} disabled={isLoading}>
                  {isLoading ? (
                    <div className="flex items-center">
                      <span>{t.common.loading}</span>
                    </div>
                  ) : (
                    confirmText
                  )}
                </Button>
              </CardFooter>
            </Card>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  )

  return typeof document !== "undefined"
    ? createPortal(dialogContent, document.body)
    : dialogContent
}
