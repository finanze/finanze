import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react"
import { useState } from "react"
import { MemoryRouter } from "react-router-dom"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { exposures, holding, known, resetExposures } from "../exposure/setup"
import {
  PortfolioDonutChart,
  type DistributionView,
} from "@/components/dashboard/PortfolioDonutChart"
import en from "@/i18n/locales/en.json"
import type { ExposurePosition } from "@/utils/instrumentExposure"

const world = { name: "World ETF", isin: "WORLD", value: 900 }
const unknown = { name: "New fund", isin: "NEW", value: 100 }

function Chart({ positions }: { positions: ExposurePosition[] }) {
  const [view, setView] = useState<DistributionView>("by-asset")
  return (
    <MemoryRouter>
      <PortfolioDonutChart
        totalValue={5000}
        investedAmount={4000}
        gainPercentage={25}
        currency="EUR"
        assetDistribution={[
          { type: "FUND", value: 1000, percentage: 20 },
          { type: "CASH", value: 4000, percentage: 80 },
        ]}
        entityDistribution={[]}
        entityColorMap={new Map()}
        entities={[]}
        exposurePositions={positions}
        distributionView={view}
        setDistributionView={setView}
        dashboardOptions={{
          includePending: true,
          includeLoans: true,
          includeCardExpenses: true,
          includeRealEstate: true,
          includeResidences: true,
          compactNumbers: true,
        }}
        setDashboardOptions={vi.fn()}
      />
    </MemoryRouter>
  )
}

const show = (name: string) =>
  fireEvent.click(screen.getByRole("tab", { name }))
const tile = (name: string) =>
  screen.getByRole("button", { name: RegExp(name) })

beforeEach(() => {
  resetExposures()
  exposures.holdings = [
    holding({
      key: "WORLD",
      region: known("REGION", { UNITED_STATES: 70, JAPAN: 30 }),
      sector: known("SECTOR", { TECHNOLOGY: 100 }),
    }),
    holding({ key: "NEW", name: "New fund" }),
  ]
})
afterEach(cleanup)

describe("PortfolioDonutChart by region and by sector", () => {
  it("is about the stocks and funds, not about all there is", () => {
    render(<Chart positions={[world, unknown]} />)
    expect(screen.getByText(/5K/)).toBeInTheDocument()

    show(en.exposure.region)

    expect(screen.getByText(en.exposure.stocksAndFunds)).toBeInTheDocument()
    expect(screen.getByText(/1K/)).toBeInTheDocument()
    expect(screen.queryByText(/25/)).toBeNull()
    expect(tile("United States")).toHaveTextContent("63.0%")
    expect(tile("Japan")).toHaveTextContent("27.0%")
    expect(tile("No data")).toHaveTextContent("10.0%")
  })

  it("tells the sectors by an icon and the regions by a dot", () => {
    render(<Chart positions={[world, unknown]} />)

    show(en.exposure.sector)
    expect(tile("Technology").querySelector("svg")).not.toBeNull()
    expect(tile("No data").querySelector("svg")).not.toBeNull()

    show(en.exposure.region)
    expect(tile("Japan").querySelector("svg")).toBeNull()
  })

  it("shows the regions on a map, where they open too", () => {
    render(<Chart positions={[world, unknown]} />)
    show(en.exposure.sector)
    expect(screen.queryByTestId("region-map")).toBeNull()

    show(en.exposure.region)
    const onMap = (code: string) =>
      screen.getByTestId("region-map").querySelector(`[data-region=${code}]`)!
    fireEvent.pointerMove(onMap("JAPAN"))
    expect(screen.getByTestId("region-map")).toHaveTextContent("Japan27.0%")

    // nothing is held there
    fireEvent.click(onMap("AFRICA"))
    expect(screen.queryByTestId("exposure-slice")).toBeNull()
    fireEvent.click(onMap("JAPAN"))
    expect(screen.getByTestId("exposure-slice")).toHaveTextContent("World ETF")
  })

  it("shows only the largest ones until the rest are asked for", () => {
    exposures.holdings = [
      holding({
        key: "WORLD",
        sector: known("SECTOR", {
          TECHNOLOGY: 28,
          FINANCIAL_SERVICES: 16,
          INDUSTRIALS: 12,
          CONSUMER_CYCLICAL: 11,
          HEALTHCARE: 10,
          COMMUNICATION_SERVICES: 8,
          CONSUMER_DEFENSIVE: 6,
          ENERGY: 5,
          UTILITIES: 4,
        }),
      }),
    ]
    render(<Chart positions={[world]} />)
    show(en.exposure.sector)
    expect(screen.queryByRole("button", { name: /Utilities/ })).toBeNull()

    const rest = tile(String.raw`Show \+2`)
    expect(rest).toHaveTextContent("9.0%")
    fireEvent.click(rest)
    expect(tile("Utilities")).toHaveTextContent("4.0%")

    fireEvent.click(tile(en.common.showLess))
    expect(screen.queryByRole("button", { name: /Utilities/ })).toBeNull()
  })

  it("lists what is in one, to classify it from there", () => {
    render(<Chart positions={[world, unknown]} />)
    show(en.exposure.sector)

    fireEvent.click(tile("No data"))
    const slice = screen.getByTestId("exposure-slice")
    expect(slice).toHaveTextContent(en.exposure.classify.SECTOR)
    fireEvent.click(within(slice).getByRole("button", { name: /New fund/ }))

    expect(screen.getByTestId("exposure-editor")).toHaveTextContent("New fund")
  })

  it("can be tried again when they could not be loaded", () => {
    exposures.holdings = null
    exposures.failed = true
    render(<Chart positions={[world]} />)
    show(en.exposure.region)

    fireEvent.click(screen.getByRole("button", { name: en.common.retry }))

    expect(exposures.refresh).toHaveBeenCalledOnce()
  })

  it("is not offered without stocks or funds", () => {
    const { rerender } = render(<Chart positions={[world]} />)
    show(en.exposure.region)

    rerender(<Chart positions={[]} />)

    expect(screen.getAllByRole("tab")).toHaveLength(2)
    expect(screen.getByRole("tab", { selected: true })).toHaveTextContent(
      en.dashboard.assetDistributionByType,
    )
  })
})
