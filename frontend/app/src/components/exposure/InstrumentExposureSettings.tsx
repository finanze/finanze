import { useMemo, useState } from "react"
import { ChevronRight, Globe, Search, Sparkles } from "lucide-react"

import { ManualDialog } from "@/components/manual/ManualDialog"
import { SettingsSection } from "@/components/settings/SettingsSection"
import { Button } from "@/components/ui/Button"
import { Input } from "@/components/ui/Input"
import { LoadingSpinner } from "@/components/ui/LoadingSpinner"
import { useInstrumentExposure } from "@/context/InstrumentExposureContext"
import { useI18n } from "@/i18n"
import { cn } from "@/lib/utils"
import type { ExposureHolding } from "@/types/instrumentExposure"
import { holdingMatches } from "@/utils/instrumentExposure"
import { AIFillButton } from "./AIFillButton"
import { ExposureEditor } from "./ExposureEditor"
import { UpdateButton } from "./UpdateButton"
import { weightsText } from "./exposureText"
import { HoldingLogo } from "./HoldingLogo"

function UpdateAll() {
  const copy = useI18n().t.exposure.update
  const { canUpdate, isUpdatingAll, updateAll } = useInstrumentExposure()

  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <p className="text-xs text-muted-foreground">{copy.hint}</p>
      <div className="flex flex-wrap gap-2">
        <UpdateButton
          label={copy.all}
          isUpdating={isUpdatingAll}
          disabled={!canUpdate}
          onClick={() => void updateAll()}
        />
        <AIFillButton />
      </div>
    </div>
  )
}

const isMissing = ({ region, sector }: ExposureHolding) => !region || !sector

function ExposureList() {
  const { t, locale } = useI18n()
  const copy = t.exposure.settings
  const { holdings, failed, refresh } = useInstrumentExposure()
  const [search, setSearch] = useState("")
  const [onlyMissing, setOnlyMissing] = useState(false)
  const [editedKey, setEditedKey] = useState<string | null>(null)

  const shown = useMemo(
    () =>
      (holdings ?? []).filter(
        holding =>
          (!onlyMissing || isMissing(holding)) &&
          holdingMatches(holding, search),
      ),
    [holdings, search, onlyMissing],
  )
  const missing = holdings?.filter(isMissing).length ?? 0
  const edited = holdings?.find(({ key }) => key === editedKey)

  if (!holdings) {
    return failed ? (
      <div className="flex items-center justify-between gap-3 text-sm">
        <p role="alert">{t.exposure.loadError}</p>
        <Button variant="outline" size="sm" onClick={() => void refresh()}>
          {t.common.retry}
        </Button>
      </div>
    ) : (
      <div className="flex justify-center py-6">
        <LoadingSpinner />
      </div>
    )
  }
  if (holdings.length === 0) {
    return <p className="text-sm italic text-muted-foreground">{copy.empty}</p>
  }

  return (
    <>
      <div className="flex items-center gap-2">
        <div className="relative min-w-0 flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            type="search"
            value={search}
            onChange={event => setSearch(event.target.value)}
            placeholder={copy.search}
            aria-label={copy.search}
            className="h-9 pl-9"
          />
        </div>
        {(missing > 0 || onlyMissing) && (
          <Button
            type="button"
            size="sm"
            variant={onlyMissing ? "default" : "outline"}
            aria-pressed={onlyMissing}
            className="h-9 shrink-0"
            onClick={() => setOnlyMissing(current => !current)}
          >
            {`${copy.onlyMissing} (${missing})`}
          </Button>
        )}
      </div>
      {shown.length === 0 ? (
        <p className="py-4 text-center text-sm text-muted-foreground">
          {copy.noMatches}
        </p>
      ) : (
        <ul
          className="-mx-6 max-h-96 divide-y divide-border/50 overflow-y-auto border-y border-border/50 md:mx-0 md:rounded-md md:border"
          data-testid="exposure-list"
        >
          {shown.map(holding => {
            const region = weightsText(t, locale, holding.region?.weights)
            const sector = weightsText(t, locale, holding.sector?.weights)
            return (
              <li key={holding.key}>
                <button
                  type="button"
                  onClick={() => setEditedKey(holding.key)}
                  className="flex w-full items-center gap-3 px-6 py-2.5 text-left transition-colors hover:bg-muted/50 focus-visible:bg-muted/50 focus-visible:outline-none md:px-3"
                >
                  <HoldingLogo holding={holding} size="sm" />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium">
                      {holding.name}
                    </span>
                    <span className="block truncate text-xs text-muted-foreground">
                      <span
                        className={cn(
                          !region && "text-amber-600 dark:text-amber-400",
                        )}
                      >
                        {region ?? copy.missing.REGION}
                      </span>
                      {" · "}
                      <span
                        className={cn(
                          !sector && "text-amber-600 dark:text-amber-400",
                        )}
                      >
                        {sector ?? copy.missing.SECTOR}
                      </span>
                    </span>
                  </span>
                  {[holding.region, holding.sector].some(
                    exposure => exposure?.source === "AI",
                  ) && (
                    <span
                      className="shrink-0"
                      role="img"
                      aria-label={t.exposure.ai.filled}
                      title={t.exposure.ai.filled}
                    >
                      <Sparkles className="h-4 w-4 text-violet-500" />
                    </span>
                  )}
                  <ChevronRight className="h-4 w-4 shrink-0 text-muted-foreground" />
                </button>
              </li>
            )
          })}
        </ul>
      )}
      <UpdateAll />
      <ManualDialog open={!!edited} onClose={() => setEditedKey(null)}>
        {edited && (
          <ExposureEditor
            key={edited.key}
            holding={edited}
            initialDimension={
              edited.region && !edited.sector ? "SECTOR" : "REGION"
            }
            onClose={() => setEditedKey(null)}
          />
        )}
      </ManualDialog>
    </>
  )
}

export function InstrumentExposureSettings({
  expanded,
  onToggle,
}: {
  expanded: boolean
  onToggle: () => void
}) {
  const { t } = useI18n()

  return (
    <SettingsSection
      icon={Globe}
      title={t.exposure.settings.title}
      description={t.exposure.settings.description}
      expanded={expanded}
      onToggle={onToggle}
      data-testid="exposure-settings"
    >
      <ExposureList />
    </SettingsSection>
  )
}
