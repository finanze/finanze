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
  type Entity,
  EntityOrigin,
  EntityType,
  ExternalEntitySetupResponseCode,
  ExternalIntegrationStatus,
  ExternalIntegrationType,
} from "@/types"
import {
  completeExternalEntityConnection,
  connectExternalEntity,
  getExternalEntityCandidates,
} from "@/services/api"
import { openExternalAuthLink, openExternalAuthPage } from "@/lib/externalAuth"
import { copyToClipboard } from "@/lib/clipboard"

const { state, app, workflow } = vi.hoisted(() => ({
  state: {
    integrations: [] as unknown[],
    entities: [] as unknown[],
    locale: "en-US" as "en-US" | "es-ES",
    taxResidenceCountry: null as string | null,
    detectedCountry: null as { code: string; isFallback: boolean } | null,
    isWeb: false,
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
    entities: state.entities,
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
  isWeb: () => state.isWeb,
}))
vi.mock("@/lib/externalAuth", () => ({
  INTEGRATION_OAUTH_PARAM: "integration_oauth",
  closeExternalAuthBrowser: vi.fn(),
  openExternalAuthLink: vi.fn(),
  openExternalAuthPage: vi.fn(),
}))
vi.mock("@/lib/clipboard", () => ({ copyToClipboard: vi.fn() }))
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

const linkedBank = {
  id: "bank-1",
  name: "Any Bank",
  external_entity_id: "ext-1",
  provider: "ENABLE_BANKING",
} as Entity

function Harness() {
  const conn = useExternalEntityConnection()
  return (
    <>
      <button onClick={conn.openAddExternalEntity}>open</button>
      <button onClick={() => conn.handleContinueExternalEntityLink(linkedBank)}>
        continue link
      </button>
      <button onClick={() => conn.handleRelinkExternalProvided(linkedBank)}>
        relink
      </button>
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

describe("ExternalEntityConnection without shared accounts", () => {
  const copy = en.entities.sharedAccounts
  const RETURN_URL = "finanze://external/complete?code=auth-code&state=ext-1"
  const noAccounts = Object.assign(new Error("Conflict"), {
    status: 409,
    code: "EXTERNAL_ENTITY_NO_ACCOUNTS",
  })
  let returnFromBank: (payload: { url: string }) => Promise<void>

  beforeEach(() => {
    vi.clearAllMocks()
    state.locale = "en-US"
    state.integrations = [enableBanking]
    state.entities = [
      { id: "other", name: "Other Bank", external_entity_id: null },
      {
        id: "bank-1",
        name: "Any Bank",
        origin: EntityOrigin.EXTERNALLY_PROVIDED,
        external_entity_id: "ext-1",
        provider: "ENABLE_BANKING",
        icon_url: "https://example.com/logo.png",
      },
    ]
    vi.stubGlobal("ipcAPI", {
      onExternalCompleteUrl: (callback: typeof returnFromBank) => {
        returnFromBank = callback
        return () => {}
      },
    })
    vi.mocked(connectExternalEntity).mockResolvedValue({
      code: ExternalEntitySetupResponseCode.CONTINUE_WITH_LINK,
      link: "https://bank.test/authorize",
      id: "ext-1",
    })
  })

  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
    state.entities = []
  })

  const comeBack = async (error: unknown) => {
    vi.mocked(completeExternalEntityConnection).mockRejectedValueOnce(error)
    render(<Harness />)
    await act(() => returnFromBank({ url: RETURN_URL }))
  }

  it("explains how to add the accounts instead of showing an error", async () => {
    await comeBack(noAccounts)

    expect(screen.getByText(copy.title)).toBeInTheDocument()
    expect(screen.getByText("Add your Any Bank accounts")).toBeInTheDocument()
    expect(app.showToast).not.toHaveBeenCalled()
    expect(workflow.setView).not.toHaveBeenCalled()
    expect(app.fetchEntities).toHaveBeenCalled()

    fireEvent.click(screen.getByRole("button", { name: copy.openPanel }))

    expect(openExternalAuthPage).toHaveBeenCalledExactlyOnceWith(
      "https://enablebanking.com/cp/applications",
    )
    expect(screen.getByText(copy.title)).toBeInTheDocument()
  })

  it("connects the same bank again from the guide", async () => {
    await comeBack(noAccounts)

    await act(async () =>
      fireEvent.click(screen.getByRole("button", { name: copy.retry })),
    )

    expect(connectExternalEntity).toHaveBeenCalledExactlyOnceWith({
      external_entity_id: "ext-1",
      completion_url: undefined,
    })
    expect(openExternalAuthLink).toHaveBeenCalledExactlyOnceWith(
      "https://bank.test/authorize",
    )
    expect(screen.queryByText(copy.title)).not.toBeInTheDocument()
    expect(
      screen.getByText(en.entities.providerLinkInstructions),
    ).toBeInTheDocument()

    vi.mocked(completeExternalEntityConnection).mockResolvedValueOnce()
    await act(() => returnFromBank({ url: RETURN_URL }))

    expect(app.showToast).toHaveBeenCalledExactlyOnceWith(
      en.entities.externalLinkSuccess,
      "success",
    )
  })

  it("keeps the guide open when connecting again fails", async () => {
    await comeBack(noAccounts)
    vi.mocked(connectExternalEntity).mockRejectedValueOnce(new Error("boom"))

    await act(async () =>
      fireEvent.click(screen.getByRole("button", { name: copy.retry })),
    )

    expect(app.showToast).toHaveBeenCalledExactlyOnceWith(
      en.entities.externalLinkError,
      "error",
    )
    expect(screen.getByText(copy.title)).toBeInTheDocument()
    expect(screen.getByRole("button", { name: copy.retry })).toBeEnabled()
  })

  it("shows the general error for any other failure", async () => {
    await comeBack(Object.assign(new Error("Error"), { status: 500 }))

    expect(app.showToast).toHaveBeenCalledExactlyOnceWith(
      en.entities.externalLinkError,
      "error",
    )
    expect(screen.queryByText(copy.title)).not.toBeInTheDocument()
  })
})

describe("ExternalEntityConnection with the redirect URL missing", () => {
  const copy = en.entities.redirectUrl
  const REDIRECT_URL = "https://finanze.me/eb/v1/entity/callback/"
  const redirectNotAllowed = Object.assign(new Error("Conflict"), {
    status: 409,
    code: "EXTERNAL_PROVIDER_REDIRECT_NOT_ALLOWED",
  })
  const continueWithLink = {
    code: ExternalEntitySetupResponseCode.CONTINUE_WITH_LINK,
    link: "https://bank.test/authorize",
    id: "ext-1",
  }

  beforeEach(() => {
    vi.clearAllMocks()
    state.locale = "en-US"
    state.integrations = [enableBanking]
    vi.mocked(connectExternalEntity).mockRejectedValueOnce(redirectNotAllowed)
  })

  afterEach(() => {
    cleanup()
    vi.mocked(connectExternalEntity).mockReset()
  })

  const connectNewBank = async () => {
    await openInstitution("Any Bank", ["business"])
    fireEvent.click(
      await screen.findByRole("button", { name: en.common.confirm }),
    )
    await screen.findByText(copy.title)
  }
  const retry = () =>
    act(async () =>
      fireEvent.click(screen.getByRole("button", { name: copy.retry })),
    )

  it("explains which URL to add and lets the user copy it", async () => {
    vi.mocked(copyToClipboard).mockResolvedValueOnce(true)
    await connectNewBank()

    expect(app.showToast).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole("button", { name: REDIRECT_URL }))

    expect(copyToClipboard).toHaveBeenCalledExactlyOnceWith(REDIRECT_URL)
    expect(await screen.findByTitle(en.common.copied)).toBeInTheDocument()
  })

  it("uses the same URL as the setup guide", () => {
    for (const locale of [en, es]) {
      const { steps } = locale.settings.integration.ENABLE_BANKING.hint
      expect(JSON.stringify(steps)).toContain(`"url":"${REDIRECT_URL}"`)
    }
  })

  it("connects the same new bank again from the guide", async () => {
    await connectNewBank()
    vi.mocked(connectExternalEntity).mockResolvedValueOnce(continueWithLink)

    await retry()

    const [first, second] = vi.mocked(connectExternalEntity).mock.calls
    expect(first[0]).toMatchObject({
      institution_id: "ES:Any Bank",
      psu_type: "business",
    })
    expect(second).toEqual(first)
    expect(openExternalAuthLink).toHaveBeenCalledExactlyOnceWith(
      "https://bank.test/authorize",
    )
    expect(screen.queryByText(copy.title)).not.toBeInTheDocument()
  })

  it.each([
    ["continue link", {}],
    ["relink", { relink: true }],
  ])("repeats the same action after it fails to %s", async (action, extra) => {
    render(<Harness />)
    fireEvent.click(screen.getByRole("button", { name: action }))
    await screen.findByText(copy.title)
    vi.mocked(connectExternalEntity).mockResolvedValueOnce(continueWithLink)

    await retry()

    expect(connectExternalEntity).toHaveBeenLastCalledWith({
      external_entity_id: "ext-1",
      completion_url: undefined,
      ...extra,
    })
    expect(openExternalAuthLink).toHaveBeenCalledOnce()
  })

  it.each([
    ["still missing", redirectNotAllowed, 0],
    ["another failure", new Error("boom"), 1],
  ])("keeps the guide open: %s", async (_name, error, toasts) => {
    await connectNewBank()
    vi.mocked(connectExternalEntity).mockRejectedValueOnce(error)

    await retry()

    expect(screen.getByText(copy.title)).toBeInTheDocument()
    expect(screen.getByRole("button", { name: copy.retry })).toBeEnabled()
    expect(app.showToast).toHaveBeenCalledTimes(toasts)
  })
})

