import { Button } from "@/components/ui/Button"
import { Input } from "@/components/ui/Input"
import { useModalBackHandler } from "@/hooks/useModalBackHandler"
import { useModalBackLock } from "@/hooks/useModalBackLock"
import {
  Card,
  CardHeader,
  CardTitle,
  CardContent,
  CardFooter,
} from "@/components/ui/Card"

interface EditDialogProps {
  isOpen: boolean
  title: string
  value: string
  onValueChange: (value: string) => void
  confirmText: string
  cancelText: string
  onConfirm: () => void
  onCancel: () => void
  isLoading?: boolean
  placeholder?: string
  maxLength?: number
  isConfirmDisabled?: boolean
}

export function EditDialog({
  isOpen,
  title,
  value,
  onValueChange,
  confirmText,
  cancelText,
  onConfirm,
  onCancel,
  isLoading = false,
  placeholder,
  maxLength,
  isConfirmDisabled = false,
}: EditDialogProps) {
  useModalBackHandler(isOpen, onCancel)
  useModalBackLock(isOpen && isLoading)

  if (!isOpen) return null

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50">
      <Card className="w-full max-w-md mx-4">
        <CardHeader>
          <CardTitle>{title}</CardTitle>
        </CardHeader>
        <CardContent>
          <Input
            value={value}
            onChange={e => onValueChange(e.target.value)}
            placeholder={placeholder}
            disabled={isLoading}
            maxLength={maxLength}
            aria-label={title}
            onKeyDown={event => {
              if (
                event.key === "Enter" &&
                !event.nativeEvent.isComposing &&
                !isConfirmDisabled
              ) {
                onConfirm()
              }
            }}
            autoFocus
          />
        </CardContent>
        <CardFooter className="flex justify-end gap-2">
          <Button variant="outline" onClick={onCancel} disabled={isLoading}>
            {cancelText}
          </Button>
          <Button onClick={onConfirm} disabled={isLoading || isConfirmDisabled}>
            {confirmText}
          </Button>
        </CardFooter>
      </Card>
    </div>
  )
}
