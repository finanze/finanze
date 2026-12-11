import { useEffect, useState } from "react"
import { motion, AnimatePresence } from "framer-motion"
import { CircleCheckBig, Trash2, Undo2, X } from "lucide-react"
import { useI18n } from "@/i18n"
import {
  Card,
  CardContent,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/Card"
import { Button } from "@/components/ui/Button"
import { Label } from "@/components/ui/Label"
import { Switch } from "@/components/ui/Switch"
import { useModalBackHandler } from "@/hooks/useModalBackHandler"
import { cn } from "@/lib/utils"
import { getManualDepositTransactions } from "@/services/api"

export interface DeleteDepositTarget {
  entityId: string
  entryId: string
  name: string
  canSettle: boolean
}

interface DeleteDepositDialogProps {
  target: DeleteDepositTarget | null
  onClose: () => void
  onSettle: () => void
  onDelete: (discardTransactions: boolean) => void
}

export function DeleteDepositDialog({
  target,
  onClose,
  onSettle,
  onDelete,
}: DeleteDepositDialogProps) {
  useModalBackHandler(target !== null, onClose)

  return (
    <AnimatePresence>
      {target && (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          className="fixed inset-0 bg-black/50 flex items-center justify-center pt-10 px-4 pb-4 z-[18000]"
        >
          <motion.div
            initial={{ opacity: 0, scale: 0.95, y: 10 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.95, y: 10 }}
            className="w-full max-w-md"
          >
            <DeleteDepositChoices
              key={target.entryId}
              target={target}
              onClose={onClose}
              onSettle={onSettle}
              onDelete={onDelete}
            />
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  )
}

function DeleteDepositChoices({
  target,
  onClose,
  onSettle,
  onDelete,
}: {
  target: DeleteDepositTarget
  onClose: () => void
  onSettle: () => void
  onDelete: (discardTransactions: boolean) => void
}) {
  const { t } = useI18n()
  const dt = t.management.manualPositions.deposits.delete

  const [mistake, setMistake] = useState(false)
  const [linkedCount, setLinkedCount] = useState<number | null>(null)
  const [discardTransactions, setDiscardTransactions] = useState(true)

  useEffect(() => {
    let cancelled = false
    getManualDepositTransactions(target.entityId, target.entryId)
      .then(({ transactions }) => {
        if (!cancelled) setLinkedCount(transactions.length)
      })
      .catch(() => {
        if (!cancelled) setLinkedCount(0)
      })
    return () => {
      cancelled = true
    }
  }, [target.entityId, target.entryId])

  const optionClass =
    "flex w-full items-start gap-3 rounded-lg border p-3 text-left transition-colors hover:bg-accent/50 disabled:cursor-not-allowed disabled:opacity-60 disabled:hover:bg-transparent"

  return (
    <Card data-testid="delete-deposit-dialog">
      <CardHeader className="flex flex-row items-start justify-between gap-4 space-y-0">
        <div className="space-y-1 min-w-0">
          <CardTitle className="text-xl">{dt.title}</CardTitle>
          <p className="text-sm text-muted-foreground truncate">
            {target.name}
          </p>
        </div>
        <Button
          variant="ghost"
          size="icon"
          onClick={onClose}
          aria-label={t.common.close}
        >
          <X className="h-4 w-4" />
        </Button>
      </CardHeader>
      <CardContent className="space-y-3">
        <button
          type="button"
          className={optionClass}
          onClick={onSettle}
          disabled={!target.canSettle}
          data-testid="delete-deposit-matured"
        >
          <CircleCheckBig className="mt-0.5 h-5 w-5 shrink-0 text-green-600 dark:text-green-400" />
          <span className="space-y-0.5">
            <span className="block font-medium">{dt.matured}</span>
            <span className="block text-sm text-muted-foreground">
              {target.canSettle ? dt.maturedDescription : dt.saveChangesFirst}
            </span>
          </span>
        </button>
        <button
          type="button"
          className={cn(
            optionClass,
            mistake && "border-red-500/60 bg-red-500/5 hover:bg-red-500/10",
          )}
          onClick={() => setMistake(true)}
          aria-pressed={mistake}
          data-testid="delete-deposit-mistake"
        >
          <Undo2 className="mt-0.5 h-5 w-5 shrink-0 text-red-600 dark:text-red-400" />
          <span className="space-y-0.5">
            <span className="block font-medium">{dt.mistake}</span>
            <span className="block text-sm text-muted-foreground">
              {dt.mistakeDescription}
            </span>
          </span>
        </button>
        {mistake && linkedCount != null && linkedCount > 0 && (
          <div className="space-y-1 pt-1">
            <div className="flex items-center gap-2">
              <Switch
                id="delete-deposit-transactions"
                data-testid="delete-deposit-transactions"
                checked={discardTransactions}
                onCheckedChange={setDiscardTransactions}
              />
              <Label
                htmlFor="delete-deposit-transactions"
                className="cursor-pointer text-sm"
              >
                {(linkedCount === 1
                  ? dt.deleteTransactionsSingle
                  : dt.deleteTransactionsPlural
                ).replace("{count}", String(linkedCount))}
              </Label>
            </div>
            {!discardTransactions && (
              <p className="pl-11 text-xs text-amber-600 dark:text-amber-400">
                {dt.keepTransactionsWarning}
              </p>
            )}
          </div>
        )}
      </CardContent>
      {mistake && (
        <CardFooter className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose}>
            {t.common.cancel}
          </Button>
          <Button
            variant="destructive"
            onClick={() =>
              onDelete(discardTransactions && (linkedCount ?? 0) > 0)
            }
            disabled={linkedCount === null}
            data-testid="delete-deposit-confirm"
          >
            <Trash2 className="mr-2 h-4 w-4" />
            {dt.confirm}
          </Button>
        </CardFooter>
      )}
    </Card>
  )
}
