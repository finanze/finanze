import { afterEach, beforeEach, expect, it, vi } from "vitest"
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react"
import { ErrorReportingToggle } from "@/components/telemetry/ErrorReportingToggle"
import { startHapticDetector } from "@/lib/mobile/hapticDetector"
import { I18nProvider } from "@/i18n"

const haptics = vi.hoisted(() => ({
  prepareHaptic: vi.fn(),
  triggerHaptic: vi.fn(),
}))
const telemetry = vi.hoisted(() => ({
  getCachedConsent: vi.fn(),
  loadConsent: vi.fn(),
  updateTelemetryConsent: vi.fn(),
}))

vi.mock("@/lib/capacitor/haptics", () => haptics)
vi.mock("@/lib/telemetry", () => telemetry)

let stop: () => void

beforeEach(() => {
  vi.clearAllMocks()
  telemetry.loadConsent.mockResolvedValue({ errorReporting: false })
  stop = startHapticDetector()
})

afterEach(() => {
  stop()
  cleanup()
})

it("gives no feedback for taps ignored while the choice is being saved", async () => {
  let finishSaving = () => {}
  telemetry.updateTelemetryConsent.mockReturnValue(
    new Promise<void>(resolve => (finishSaving = resolve)),
  )
  render(
    <I18nProvider>
      <ErrorReportingToggle />
    </I18nProvider>,
  )
  const control = await screen.findByRole("switch")

  fireEvent.click(control)
  fireEvent.click(control)
  expect(haptics.triggerHaptic).toHaveBeenCalledExactlyOnceWith("toggleOn")
  expect(telemetry.updateTelemetryConsent).toHaveBeenCalledOnce()

  telemetry.loadConsent.mockResolvedValue({ errorReporting: true })
  await act(async () => finishSaving())
  fireEvent.click(control)
  expect(haptics.triggerHaptic).toHaveBeenLastCalledWith("toggleOff")
})