describe("ExternalEntityConnection link errors", () => {
  let returnFromBank: (payload: { url: string }) => Promise<void>

  beforeEach(() => {
    vi.clearAllMocks()
    state.locale = "en-US"
    state.integrations = [enableBanking]
    vi.stubGlobal("ipcAPI", {
      onExternalCompleteUrl: (callback: typeof returnFromBank) => {
        returnFromBank = callback
        return () => {}
      },
    })
  })

  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  const comeBackWith = async (params: Record<string, string>) => {
    render(<Harness />)
    const query = new URLSearchParams({ state: "ext-1", ...params })
    await act(() =>
      returnFromBank({ url: `finanze://external/complete?${query}` }),
    )
    expect(completeExternalEntityConnection).not.toHaveBeenCalled()
    expect(app.showToast).toHaveBeenCalledOnce()
    return vi.mocked(app.showToast).mock.calls[0]
  }

  it("shows the reason given by the bank", async () => {
    const [message, type] = await comeBackWith({
      error: "server_error",
      error_description: "100% of $& consents rejected",
    })

    expect(message).toBe(
      "Could not complete the bank connection. Message from the bank or provider: “100% of $& consents rejected”",
    )
    expect(type).toBe("error")
  })

  it("shows the reason when the browser returns to the web app", async () => {
    state.isWeb = true
    window.history.replaceState(
      {},
      "",
      "/?state=ext-1&error=server_error&error_description=Generic+error#/entities",
    )
    try {
      render(<Harness />)

      await waitFor(() => expect(app.showToast).toHaveBeenCalledOnce())
      expect(vi.mocked(app.showToast).mock.calls[0][0]).toContain(
        "“Generic error”",
      )
      expect(window.location.search).toBe("")
    } finally {
      state.isWeb = false
      window.history.replaceState({}, "", "/")
    }
  })

  it("shortens a very long reason", async () => {
    const [message] = await comeBackWith({
      error: "server_error",
      error_description: "x".repeat(5000),
    })

    expect(message).toContain(`“${"x".repeat(200)}…”`)
    expect(message.length).toBeLessThan(400)
  })

  it.each<Record<string, string>>([{}, { error_description: "  " }])(
    "shows the general error when there is no reason",
    async extra => {
      const [message] = await comeBackWith({ error: "server_error", ...extra })

      expect(message).toBe(en.entities.externalLinkError)
    },
  )

  it("tells the user when a new bank connection cannot be started", async () => {
    vi.mocked(connectExternalEntity).mockRejectedValueOnce(new Error("boom"))
    await openInstitution("Any Bank", ["personal"])
    fireEvent.click(
      await screen.findByRole("button", { name: en.common.confirm }),
    )

    await waitFor(() =>
      expect(app.showToast).toHaveBeenCalledExactlyOnceWith(
        en.entities.externalLinkError,
        "error",
      ),
    )
    expect(openExternalAuthLink).not.toHaveBeenCalled()
  })

  it.each(["continue link", "relink"])(
    "tells the user when it fails to %s an existing bank",
    async action => {
      vi.mocked(connectExternalEntity).mockRejectedValueOnce(new Error("boom"))
      render(<Harness />)
      fireEvent.click(screen.getByRole("button", { name: action }))

      await waitFor(() =>
        expect(app.showToast).toHaveBeenCalledExactlyOnceWith(
          en.entities.externalLinkError,
          "error",
        ),
      )
    },
  )
})
