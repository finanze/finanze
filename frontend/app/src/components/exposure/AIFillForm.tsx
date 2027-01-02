import { useId, useRef, type ReactNode } from "react"
import { Paperclip, X } from "lucide-react"

import { AIModelPicker } from "@/components/ai/AIModelPicker"
import { CollapsibleNotes } from "@/components/import/CollapsibleNotes"
import { Button } from "@/components/ui/Button"
import { Label } from "@/components/ui/Label"
import { Switch } from "@/components/ui/Switch"
import type { SuggestionOptions } from "@/context/ExposureSuggestionsContext"
import type { AIModelOption, AIModelOptions } from "@/hooks/useAIModelOptions"
import { useI18n } from "@/i18n"
import { NATIVE_IMAGE_EXTENSIONS } from "@/lib/aiImageUpload"
import { isNativeMobile } from "@/lib/platform"

const DOCUMENT_ACCEPT = [
  ".pdf,.txt,.png,.jpg,.jpeg,.webp",
  ...(isNativeMobile() ? NATIVE_IMAGE_EXTENSIONS : []),
].join(",")
const MAX_NOTE_LENGTH = 1000

/** From side to side of the dialog on narrow screens, whose margin its parent
 * takes back. */
export const AI_FILL_SURFACE_CLASS =
  "rounded-none border-x-0 px-6 py-4 sm:rounded-lg sm:border-x sm:px-4"

export interface AIFillChoice {
  /** Null for the ones of the settings. */
  model: AIModelOption | null
  webSearch: boolean
  entitySheet: boolean
  document: File | null
  note: string
}

export const DEFAULT_AI_FILL: AIFillChoice = {
  model: null,
  webSearch: true,
  entitySheet: true,
  document: null,
  note: "",
}

export const suggestionOptions = (choice: AIFillChoice): SuggestionOptions => ({
  model: choice.model?.entry ?? null,
  webSearch: choice.webSearch,
  entitySheet: choice.entitySheet,
  document: choice.document,
  instructions: choice.note,
})

function Option({
  label,
  hint,
  checked,
  disabled,
  onChange,
}: {
  label: string
  hint: ReactNode
  checked: boolean
  disabled?: boolean
  onChange: (checked: boolean) => void
}) {
  const id = useId()
  return (
    <div className="flex items-start justify-between gap-4">
      <div className="min-w-0 space-y-0.5">
        <Label htmlFor={id}>{label}</Label>
        <p className="text-xs text-muted-foreground">{hint}</p>
      </div>
      <Switch
        id={id}
        checked={checked}
        disabled={disabled}
        onCheckedChange={onChange}
      />
    </div>
  )
}

/** The ones that would be asked, the first of them unless it fails. */
export const candidatesOf = (
  { model }: AIFillChoice,
  models: AIModelOptions,
): AIModelOption[] => (model ? [model] : models.automatic)

interface AIFillFormProps {
  models: AIModelOptions
  value: AIFillChoice
  onChange: (value: AIFillChoice) => void
  /** How many of the chosen ones have a document their entity links to. */
  sheets: number
  /** Whether it is for one only, which can have a document and a note. */
  isSingle?: boolean
  onLeave?: () => void
}

/** With which AI, and from what, to look for the data of some instruments. */
export function AIFillForm({
  models,
  value,
  onChange,
  sheets,
  isSingle = false,
  onLeave,
}: AIFillFormProps) {
  const { t } = useI18n()
  const copy = t.exposure.ai
  const fileRef = useRef<HTMLInputElement | null>(null)
  const noteId = useId()
  const set = (changes: Partial<AIFillChoice>) =>
    onChange({ ...value, ...changes })

  const candidates = candidatesOf(value, models)
  const canSearch =
    candidates.length === 0 ||
    candidates.some(({ webSearch }) => webSearch !== false)

  return (
    <div className="space-y-4">
      <AIModelPicker
        models={models}
        value={value.model}
        onChange={model => set({ model })}
        label={copy.model}
        onLeave={onLeave}
      />
      <Option
        label={copy.webSearch}
        hint={
          canSearch
            ? copy.webSearchHint
            : value.model
              ? copy.modelWithoutWeb
              : copy.modelsWithoutWeb
        }
        checked={canSearch && value.webSearch}
        disabled={!canSearch}
        onChange={webSearch => set({ webSearch })}
      />
      {sheets > 0 && !value.document && (
        <Option
          label={copy.entitySheet}
          hint={
            isSingle
              ? copy.entitySheetHint
              : copy.entitySheetsHint.replace("{count}", String(sheets))
          }
          checked={value.entitySheet}
          onChange={entitySheet => set({ entitySheet })}
        />
      )}
      {isSingle && (
        <>
          <div className="space-y-1.5">
            <input
              ref={fileRef}
              type="file"
              accept={DOCUMENT_ACCEPT}
              className="hidden"
              data-testid="exposure-ai-document"
              onChange={event => {
                const file = event.target.files?.[0]
                event.target.value = ""
                if (file) set({ document: file })
              }}
            />
            {value.document ? (
              <div className="flex items-center gap-2 rounded-md border border-border bg-background/70 py-1 pl-3 pr-1 text-sm">
                <Paperclip className="h-4 w-4 shrink-0 text-muted-foreground" />
                <span className="min-w-0 flex-1 truncate">
                  {value.document.name}
                </span>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  className="h-8 w-8 shrink-0"
                  aria-label={copy.removeDocument}
                  onClick={() => set({ document: null })}
                >
                  <X className="h-4 w-4" />
                </Button>
              </div>
            ) : (
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="w-full"
                onClick={() => fileRef.current?.click()}
              >
                <Paperclip className="mr-2 h-4 w-4" />
                {copy.addDocument}
              </Button>
            )}
            <p className="text-xs text-muted-foreground">{copy.documentHint}</p>
          </div>
          <CollapsibleNotes
            id={noteId}
            label={copy.note}
            value={value.note}
            placeholder={copy.notePlaceholder}
            maxLength={MAX_NOTE_LENGTH}
            rows={2}
            onChange={note => set({ note })}
          />
        </>
      )}
      <p className="text-xs text-muted-foreground">{copy.privacy}</p>
    </div>
  )
}
