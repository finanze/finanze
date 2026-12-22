import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react"
import {
  ExternalEntityConnectionModals,
  useExternalEntityConnection,
} from "@/components/ExternalEntityConnection"
import en from "@/i18n/locales/en.json"
import es from "@/i18n/locales/es.json"
import {
  EntityType,
  ExternalEntitySetupResponseCode,
  ExternalIntegrationStatus,
  ExternalIntegrationType,
} from "@/types"
import {
  connectExternalEntity,
  getExternalEntityCandidates,
} from "@/services/api"

const { state, app, workflow } = vi.hoisted(() => ({
  state: {
    integrations: [] as unknown[],
    locale: "en-US" as "en-US" | "es-ES",
    taxResidenceCountry: null as string | null,
    detectedCountry: null as { code: string; isFallback: boolean } | null,
  },
  app: {
    fetchEntities: vi.fn(),
    showToast: vi.fn(),
    fetchExternalIntegrations: vi.fn(),
  },
  workflow: { setView: vi.fn() },
}))

vi.mock("@/i18n", () => ({
  useI18n: () => ({
    t: state.locale === "es-ES" ? es : en,
    locale: state.locale,
  }),
}))
vi.mock("@/context/AppContext", () => ({
  useAppContext: () => ({
    ...app,
    externalIntegrations: state.integrations,
    settings: { general: { taxResidenceCountry: state.taxResidenceCountry } },
  }),
}))
vi.mock("@/context/EntityWorkflowContext", () => ({
  useEntityWorkflow: () => workflow,
}))
vi.mock("@/services/api", () => ({
  connectExternalEntity: vi.fn(),
  getExternalEntityCandidates: vi.fn(),
  completeExternalEntityConnection: vi.fn(),
  disconnectExternalEntity: vi.fn(),
  getImageUrl: vi.fn(),
}))
vi.mock("@/lib/platform", () => ({
  isNativeMobile: () => false,
  isWeb: () => false,
}))
vi.mock("@/lib/externalAuth", () => ({
  INTEGRATION_OAUTH_PARAM: "integration_oauth",
  closeExternalAuthBrowser: vi.fn(),
  openExternalAuthLink: vi.fn(),
}))
vi.mock("@/hooks/useDetectedCountry", () => ({
  useDetectedCountry: () => state.detectedCountry,
}))
vi.mock("@/hooks/useModalBackHandler", () => ({
  useModalBackHandler: vi.fn(),
}))

const enableBanking = {
  id: "ENABLE_BANKING",
  name: "Enable Banking",
  status: ExternalIntegrationStatus.ON,
  type: ExternalIntegrationType.ENTITY_PROVIDER,
  available: true,
}

function Harness() {
  const conn = useExternalEntityConnection()
  return (
    <>
      <button onClick={conn.openAddExternalEntity}>open</button>
      <ExternalEntityConnectionModals conn={conn} />
    </>
  )
}

function bank(name: string, psuTypes: string[] | null) {
  return {
    id: `ES:${name}`,
    name,
    bic: `${name.toUpperCase().replace(/\s/g, "")}ESMM`,
    type: EntityType.FINANCIAL_INSTITUTION,
    icon: null,
    psu_types: psuTypes,
  }
}

async function openInstitution(name: string, psuTypes: string[] | null) {
  vi.mocked(getExternalEntityCandidates).mockResolvedValue({
    entities: [bank(name, psuTypes)],
  })
  render(<Harness />)
  fireEvent.click(screen.getByRole("button", { name: "open" }))
  fireEvent.click(screen.getByText("ES"))
  fireEvent.click(await screen.findByText(name))
}

