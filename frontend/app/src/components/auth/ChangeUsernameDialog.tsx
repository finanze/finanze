import { useId, useState, type FormEvent } from "react"
import { createPortal } from "react-dom"
import { AnimatePresence, motion } from "framer-motion"
import { Button } from "@/components/ui/Button"
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/Card"
import { Input } from "@/components/ui/Input"
import { Label } from "@/components/ui/Label"
import { useAppContext } from "@/context/AppContext"
import { useAuth } from "@/context/AuthContext"
import { useModalBackHandler } from "@/hooks/useModalBackHandler"
import { useModalBackLock } from "@/hooks/useModalBackLock"
import { useI18n } from "@/i18n"
import { isValidUsername } from "@/utils/username"

interface ChangeUsernameDialogProps {
  isOpen: boolean
  onClose: () => void
}

function ChangeUsernameForm({
  titleId,
  onClose,
}: {
  titleId: string
  onClose: () => void
}) {
  const { t } = useI18n()
  const { showToast } = useAppContext()
  const { user, changeUsername } = useAuth()
  const inputId = useId()
  const errorId = useId()
  const [username, setUsername] = useState(user?.username ?? "")
  const [error, setError] = useState<string | null>(null)
  const [isSaving, setIsSaving] = useState(false)

  useModalBackHandler(true, onClose)
  useModalBackLock(isSaving)

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault()
    if (!isValidUsername(username)) {
      setError(t.login.invalidUsername)
      return
    }

    setError(null)
    setIsSaving(true)
    try {
      await changeUsername(username)
      showToast(t.login.changeUsernameSuccess, "success")
      onClose()
    } catch (e: any) {
      console.error("Change username failed:", e)
      setError(
        e?.status === 409 ? t.login.usernameTaken : t.login.changeUsernameError,
      )
      setIsSaving(false)
    }
  }

  return (
    <form onSubmit={handleSubmit} noValidate>
      <Card>
        <CardHeader>
          <CardTitle id={titleId}>{t.login.changeUsername}</CardTitle>
          <CardDescription>{t.login.usernameInfoTooltip}</CardDescription>
        </CardHeader>
        <CardContent className="space-y-2">
          <Label htmlFor={inputId}>{t.login.usernameLabel}</Label>
          <Input
            id={inputId}
            value={username}
            onChange={event => {
              setUsername(event.target.value)
              setError(null)
            }}
            autoFocus
            autoCapitalize="off"
            autoComplete="off"
            spellCheck={false}
            disabled={isSaving}
            aria-invalid={error !== null}
            aria-describedby={error ? errorId : undefined}
          />
          {error && (
            <p id={errorId} role="alert" className="text-xs text-red-500">
              {error}
            </p>
          )}
        </CardContent>
        <CardFooter className="flex justify-end gap-2">
          <Button
            type="button"
            variant="outline"
            onClick={onClose}
            disabled={isSaving}
          >
            {t.common.cancel}
          </Button>
          <Button
            type="submit"
            disabled={isSaving || !username || username === user?.username}
          >
            {isSaving ? t.common.saving : t.common.save}
          </Button>
        </CardFooter>
      </Card>
    </form>
  )
}

export function ChangeUsernameDialog({
  isOpen,
  onClose,
}: ChangeUsernameDialogProps) {
  const titleId = useId()

  return createPortal(
    <AnimatePresence>
      {isOpen && (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.2 }}
          className="fixed inset-0 z-[18000] flex items-center justify-center bg-black/50 p-4"
        >
          <motion.div
            initial={{ opacity: 0, scale: 0.95, y: 10 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.95, y: 10 }}
            transition={{ duration: 0.2, ease: "easeOut" }}
            role="dialog"
            aria-modal="true"
            aria-labelledby={titleId}
            className="w-full max-w-md"
          >
            <ChangeUsernameForm titleId={titleId} onClose={onClose} />
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>,
    document.body,
  )
}
