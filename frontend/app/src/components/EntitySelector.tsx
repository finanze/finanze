import {
  useState,
  useEffect,
  useMemo,
  type ReactNode,
  type CSSProperties,
} from "react"
import {
  Check,
  Landmark,
  Wallet,
  ArrowLeftRight,
  Package,
  ChartNoAxesColumn,
  X,
} from "lucide-react"
import { Button } from "@/components/ui/Button"
import { Badge } from "@/components/ui/Badge"
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/Popover"
import { useI18n } from "@/i18n"
import { getImageUrl } from "@/services/api"
import { EntityOrigin, EntityType, type Entity } from "@/types"
import { cn } from "@/lib/utils"
import { isMostlyBlackLogo } from "@/utils/iconAnalysis"

const ENTITY_TYPE_ICONS: Record<string, typeof Landmark> = {
  [EntityType.FINANCIAL_INSTITUTION]: Landmark,
  [EntityType.CRYPTO_WALLET]: Wallet,
  [EntityType.CRYPTO_EXCHANGE]: ArrowLeftRight,
  [EntityType.MARKET_FORECAST_PLATFORM]: ChartNoAxesColumn,
  [EntityType.COMMODITY]: Package,
}

interface EntitySelectorProps {
  entities: Entity[]
  selectedEntityIds: string[]
  onSelectionChange: (entityIds: string[]) => void
  singleSelect?: boolean
  disabled?: boolean
  placeholder?: string
  description?: string
  warningBanner?: ReactNode
  entityWarning?: (entity: Entity) => boolean
  emptyMessage?: string
  emptySelectionBadge?: string
  className?: string
  id?: string
  entityImageOverride?: (entity: Entity) => string | null | undefined
}

function EntityIcon({
  entity,
  src,
  className,
}: {
  entity: Entity
  src: string | undefined
  className?: string
}) {
  const [failed, setFailed] = useState(false)
  const [useCors, setUseCors] = useState(true)
  const [needsLightBg, setNeedsLightBg] = useState(false)

  useEffect(() => {
    setFailed(false)
    setUseCors(true)
    setNeedsLightBg(false)
  }, [src])

  if (!src || failed) {
    const Icon = ENTITY_TYPE_ICONS[entity.type] ?? Package
    return (
      <div
        className={cn(
          "flex items-center justify-center bg-muted rounded-md",
          className,
        )}
      >
        <Icon className="h-1/2 w-1/2 text-muted-foreground" />
      </div>
    )
  }

  return (
    <div
      className={cn(
        "flex items-center justify-center overflow-hidden",
        needsLightBg && "bg-white p-0.5",
        className,
      )}
    >
      <img
        src={src}
        alt={entity.name}
        draggable={false}
        crossOrigin={useCors ? "anonymous" : undefined}
        className="h-full w-full object-contain select-none pointer-events-none"
        style={
          {
            WebkitUserSelect: "none",
            WebkitTouchCallout: "none",
          } as CSSProperties
        }
        onLoad={event => {
          const image = event.currentTarget
          if (image.naturalWidth === 0) return
          try {
            if (isMostlyBlackLogo(image)) setNeedsLightBg(true)
          } catch {
            // Cross-origin image without CORS headers taints the canvas; skip.
          }
        }}
        onError={() => {
          if (useCors) {
            setUseCors(false)
            return
          }
          setFailed(true)
        }}
      />
    </div>
  )
}