describe("ExternalEntityConnection PSU type", () => {
  beforeEach(() => {
    vi.clearAllMocks()
    state.locale = "en-US"
    state.integrations = [enableBanking]
    vi.mocked(connectExternalEntity).mockResolvedValue({
      code: ExternalEntitySetupResponseCode.ALREADY_LINKED,
    })
  })

  afterEach(() => {
    cleanup()
  })

  it("localizes the provider label without translating institution names", async () => {
    state.locale = "es-ES"
    state.integrations = [{ ...enableBanking, name: "Database name" }]
    await openInstitution("Original bank name", ["personal"])
    expect(
      screen.getByText(es.entities.via.replace("{provider}", "Enable Banking")),
    ).toBeInTheDocument()
    expect(screen.getAllByText("Original bank name").length).toBeGreaterThan(0)
    expect(screen.queryByText("Database name")).not.toBeInTheDocument()
  })

  it("expands a bank that lists both types and connects with the chosen type", async () => {
    await openInstitution("Dual Bank", ["personal", "business"])

    expect(
      screen.getByRole("group", { name: en.entities.psuTypeTitle }),
    ).toBeInTheDocument()
    fireEvent.click(
      screen.getByRole("button", { name: en.entities.psuTypeBusiness }),
    )

    await waitFor(() =>
      expect(screen.getAllByText(en.entities.psuTypeBusiness)).toHaveLength(1),
    )
    expect(screen.getByText(en.entities.psuTypeTitle)).toBeInTheDocument()
    fireEvent.click(screen.getByRole("button", { name: en.common.confirm }))

    await waitFor(() =>
      expect(connectExternalEntity).toHaveBeenCalledWith(
        expect.objectContaining({
          institution_id: "ES:Dual Bank",
          provider: "ENABLE_BANKING",
          psu_type: "business",
        }),
      ),
    )
  })

  it("connects a single-type bank without expanding it", async () => {
    await openInstitution("Business Only", ["business"])

    expect(
      screen.queryByRole("group", { name: en.entities.psuTypeTitle }),
    ).not.toBeInTheDocument()
    expect(
      await screen.findByText(en.entities.psuTypeBusiness),
    ).toBeInTheDocument()
    fireEvent.click(screen.getByRole("button", { name: en.common.confirm }))

    await waitFor(() =>
      expect(connectExternalEntity).toHaveBeenCalledWith(
        expect.objectContaining({
          institution_id: "ES:Business Only",
          psu_type: "business",
        }),
      ),
    )
  })

  it("sends no psu_type and shows no account type when the bank does not list types", async () => {
    await openInstitution("Legacy Bank", null)

    await screen.findByRole("button", { name: en.common.confirm })
    expect(screen.queryByText(en.entities.psuTypeTitle)).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole("button", { name: en.common.confirm }))

    await waitFor(() => expect(connectExternalEntity).toHaveBeenCalledTimes(1))
    const [request] = vi.mocked(connectExternalEntity).mock.calls[0]
    expect(request).not.toHaveProperty("psu_type")
  })

  it("collapses an expanded bank when its card is clicked again", async () => {
    await openInstitution("Dual Bank", ["personal", "business"])
    expect(
      screen.getByRole("group", { name: en.entities.psuTypeTitle }),
    ).toBeInTheDocument()

    fireEvent.click(screen.getByText("Dual Bank"))

    await waitFor(() =>
      expect(
        screen.queryByText(en.entities.psuTypeBusiness),
      ).not.toBeInTheDocument(),
    )
    expect(connectExternalEntity).not.toHaveBeenCalled()
  })

  it("collapses an expanded bank when another bank is selected", async () => {
    vi.mocked(getExternalEntityCandidates).mockResolvedValue({
      entities: [
        bank("Dual Bank", ["personal", "business"]),
        bank("Business Only", ["business"]),
      ],
    })
    render(<Harness />)
    fireEvent.click(screen.getByRole("button", { name: "open" }))
    fireEvent.click(screen.getByText("ES"))
    fireEvent.click(await screen.findByText("Dual Bank"))
    expect(
      screen.getByRole("group", { name: en.entities.psuTypeTitle }),
    ).toBeInTheDocument()

    fireEvent.click(screen.getByText("Business Only"))

    await waitFor(() =>
      expect(screen.getAllByText(en.entities.psuTypeBusiness)).toHaveLength(1),
    )
    expect(screen.getByText(en.entities.psuTypeTitle)).toBeInTheDocument()
  })

  it("shows the bank logo in the Enable Banking confirmation", async () => {
    vi.mocked(getExternalEntityCandidates).mockResolvedValue({
      entities: [
        {
          ...bank("Logo Bank", ["business"]),
          icon: "https://example.com/logo.png",
        },
      ],
    })
    render(<Harness />)
    fireEvent.click(screen.getByRole("button", { name: "open" }))
    fireEvent.click(screen.getByText("ES"))
    fireEvent.click(await screen.findByText("Logo Bank"))

    await waitFor(() =>
      expect(screen.getAllByRole("img", { name: "Logo Bank" })).toHaveLength(2),
    )
  })
})

