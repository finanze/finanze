import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react"
import { useState } from "react"
import { MemoryRouter } from "react-router-dom"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import {
  ai,
  provider,
  resetExposures,
  WITH_WEB,
  WITHOUT_WEB,
} from "../exposure/setup"
import { AIModelPicker } from "@/components/ai/AIModelPicker"
import {
  useAIModelOptions,
  type AIModelOption,
} from "@/hooks/useAIModelOptions"
import en from "@/i18n/locales/en.json"
import { AITask } from "@/types/ai"

const copy = en.aiModelPicker
const chosen = vi.fn()

function Picker() {
  const models = useAIModelOptions(AITask.INSTRUMENT_DATA)
  const [value, setValue] = useState<AIModelOption | null>(null)
  return (
    <AIModelPicker
      models={models}
      value={value}
      onChange={option => {
        chosen(option)
        setValue(option)
      }}
      label="Model"
    />
  )
}

const open = async () => {
  render(<Picker />, { wrapper: MemoryRouter })
  fireEvent.click(await screen.findByTestId("ai-model-picker"))
}
const write = (model: string) => {
  fireEvent.change(screen.getByPlaceholderText(copy.otherModel), {
    target: { value: model },
  })
  fireEvent.click(screen.getByRole("button", { name: copy.use }))
}

beforeEach(() => {
  resetExposures()
  chosen.mockReset()
  vi.spyOn(console, "error").mockImplementation(() => {})
})
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe("AIModelPicker", () => {
  it("goes through the models of the settings unless one is chosen", async () => {
    ai.entries = [WITHOUT_WEB, WITH_WEB]
    await open()

    await waitFor(() =>
      expect(screen.getByTestId("ai-model-picker")).toHaveTextContent(
        "Basic, Luna",
      ),
    )
    expect(ai.getAIProviders).toHaveBeenCalledWith(AITask.INSTRUMENT_DATA)
    expect(screen.getByRole("radio", { name: /Automatic/ })).toBeChecked()
    expect(screen.getByRole("radio", { name: /Luna/ })).toHaveTextContent(
      en.settings.aiModalities.WEB_SEARCH,
    )

    fireEvent.click(screen.getByRole("radio", { name: /Luna/ }))
    expect(chosen).toHaveBeenCalledWith({
      entry: WITH_WEB,
      name: "Luna",
      webSearch: true,
    })
  })

  it("leaves out the providers not connected and the models that cannot", async () => {
    ai.entries = []
    ai.getAIProviders.mockResolvedValue({
      providers: [
        provider({ dynamic_models: true }),
        provider({ id: "ANTHROPIC", connected: false }),
      ],
    })
    ai.getAIModels.mockResolvedValue({
      models: [
        { id: "a", name: "Able", probabilistic: true },
        { id: "b", name: "Unable", probabilistic: true, eligible: false },
      ],
    })
    await open()

    expect(await screen.findByRole("radio", { name: "Able" })).toBeEnabled()
    expect(screen.getAllByRole("group")).toHaveLength(1)
    expect(screen.queryByRole("radio", { name: "Unable" })).toBeNull()
    const automatic = screen.getByRole("radio", { name: /Automatic/ })
    expect(automatic).toBeDisabled()
    expect(automatic).not.toBeChecked()
  })

  it("takes a model the user writes when it exists", async () => {
    ai.getAIProviders.mockResolvedValue({
      providers: [provider({ custom_models: true })],
    })
    ai.validateAIModel.mockResolvedValueOnce({
      valid: false,
      name: null,
      capabilities: [],
    })
    await open()
    await screen.findByRole("radio", { name: /Luna/ })

    write("nothing")
    expect(await screen.findByRole("alert")).toHaveTextContent(
      en.labels.external.modelInvalid,
    )
    expect(chosen).not.toHaveBeenCalled()

    ai.validateAIModel.mockResolvedValueOnce({
      valid: true,
      name: "Nova",
      capabilities: ["WEB_SEARCH"],
    })
    write("nova")
    await waitFor(() =>
      expect(chosen).toHaveBeenCalledWith({
        entry: { provider: "OPENAI", model: "nova" },
        name: "Nova",
        webSearch: true,
      }),
    )
  })

  it("offers to connect a provider when there is none", async () => {
    ai.getAIProviders.mockResolvedValue({ providers: [] })
    render(<Picker />, { wrapper: MemoryRouter })

    expect(await screen.findByText(copy.noProviders)).toBeInTheDocument()
    expect(screen.getByRole("button", { name: copy.connect })).toBeEnabled()
  })

  it("still offers the models of the settings when the list fails", async () => {
    ai.getAIProviders.mockResolvedValue({
      providers: [provider({ dynamic_models: true })],
    })
    ai.getAIModels.mockRejectedValue(new Error("no"))
    await open()

    expect(
      await screen.findByText(en.labels.external.modelsError),
    ).toBeInTheDocument()
    expect(screen.getByRole("radio", { name: "luna" })).toBeEnabled()
  })
})