export function EntitySelector({
  entities: displayEntities,
  selectedEntityIds,
  onSelectionChange,
  singleSelect = false,
  disabled = false,
  placeholder,
  description,
  warningBanner,
  entityWarning,
  emptyMessage,
  emptySelectionBadge,
  className,
  id,
  entityImageOverride,
}: EntitySelectorProps) {
  const { t } = useI18n()
  const [open, setOpen] = useState(false)
  const [entityImages, setEntityImages] = useState<Record<string, string>>({})

  const defaultPlaceholder = placeholder || t.transactions.selectEntities

  useEffect(() => {
    const loadImages = async () => {
      const images: Record<string, string> = {}
      for (const entity of displayEntities) {
        const override = entityImageOverride?.(entity)
        if (override) {
          images[entity.id] = override
          continue
        }
        try {
          if (entity.icon_url) {
            images[entity.id] = entity.icon_url
          } else if (entity.origin === EntityOrigin.EXTERNALLY_PROVIDED) {
            images[entity.id] = await getImageUrl(
              `/static/entities/logos/${entity.id}.png`,
            )
          } else if (entity.origin === EntityOrigin.NATIVE) {
            images[entity.id] = `entities/${entity.id}.png`
          } else {
            images[entity.id] = ""
          }
        } catch {
          images[entity.id] = ""
        }
      }
      setEntityImages(images)
    }
    loadImages()
  }, [displayEntities, entityImageOverride])

  const toggleEntity = (entityId: string) => {
    if (singleSelect) {
      if (selectedEntityIds.includes(entityId)) {
        onSelectionChange([])
      } else {
        onSelectionChange([entityId])
      }
      setOpen(false)
      return
    }
    if (selectedEntityIds.includes(entityId)) {
      onSelectionChange(selectedEntityIds.filter(id => id !== entityId))
    } else {
      onSelectionChange([...selectedEntityIds, entityId])
    }
  }

  const selectedEntities = useMemo(
    () =>
      displayEntities.filter(entity => selectedEntityIds.includes(entity.id)),
    [displayEntities, selectedEntityIds],
  )
  const hasSelection = selectedEntityIds.length > 0
  const showSelectionCount =
    !singleSelect &&
    (selectedEntities.length > 0 || Boolean(emptySelectionBadge))
  const hasTrailingControls = hasSelection || showSelectionCount

  if (displayEntities.length === 0 && emptyMessage) {
    return (
      <div className="text-sm text-muted-foreground italic">{emptyMessage}</div>
    )
  }

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <div className="flex w-full max-w-sm">
        <PopoverTrigger asChild>
          <Button
            id={id}
            variant="outline"
            role="combobox"
            aria-expanded={open}
            className={cn(
              "w-full max-w-sm min-w-0 flex-1 justify-between",
              hasTrailingControls && "rounded-r-none",
              className,
            )}
            disabled={disabled || displayEntities.length === 0}
          >
            <div className="flex items-center gap-2 overflow-hidden">
              {selectedEntities.length > 0 ? (
                singleSelect ? (
                  <div className="flex items-center gap-1.5 overflow-hidden select-none">
                    <div className="h-5 w-5 flex-shrink-0 overflow-hidden rounded">
                      <EntityIcon
                        entity={selectedEntities[0]}
                        src={entityImages[selectedEntities[0].id]}
                        className="h-full w-full"
                      />
                    </div>
                    <span className="truncate text-sm">
                      {selectedEntities[0].name}
                    </span>
                  </div>
                ) : (
                  <div className="flex items-center gap-1.5 overflow-hidden select-none">
                    {selectedEntities.slice(0, 5).map(entity => (
                      <div
                        key={entity.id}
                        className="h-5 w-5 flex-shrink-0 overflow-hidden rounded"
                      >
                        <EntityIcon
                          entity={entity}
                          src={entityImages[entity.id]}
                          className="h-full w-full"
                        />
                      </div>
                    ))}
                    {selectedEntities.length > 5 && (
                      <span className="text-xs text-muted-foreground">
                        +{selectedEntities.length - 5}
                      </span>
                    )}
                  </div>
                )
              ) : (
                <span className="text-muted-foreground">
                  {defaultPlaceholder}
                </span>
              )}
            </div>
          </Button>
        </PopoverTrigger>
        {hasTrailingControls && (
          <div className="-ml-px flex h-10 shrink-0 items-center rounded-r-md border-y border-r border-input bg-background px-1">
            {hasSelection && (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                aria-label={t.common.clear}
                title={t.common.clear}
                disabled={disabled}
                className="h-7 min-w-0 gap-1 rounded-md px-1.5 text-muted-foreground hover:text-foreground"
                onClick={() => {
                  onSelectionChange([])
                  setOpen(false)
                }}
              >
                {showSelectionCount && (
                  <span className="inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-secondary px-1 text-[11px] font-medium leading-none text-secondary-foreground tabular-nums">
                    {selectedEntities.length}
                  </span>
                )}
                <X className="h-3.5 w-3.5" aria-hidden="true" />
              </Button>
            )}
            {!hasSelection && showSelectionCount && (
              <Badge
                variant="secondary"
                className="px-1.5 text-[11px] leading-none"
              >
                {emptySelectionBadge}
              </Badge>
            )}
          </div>
        )}
      </div>
      <PopoverContent
        className="w-80 max-w-[calc(100vw-2rem)] p-0"
        align="start"
      >
        <div>
          {description && (
            <p className="text-xs text-muted-foreground px-0.5 m-1.5">
              {description}
            </p>
          )}
          <div className="grid grid-cols-3 p-1 max-h-52 overflow-y-auto">
            {displayEntities.map(entity => {
              const isSelected = selectedEntityIds.includes(entity.id)
              const hasWarning = entityWarning?.(entity) ?? false

              return (
                <button
                  key={entity.id}
                  type="button"
                  onClick={() => toggleEntity(entity.id)}
                  aria-pressed={isSelected}
                  className={cn(
                    "relative flex flex-col items-center gap-1 rounded-lg border p-1.5 m-1 transition-all hover:bg-accent select-none min-w-0",
                    isSelected
                      ? "border-primary bg-primary/5"
                      : "border-border/50 bg-background/50",
                  )}
                >
                  <div className="relative flex-shrink-0">
                    <div className="h-7 w-7 overflow-hidden rounded-md">
                      <EntityIcon
                        entity={entity}
                        src={entityImages[entity.id]}
                        className="h-full w-full"
                      />
                    </div>
                    {isSelected && (
                      <div className="absolute -bottom-1 -right-1 flex h-4 w-4 items-center justify-center rounded-full bg-primary">
                        <Check className="h-2.5 w-2.5 text-primary-foreground" />
                      </div>
                    )}
                    {hasWarning && (
                      <div className="absolute -top-1 -right-1 flex h-3.5 w-3.5 items-center justify-center rounded-full bg-amber-500">
                        <span className="text-[8px] font-bold text-white">
                          !
                        </span>
                      </div>
                    )}
                  </div>
                  <span className="max-w-full truncate text-[10px] leading-tight text-center select-none">
                    {entity.name}
                  </span>
                </button>
              )
            })}
          </div>
          {warningBanner}
        </div>
      </PopoverContent>
    </Popover>
  )
}
