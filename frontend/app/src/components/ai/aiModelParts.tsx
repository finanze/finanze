import { useCallback, type ReactNode } from "react"
import { Check, Globe } from "lucide-react"

import { AdaptiveLogo } from "@/components/ui/AdaptiveLogo"
import { useAppContext } from "@/context/AppContext"
import { useI18n } from "@/i18n"
import {
  getIntegrationFamilyName,
  getIntegrationMethodName,
  getIntegrationName,
} from "@/lib/integrations"
import { cn } from "@/lib/utils"
import type { AIProviderEntry } from "@/types/ai"

export const aiEntryKey = (entry: AIProviderEntry) =>
  JSON.stringify([entry.provider, entry.model, entry.upstreamProvider || null])

export function ProviderLogo({ id, name }: { id: string; name: string }) {
  return (
    <AdaptiveLogo
      src={`icons/external-integrations/${id}.png`}
      alt={name}
      className="flex h-5 w-5 flex-shrink-0 items-center justify-center overflow-hidden rounded"
      imgClassName="h-5 w-5 object-contain"
      lightBgClassName="bg-white p-0.5"
    />
  )
}

export function RadioMark({ checked }: { checked: boolean }) {
  return (
    <span
      aria-hidden
      className={cn(
        "mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border transition-colors",
        checked
          ? "border-violet-500 bg-violet-500 text-white"
          : "border-muted-foreground/40 bg-background",
      )}
    >
      <Check
        className={cn("h-2.5 w-2.5", !checked && "invisible")}
        strokeWidth={3.5}
      />
    </span>
  )
}

export function ModelChip({
  className,
  title,
  children,
}: {
  className: string
  title?: string
  children: ReactNode
}) {
  return (
    <span
      title={title}
      className={cn(
        "inline-flex items-center gap-1 rounded-full border px-1.5 py-0.5 text-[10px] font-medium leading-none",
        className,
      )}
    >
      {children}
    </span>
  )
}

/** Tells that a model can search the web before answering. */
export function WebSearchChip() {
  const copy = useI18n().t.settings.aiModalities
  return (
    <ModelChip
      className="border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
      title={copy.webSearchHint}
    >
      <Globe className="h-2.5 w-2.5" />
      {copy.WEB_SEARCH}
    </ModelChip>
  )
}

export function useAIProviderName() {
  const { t } = useI18n()
  const { externalIntegrations } = useAppContext()
  return useCallback(
    (providerId: string) => {
      const integration = externalIntegrations.find(
        item => item.id === providerId,
      )
      return integration?.family
        ? `${getIntegrationFamilyName(t, integration.family)} - ${getIntegrationMethodName(t, providerId, integration)}`
        : getIntegrationName(t, providerId, integration)
    },
    [externalIntegrations, t],
  )
}
