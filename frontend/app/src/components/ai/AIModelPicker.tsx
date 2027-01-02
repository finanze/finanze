import { useEffect, useId, useState } from "react"
import { useNavigate } from "react-router-dom"
import { ChevronDown, Plug, Search, Sparkles } from "lucide-react"

import { Button } from "@/components/ui/Button"
import { Input } from "@/components/ui/Input"
import { Label } from "@/components/ui/Label"
import { LoadingSpinner } from "@/components/ui/LoadingSpinner"
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/Popover"
import { useAppContext } from "@/context/AppContext"
import type {
  AIModelGroup,
  AIModelOption,
  AIModelOptions,
} from "@/hooks/useAIModelOptions"
import { useI18n } from "@/i18n"
import { cn } from "@/lib/utils"
import {
  ProviderLogo,
  RadioMark,
  WebSearchChip,
  aiEntryKey,
  useAIProviderName,
} from "./aiModelParts"

const AI_PROVIDERS_PATH = "/entities?tab=providers"
const SEARCH_FROM = 8

const CHOICE_CLASS =
  "flex w-full items-start gap-2.5 rounded-md px-2 py-2 text-left text-sm transition-colors enabled:hover:bg-accent focus-visible:bg-accent focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-60"

/** A model of a provider written by the user, as it has no list of them. */
function OtherModel({
  providerName,
  onCheck,
}: {
  providerName: string
  onCheck: (model: string) => Promise<boolean>
}) {
  const { t } = useI18n()
  const copy = t.aiModelPicker
  const [model, setModel] = useState("")
  const [state, setState] = useState<"idle" | "checking" | "invalid">("idle")

  const submit = async () => {
    setState("checking")
    setState((await onCheck(model.trim())) ? "idle" : "invalid")
  }

  return (
    <form
      className="space-y-1 px-2 py-1.5"
      onSubmit={event => {
        event.preventDefault()
        event.stopPropagation()
        void submit()
      }}
    >
      <div className="flex items-center gap-2">
        <Input
          value={model}
          onChange={event => {
            setModel(event.target.value)
            setState("idle")
          }}
          placeholder={copy.otherModel}
          aria-label={`${copy.otherModel} (${providerName})`}
          autoCapitalize="none"
          autoCorrect="off"
          className="h-8 min-w-0 flex-1 font-mono text-xs"
        />
        <Button
          type="submit"
          size="sm"
          variant="outline"
          className="h-8 shrink-0"
          disabled={!model.trim() || state === "checking"}
        >
          {state === "checking" ? <LoadingSpinner size="sm" /> : copy.use}
        </Button>
      </div>
      {state === "invalid" && (
        <p role="alert" className="text-xs text-destructive">
          {t.labels.external.modelInvalid}
        </p>
      )}
    </form>
  )
}

interface AIModelPickerProps {
  models: AIModelOptions
  /** Null for the models of the settings, in their order. */
  value: AIModelOption | null
  onChange: (option: AIModelOption | null) => void
  label: string
  disabled?: boolean
  /** Before going to the page where the providers are connected. */
  onLeave?: () => void
}

/** Chooses the AI for one thing only: the ones of the settings in their order,
 * or one of the connected models in their place. */
