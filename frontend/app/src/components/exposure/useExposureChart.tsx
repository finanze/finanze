import {
  useEffect,
  useMemo,
  useState,
  type ComponentProps,
  type ReactNode,
} from "react"

import type { InvestmentDistributionChart } from "@/components/InvestmentDistributionChart"
import { ManualDialog } from "@/components/manual/ManualDialog"
import { Button } from "@/components/ui/Button"
import { LoadingSpinner } from "@/components/ui/LoadingSpinner"
import { Sensitive } from "@/components/ui/Sensitive"
import { useInstrumentExposure } from "@/context/InstrumentExposureContext"
import { useI18n } from "@/i18n"
import { formatCurrency } from "@/lib/formatters"
import type {
  ExposureCode,
  ExposureDimension,
} from "@/types/instrumentExposure"
import {
  distributeExposure,
  exposureColor,
  exposureParts,
  type ExposurePosition,
  type ExposureSlice,
} from "@/utils/instrumentExposure"
import { ExposureEditor } from "./ExposureEditor"
import { ExposureLegend } from "./ExposureLegend"
import { ExposureSliceDialog } from "./ExposureSliceDialog"
import { RegionMap } from "./RegionMap"

interface ExposureView {
  slices: ExposureSlice[]
  select: (code: ExposureCode) => void
  /** In place of the slices until they are loaded, or when that fails. */
  emptyContent: ReactNode
  dialogs: ReactNode
}

/** How some positions are spread by region or by sector, and the dialogs to
 * look into it. */
export function useExposureView(
  positions: ExposurePosition[],
  dimension: ExposureDimension | null,
  currency: string,
): ExposureView {
  const { t } = useI18n()
  const { holdings, byKey, failed, refresh } = useInstrumentExposure(
    dimension !== null,
  )
  const [openSlice, setOpenSlice] = useState<ExposureCode | null>(null)
  const [editedKey, setEditedKey] = useState<string | null>(null)

  const slices = useMemo(
    () =>
      dimension && holdings
        ? distributeExposure(positions, byKey, dimension)
        : [],
    [positions, byKey, holdings, dimension],
  )
  const parts = useMemo(
    () =>
      dimension && openSlice
        ? exposureParts(openSlice, positions, byKey, dimension)
        : [],
    [positions, byKey, dimension, openSlice],
  )
  // once its last holding is classified there is nothing left to show
  useEffect(() => {
    if (openSlice && parts.length === 0) setOpenSlice(null)
  }, [openSlice, parts])
  const edited = editedKey ? byKey.get(editedKey) : undefined

  return {
    slices,
    select: setOpenSlice,
    emptyContent: holdings ? undefined : failed ? (
      <div className="space-y-3 text-center text-sm" role="alert">
        <p>{t.exposure.loadError}</p>
        <Button variant="outline" size="sm" onClick={() => void refresh()}>
          {t.common.retry}
        </Button>
      </div>
    ) : (
      <LoadingSpinner size="lg" />
    ),
    dialogs: dimension && (
      <>
        <ManualDialog
          open={parts.length > 0 && !edited}
          onClose={() => setOpenSlice(null)}
        >
          {openSlice && (
            <ExposureSliceDialog
              code={openSlice}
              dimension={dimension}
              percentage={
                slices.find(({ code }) => code === openSlice)?.percentage ?? 0
              }
              parts={parts}
              byKey={byKey}
              currency={currency}
              onSelect={setEditedKey}
              onClose={() => setOpenSlice(null)}
            />
          )}
        </ManualDialog>
        <ManualDialog open={!!edited} onClose={() => setEditedKey(null)}>
          {edited && (
            <ExposureEditor
              key={edited.key}
              holding={edited}
              initialDimension={dimension}
              onClose={() => setEditedKey(null)}
            />
          )}
        </ManualDialog>
      </>
    ),
  }
}

/** The views by region and by sector of the distribution chart of a page. */
export function useExposureChart(
  positions: ExposurePosition[],
  dimension: ExposureDimension | null,
  currency: string,
): {
  /** What the chart shows instead, null for its other views. */
  chartProps: Partial<ComponentProps<typeof InvestmentDistributionChart>> | null
  dialogs: ReactNode
} {
  const { t, locale } = useI18n()
  const { slices, select, emptyContent, dialogs } = useExposureView(
    positions,
    dimension,
    currency,
  )
  if (!dimension) return { chartProps: null, dialogs: null }

  return {
    chartProps: {
      data: slices.map(({ code, value, percentage }) => ({
        id: code,
        name: t.exposure.codes[code],
        value,
        percentage,
        color: exposureColor(code),
      })),
      chart: dimension === "REGION" && (
        <RegionMap
          slices={slices}
          currency={currency}
          onSelect={select}
          caption={
            <span className="text-xl font-light">
              <Sensitive>
                {formatCurrency(
                  slices.reduce((sum, { value }) => sum + value, 0),
                  locale,
                  currency,
                )}
              </Sensitive>
            </span>
          }
        />
      ),
      orbitBubbles: undefined,
      chartHeightClassName: "h-[300px] md:h-[380px]",
      onSliceClick: slice => select(slice.id as ExposureCode),
      footer: (
        <ExposureLegend
          dimension={dimension}
          slices={slices}
          onSelect={select}
        />
      ),
      emptyContent,
    },
    dialogs,
  }
}
