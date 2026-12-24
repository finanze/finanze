import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, render, screen } from "@testing-library/react"
import { AddWalletForm } from "@/components/AddWalletForm"
import { ModalRegistryProvider } from "@/context/ModalRegistryContext"
import en from "@/i18n/locales/en.json"
import { ExternalIntegrationStatus, type Entity } from "@/types"

const { state } = vi.hoisted(() => ({
  state: { integrations: [] as unknown[] },
}))

vi.mock("@/i18n", () => ({
  useI18n: () => ({ t: en, locale: "en-US" }),
}))
vi.mock("@/context/AppContext", () => ({
  useAppContext: () => ({
    externalIntegrations: state.integrations,
    externalIntegrationsLoading: false,
    fetchExternalIntegrations: vi.fn(),
  }),
}))
vi.mock("@/services/api", () => ({
  setupIntegration: vi.fn(),
  deriveCryptoAddresses: vi.fn(),
}))

const PRIVACY_URL = "https://mcp.btb.finance/privacy"

function renderForm(
  id: string,
  status: ExternalIntegrationStatus,
  payload_schema?: Record<string, string>,
) {
  state.integrations = [{ id, name: id, status, payload_schema }]
  render(
    <ModalRegistryProvider>
      <AddWalletForm
        entity={
          {
            id: "entity",
            name: "Entity",
            required_external_integrations: [id],
          } as unknown as Entity
        }
        onSubmit={vi.fn()}
        onCancel={vi.fn()}
      />
    </ModalRegistryProvider>,
  )
}

describe("AddWalletForm", () => {
  afterEach(cleanup)

  it("shows the privacy note before the form enables BTB Finance", () => {
    renderForm("BTB_FINANCE", ExternalIntegrationStatus.OFF)

    expect(
      screen.getByText(/Your public wallet addresses are sent to BTB Finance/),
    ).toBeInTheDocument()
    expect(
      screen.getByRole("link", { name: "privacy policy" }),
    ).toHaveAttribute("href", PRIVACY_URL)
  })

  it("does not repeat it once BTB Finance is enabled", () => {
    renderForm("BTB_FINANCE", ExternalIntegrationStatus.ON)

    expect(screen.queryByText(/sent to BTB Finance/)).not.toBeInTheDocument()
  })

  it("only asks for the credentials of an integration that needs them", () => {
    renderForm("ZERION", ExternalIntegrationStatus.OFF, { api_key: "API key" })

    expect(screen.getByLabelText("API key")).toBeInTheDocument()
    expect(screen.queryByRole("link")).not.toBeInTheDocument()
  })
})