export function AIModelPicker({
  models,
  value,
  onChange,
  label,
  disabled,
  onLeave,
}: AIModelPickerProps) {
  const { t } = useI18n()
  const copy = t.aiModelPicker
  const navigate = useNavigate()
  const providerName = useAIProviderName()
  const { fetchExternalIntegrations } = useAppContext()
  const id = useId()
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState("")
  const { groups, automatic, isLoading } = models

  // it has the names of the providers
  useEffect(() => {
    void fetchExternalIntegrations()
  }, [fetchExternalIntegrations])

  const choose = (option: AIModelOption | null) => {
    onChange(option)
    setOpen(false)
    setQuery("")
  }

  if (groups?.length === 0) {
    return (
      <div className="space-y-2 rounded-md border border-dashed border-border p-3 text-sm">
        <p className="text-muted-foreground">
          {models.failed ? copy.loadError : copy.noProviders}
        </p>
        {!models.failed && (
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={() => {
              onLeave?.()
              navigate(AI_PROVIDERS_PATH)
            }}
          >
            <Plug className="mr-2 h-4 w-4" />
            {copy.connect}
          </Button>
        )}
      </div>
    )
  }

  const words = query.trim().toLowerCase()
  const shown = (groups ?? [])
    .map((group): AIModelGroup => ({
      ...group,
      options: group.options.filter(({ name, entry }) =>
        `${name} ${entry.model}`.toLowerCase().includes(words),
      ),
    }))
    .filter(
      group => !words || group.options.length > 0 || group.state !== "ready",
    )
  const count = (groups ?? []).reduce(
    (sum, group) => sum + group.options.length,
    0,
  )
  const canBeAutomatic = isLoading || automatic.length > 0
  const isAutomatic = canBeAutomatic && value === null
  const automaticNames = automatic.map(({ name }) => name).join(", ")

  return (
    <div className="space-y-1.5">
      <Label htmlFor={id}>{label}</Label>
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger asChild>
          <button
            id={id}
            type="button"
            disabled={disabled}
            className="flex min-h-10 w-full items-center gap-2.5 rounded-md border border-input bg-background px-3 py-2 text-left text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-60"
            data-testid="ai-model-picker"
          >
            {value ? (
              <ProviderLogo
                id={value.entry.provider}
                name={providerName(value.entry.provider)}
              />
            ) : (
              <Sparkles className="h-4 w-4 shrink-0 text-violet-500" />
            )}
            <span className="min-w-0 flex-1">
              <span className="block truncate font-medium">
                {value?.name ?? (canBeAutomatic ? copy.automatic : copy.choose)}
              </span>
              <span
                className={cn(
                  "block text-xs text-muted-foreground",
                  (value || canBeAutomatic) && "truncate",
                )}
              >
                {value
                  ? providerName(value.entry.provider)
                  : isLoading && automatic.length === 0
                    ? t.common.loading
                    : automaticNames || copy.noAutomatic}
              </span>
            </span>
            <ChevronDown className="h-4 w-4 shrink-0 opacity-50" />
          </button>
        </PopoverTrigger>
        <PopoverContent
          align="start"
          className="w-[--radix-popover-trigger-width] min-w-72 max-w-[calc(100vw-2rem)] p-1"
        >
          {count >= SEARCH_FROM && (
            <div className="relative p-1">
              <Search className="pointer-events-none absolute left-3.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
              <Input
                value={query}
                onChange={event => setQuery(event.target.value)}
                placeholder={t.labels.external.searchModels}
                aria-label={t.labels.external.searchModels}
                className="h-8 pl-8"
              />
            </div>
          )}
          <div
            role="radiogroup"
            aria-label={label}
            className="max-h-[min(20rem,var(--radix-popover-content-available-height))] overflow-y-auto overscroll-contain"
            // the dialogs behind stop the wheel and the touches
            onWheel={event => event.stopPropagation()}
            onTouchMove={event => event.stopPropagation()}
          >
            {!words && (
              <button
                type="button"
                role="radio"
                aria-checked={isAutomatic}
                disabled={!canBeAutomatic}
                onClick={() => choose(null)}
                className={CHOICE_CLASS}
              >
                <RadioMark checked={isAutomatic} />
                <span className="min-w-0 flex-1">
                  <span className="block font-medium">{copy.automatic}</span>
                  <span className="block text-xs text-muted-foreground">
                    {canBeAutomatic ? copy.automaticHint : copy.noAutomatic}
                  </span>
                </span>
              </button>
            )}
            {shown.map(group => (
              <div
                key={group.provider}
                role="group"
                aria-label={providerName(group.provider)}
              >
                <div className="flex items-center gap-2 px-2 pb-1 pt-3 text-xs font-medium text-muted-foreground">
                  <ProviderLogo
                    id={group.provider}
                    name={providerName(group.provider)}
                  />
                  {providerName(group.provider)}
                </div>
                {group.state === "loading" && (
                  <LoadingSpinner size="sm" className="mx-2 my-2 h-4 w-4" />
                )}
                {group.state === "failed" && (
                  <p className="px-2 py-1 text-xs text-destructive">
                    {t.labels.external.modelsError}
                  </p>
                )}
                {group.options.map(option => {
                  const checked =
                    value !== null &&
                    aiEntryKey(value.entry) === aiEntryKey(option.entry)
                  return (
                    <button
                      key={aiEntryKey(option.entry)}
                      type="button"
                      role="radio"
                      aria-checked={checked}
                      onClick={() => choose(option)}
                      className={CHOICE_CLASS}
                    >
                      <RadioMark checked={checked} />
                      <span
                        className="min-w-0 flex-1 truncate"
                        title={option.entry.model}
                      >
                        {option.name}
                      </span>
                      {option.webSearch && <WebSearchChip />}
                    </button>
                  )
                })}
                {!words && group.customModels && (
                  <OtherModel
                    providerName={providerName(group.provider)}
                    onCheck={async model => {
                      const option = await models.check(group, model)
                      if (option) choose(option)
                      return option !== null
                    }}
                  />
                )}
              </div>
            ))}
            {words && shown.length === 0 && (
              <p className="px-2 py-3 text-center text-xs text-muted-foreground">
                {t.labels.external.noModelsMatch}
              </p>
            )}
          </div>
        </PopoverContent>
      </Popover>
    </div>
  )
}
