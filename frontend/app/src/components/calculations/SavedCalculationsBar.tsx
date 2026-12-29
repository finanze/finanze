import { useState, type ReactNode } from "react"
import {
  ChevronDown,
  CopyPlus,
  FolderOpen,
  MoreHorizontal,
  Pencil,
  Plus,
  Save,
  Trash2,
} from "lucide-react"

import { BADGE_BUTTON_CLASS } from "@/components/ui/badgeButton"
import { Button } from "@/components/ui/Button"
import { Collapse } from "@/components/ui/Collapse"
import { ConfirmationDialog } from "@/components/ui/ConfirmationDialog"
import { EditDialog } from "@/components/ui/EditDialog"
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/Popover"
import type { SavedCalculationControls } from "@/hooks/useSavedCalculation"
import { useI18n } from "@/i18n"
import { formatDate } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import type { SavedCalculation } from "@/types/savedCalculation"

const MAX_NAME_LENGTH = 80

const ICON_ACTION_CLASS =
  "inline-flex h-7 w-7 items-center justify-center rounded-full text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"

type OpenDialog =
  | { kind: "save" }
  | { kind: "rename" | "delete"; calculation: SavedCalculation }
  | { kind: "discard"; proceed: () => void }

interface SavedCalculationsBarProps {
  controls: SavedCalculationControls
  /** Whether what is on the screen is enough to be saved. */
  canSave: boolean
  suggestedName?: string
  describe: (calculation: SavedCalculation) => ReactNode
  /** What it comes to, at the end of its row. */
  renderFigures?: (calculation: SavedCalculation) => ReactNode
  onMenuOpen?: () => void
  /** Brings part of a saved one without closing what is on the screen. */
  onAdd?: (calculation: SavedCalculation) => void
  canAdd?: boolean
}

