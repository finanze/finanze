import { useEffect } from "react"
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"

import { LoginForm } from "@/components/LoginForm"
import {
  EntityWorkflowProvider,
  useEntityWorkflow,
} from "@/context/EntityWorkflowContext"
import en from "@/i18n/locales/en.json"
import { InternalFeature, type Entity } from "@/types"

const mocks = vi.hoisted(() => ({ loginEntity: vi.fn(), showToast: vi.fn() }))

vi.mock("@/services/api", async importOriginal => ({
  ...(await importOriginal<Record<string, unknown>>()),
  loginEntity: mocks.loginEntity,
}))
vi.mock("react-router-dom", () => ({ useNavigate: () => vi.fn() }))
vi.mock("@/context/AuthContext", () => ({
  useAuth: () => ({ isAuthenticated: true }),
}))
vi.mock("@/context/CloudContext", () => ({
  useCloud: () => ({ backupMode: "OFF", isInitialized: false }),
}))
vi.mock("@/context/AppContext", () => ({
  useAppContext: () => ({
    showToast: mocks.showToast,
    updateEntityStatus: vi.fn(),
    updateEntityLastFetch: vi.fn(),
    updateEntityAccount: vi.fn(),
    fetchEntities: vi.fn(),
    settings: {},
    entities: [],
    entitiesLoaded: false,
  }),
}))
vi.mock("@/i18n", () => ({ useI18n: () => ({ t: en, locale: "en" }) }))

const DEGIRO = {
  id: "degiro",
  name: "DEGIRO",
  credentials_template: { user: "USER", password: "PASSWORD" },
  internal_features: [InternalFeature.REMEMBER_DEVICE],
} as unknown as Entity

// As in the entities page, the form goes away while the login is running
function Page({ entity }: { entity: Entity }) {
  const { selectEntity, isLoggingIn } = useEntityWorkflow()
  useEffect(() => selectEntity(entity), [entity, selectEntity])
  return isLoggingIn ? null : <LoginForm />
}

function open(entity: Entity) {
  render(
    <EntityWorkflowProvider>
      <Page entity={entity} />
    </EntityWorkflowProvider>,
  )
}

function submit() {
  for (const field of ["USER", "PASSWORD"] as const) {
    fireEvent.change(screen.getByLabelText(en.login.credentials[field]), {
      target: { value: "demo" },
    })
  }
  fireEvent.click(screen.getByRole("button", { name: en.common.submit }))
}

const rememberSwitch = () =>
  screen.queryByRole("switch", { name: en.login.rememberDevice })

describe("LoginForm", () => {
  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
  })

  it("asks whether to remember the device and sends the choice in both steps", async () => {
    mocks.loginEntity
      .mockResolvedValueOnce({
        code: "CODE_REQUESTED",
        confirmationType: "IN_APP",
        processId: "process",
      })
      .mockResolvedValueOnce({ code: "CREATED", entityAccountId: "account" })
    open(DEGIRO)

    expect(rememberSwitch()).not.toBeChecked()
    fireEvent.click(rememberSwitch()!)
    submit()

    await waitFor(() => expect(mocks.loginEntity).toHaveBeenCalledTimes(2))
    expect(mocks.loginEntity.mock.calls.map(([r]) => r.rememberDevice)).toEqual(
      [true, true],
    )
  })

  it("keeps the choice after wrong credentials", async () => {
    mocks.loginEntity.mockResolvedValue({ code: "INVALID_CREDENTIALS" })
    open(DEGIRO)

    fireEvent.click(rememberSwitch()!)
    submit()

    await waitFor(() => expect(mocks.showToast).toHaveBeenCalled())
    await waitFor(() => expect(rememberSwitch()).toBeChecked())
  })

  it("does not ask when the entity cannot remember it", () => {
    open({ ...DEGIRO, internal_features: [] })

    expect(rememberSwitch()).toBeNull()
  })
})