describe("ExternalEntityConnection country", () => {
  beforeEach(() => {
    vi.clearAllMocks()
    state.locale = "en-US"
    state.integrations = [enableBanking]
    state.taxResidenceCountry = null
    vi.mocked(getExternalEntityCandidates).mockResolvedValue({
      entities: [bank("Any Bank", null)],
    })
  })

  afterEach(() => {
    cleanup()
    state.taxResidenceCountry = null
    state.detectedCountry = null
  })

  const open = () => {
    render(<Harness />)
    fireEvent.click(screen.getByRole("button", { name: "open" }))
  }
  const changeCountry = () =>
    screen.queryByRole("button", { name: en.entities.changeCountry })

  it("starts with the country of tax residence and lets the user change it", async () => {
    state.taxResidenceCountry = "PT"
    open()

    expect(await screen.findByText("Any Bank")).toBeInTheDocument()
    expect(getExternalEntityCandidates).toHaveBeenCalledExactlyOnceWith(
      "PT",
      "ENABLE_BANKING",
    )

    fireEvent.click(changeCountry()!)
    fireEvent.click(screen.getByText("FR"))

    await waitFor(() =>
      expect(getExternalEntityCandidates).toHaveBeenLastCalledWith(
        "FR",
        "ENABLE_BANKING",
      ),
    )
  })

  it.each([null, "MX"])(
    "asks for the country when the tax residence is %s",
    country => {
      state.taxResidenceCountry = country
      open()

      expect(changeCountry()).not.toBeInTheDocument()
      expect(screen.getByText("ES")).toBeInTheDocument()
      expect(getExternalEntityCandidates).not.toHaveBeenCalled()
    },
  )

  it.each([
    [null, "PT"],
    ["FR", "FR"],
  ])(
    "with %s chosen and Portugal detected it starts with %s",
    async (chosen, expected) => {
      state.taxResidenceCountry = chosen
      state.detectedCountry = { code: "PT", isFallback: false }
      open()

      expect(await screen.findByText("Any Bank")).toBeInTheDocument()
      expect(getExternalEntityCandidates).toHaveBeenCalledExactlyOnceWith(
        expected,
        "ENABLE_BANKING",
      )
    },
  )

  it("waits for the provider when there are several", async () => {
    state.taxResidenceCountry = "ES"
    state.integrations = [
      enableBanking,
      { ...enableBanking, id: "GOCARDLESS", name: "GoCardless" },
    ]
    open()
    expect(getExternalEntityCandidates).not.toHaveBeenCalled()

    fireEvent.click(screen.getByRole("button", { name: /GoCardless/ }))

    expect(await screen.findByText("Any Bank")).toBeInTheDocument()
    expect(getExternalEntityCandidates).toHaveBeenCalledExactlyOnceWith(
      "ES",
      "GOCARDLESS",
    )
  })

  it("ignores the banks of the previous country when they arrive late", async () => {
    state.taxResidenceCountry = "ES"
    const spanish = Promise.withResolvers<{
      entities: ReturnType<typeof bank>[]
    }>()
    vi.mocked(getExternalEntityCandidates)
      .mockReturnValueOnce(spanish.promise)
      .mockResolvedValueOnce({ entities: [bank("French Bank", null)] })
    open()

    fireEvent.click(changeCountry()!)
    fireEvent.click(screen.getByText("FR"))
    expect(await screen.findByText("French Bank")).toBeInTheDocument()

    await act(async () =>
      spanish.resolve({ entities: [bank("Spanish Bank", null)] }),
    )

    expect(screen.queryByText("Spanish Bank")).not.toBeInTheDocument()
    expect(screen.getByText("French Bank")).toBeInTheDocument()
  })
})