/** Which calculation is on the screen, the other saved ones, and saving it. */
export function SavedCalculationsBar({
  controls,
  canSave,
  suggestedName = "",
  describe,
  renderFigures,
  onMenuOpen,
  onAdd,
  canAdd = false,
}: SavedCalculationsBarProps) {
  const { t, locale } = useI18n()
  const texts = t.calculations.saved
  const { saved, status, current, isDirty, isBusy } = controls

  const [isMenuOpen, setIsMenuOpen] = useState(false)
  const [expandedId, setExpandedId] = useState<string | null>(null)
  const [dialog, setDialog] = useState<OpenDialog | null>(null)
  const [name, setName] = useState("")

  const changeMenu = (open: boolean) => {
    setIsMenuOpen(open)
    setExpandedId(null)
    if (open) onMenuOpen?.()
  }
  const show = (next: OpenDialog, initialName = "") => {
    changeMenu(false)
    setName(initialName)
    setDialog(next)
  }
  /** Asks first when something would be lost. */
  const replace = (proceed: () => void) => {
    if (isDirty) show({ kind: "discard", proceed })
    else {
      changeMenu(false)
      proceed()
    }
  }
  const askName = () =>
    show({ kind: "save" }, current ? current.name : suggestedName)
  const confirmName = async () => {
    const isDone =
      dialog?.kind === "rename"
        ? await controls.rename(dialog.calculation, name.trim())
        : await controls.save(name.trim())
    if (isDone) setDialog(null)
  }
  const confirmDelete = async (calculation: SavedCalculation) => {
    if (await controls.remove(calculation)) setDialog(null)
  }

  const isThisYear = (date: string) =>
    new Date(date).getFullYear() === new Date().getFullYear()
  const hasMenu = Boolean(current) || saved.length > 0 || status === "failed"
  const isNaming = dialog?.kind === "save" || dialog?.kind === "rename"

  return (
    <div className="flex items-center gap-2">
      {hasMenu ? (
        <Popover open={isMenuOpen} onOpenChange={changeMenu}>
          <PopoverTrigger asChild>
            <Button
              variant="outline"
              size="sm"
              className={cn("min-w-0", current && "font-semibold")}
            >
              <FolderOpen className="mr-1.5 h-4 w-4 shrink-0" />
              <span className="truncate">{current?.name ?? texts.title}</span>
              {current && isDirty && (
                <span
                  role="img"
                  aria-label={texts.unsaved}
                  title={texts.unsaved}
                  className="ml-1.5 h-2 w-2 shrink-0 rounded-full bg-amber-500 sm:hidden"
                />
              )}
              <ChevronDown className="ml-1 h-4 w-4 shrink-0" />
            </Button>
          </PopoverTrigger>
          <PopoverContent
            align="start"
            collisionPadding={16}
            onCloseAutoFocus={event => {
              // the dialog that comes next takes the focus
              if (dialog) event.preventDefault()
            }}
            className="max-h-[min(28rem,var(--radix-popover-content-available-height))] w-[24rem] max-w-[calc(100vw-2rem)] overflow-y-auto overscroll-contain p-1"
          >
            <button
              type="button"
              onClick={() => replace(controls.startNew)}
              className="flex w-full items-center gap-2 rounded px-3 py-2.5 text-left text-sm hover:bg-accent focus-visible:bg-accent focus-visible:outline-none"
            >
              <Plus className="h-4 w-4" />
              {texts.new}
            </button>
            {status === "failed" ? (
              <div className="flex items-center justify-between gap-3 border-t px-3 py-2.5 text-sm text-muted-foreground">
                {texts.errors.load}
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => void controls.refresh()}
                >
                  {t.common.retry}
                </Button>
              </div>
            ) : (
              <ul className="mt-1 border-t pt-1">
                {saved.map(calculation => {
                  const { id } = calculation
                  const isExpanded = expandedId === id
                  return (
                    <li
                      key={id}
                      className={cn(
                        "rounded",
                        id === current?.id && "bg-muted",
                      )}
                    >
                      <div className="flex items-center">
                        <button
                          type="button"
                          aria-current={id === current?.id || undefined}
                          onClick={() =>
                            replace(() => controls.open(calculation))
                          }
                          className="flex min-w-0 flex-1 items-center gap-3 rounded px-3 py-2 text-left text-sm hover:bg-accent focus-visible:bg-accent focus-visible:outline-none"
                        >
                          <span className="min-w-0 flex-1">
                            <span className="block truncate font-medium">
                              {calculation.name}
                            </span>
                            <span className="block text-xs text-muted-foreground">
                              {describe(calculation)}
                              {" · "}
                              {formatDate(calculation.updated_at, locale, {
                                day: "numeric",
                                month: "short",
                                ...(!isThisYear(calculation.updated_at) && {
                                  year: "numeric",
                                }),
                              })}
                            </span>
                          </span>
                          {renderFigures?.(calculation)}
                        </button>
                        <Button
                          variant="ghost"
                          size="sm"
                          aria-expanded={isExpanded}
                          aria-label={texts.actions.replace(
                            "{name}",
                            calculation.name,
                          )}
                          onClick={() => setExpandedId(isExpanded ? null : id)}
                          className="h-10 w-10 shrink-0 p-0 text-muted-foreground"
                        >
                          <MoreHorizontal className="h-4 w-4" />
                        </Button>
                      </div>
                      <Collapse open={isExpanded}>
                        <div className="flex items-center px-1.5 pb-2 pl-3">
                          {onAdd && (
                            <button
                              type="button"
                              disabled={!canAdd}
                              onClick={() => {
                                changeMenu(false)
                                onAdd(calculation)
                              }}
                              className={BADGE_BUTTON_CLASS}
                            >
                              <Plus className="h-3 w-3" />
                              {texts.addToComparison}
                            </button>
                          )}
                          <div className="ml-auto flex items-center gap-1">
                            <button
                              type="button"
                              aria-label={texts.rename}
                              title={texts.rename}
                              onClick={() =>
                                show(
                                  { kind: "rename", calculation },
                                  calculation.name,
                                )
                              }
                              className={ICON_ACTION_CLASS}
                            >
                              <Pencil className="h-3.5 w-3.5" />
                            </button>
                            <button
                              type="button"
                              aria-label={t.common.delete}
                              title={t.common.delete}
                              onClick={() =>
                                show(
                                  { kind: "delete", calculation },
                                  calculation.name,
                                )
                              }
                              className={cn(
                                ICON_ACTION_CLASS,
                                "hover:bg-red-500/10 hover:text-red-600 dark:hover:text-red-400",
                              )}
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          </div>
                        </div>
                      </Collapse>
                    </li>
                  )
                })}
              </ul>
            )}
          </PopoverContent>
        </Popover>
      ) : (
        <p className="text-xs text-muted-foreground">{texts.hint}</p>
      )}
      {current && isDirty && (
        <p className="hidden text-xs text-muted-foreground sm:block">
          {texts.unsaved}
        </p>
      )}
      <div className="ml-auto flex shrink-0 gap-2">
        {current && isDirty && (
          <Button
            variant="outline"
            size="sm"
            disabled={!canSave || isBusy}
            onClick={askName}
            aria-label={texts.saveAsNew}
            title={texts.saveAsNew}
            className="max-sm:w-9 max-sm:px-0"
          >
            <CopyPlus className="h-4 w-4 sm:mr-1.5" />
            <span className="max-sm:hidden">{texts.saveAsNew}</span>
          </Button>
        )}
        <Button
          size="sm"
          disabled={!isDirty || !canSave || isBusy}
          onClick={() => (current ? void controls.save() : askName())}
          aria-label={t.common.save}
          title={t.common.save}
          className="max-sm:w-9 max-sm:px-0"
        >
          <Save className="h-4 w-4 sm:mr-1.5" />
          <span className="max-sm:hidden">{t.common.save}</span>
        </Button>
      </div>

      <EditDialog
        isOpen={isNaming}
        title={dialog?.kind === "rename" ? texts.rename : texts.save}
        value={name}
        onValueChange={setName}
        maxLength={MAX_NAME_LENGTH}
        confirmText={t.common.save}
        cancelText={t.common.cancel}
        isConfirmDisabled={!name.trim()}
        isLoading={isBusy}
        onConfirm={() => void confirmName()}
        onCancel={() => setDialog(null)}
      />
      <ConfirmationDialog
        isOpen={dialog?.kind === "discard"}
        title={texts.discard.title}
        message={texts.discard.message}
        confirmText={t.common.discard}
        cancelText={t.common.cancel}
        onConfirm={() => {
          if (dialog?.kind === "discard") dialog.proceed()
          setDialog(null)
        }}
        onCancel={() => setDialog(null)}
      />
      <ConfirmationDialog
        isOpen={dialog?.kind === "delete"}
        title={texts.delete.title.replace("{name}", name)}
        message={texts.delete.message}
        confirmText={t.common.delete}
        cancelText={t.common.cancel}
        isLoading={isBusy}
        onConfirm={() => {
          if (dialog?.kind === "delete") void confirmDelete(dialog.calculation)
        }}
        onCancel={() => setDialog(null)}
      />
    </div>
  )
}
