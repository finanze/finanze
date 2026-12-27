import { fireEvent, render, screen } from "@testing-library/react"
import { beforeEach, describe, expect, it, vi } from "vitest"

const mocks = vi.hoisted(() => ({
  setStyle: vi.fn(),
  resolvedTheme: "light",
}))
vi.mock("@capacitor/status-bar", () => ({
  StatusBar: { setStyle: mocks.setStyle },
  Style: { Dark: "DARK", Light: "LIGHT" },
}))
vi.mock("@/lib/platform", () => ({
  isNativeMobile: () => true,
  isPWAStandalone: () => false,
}))
vi.mock("@/context/ThemeContext", () => ({
  useTheme: () => ({ resolvedTheme: mocks.resolvedTheme }),
}))

import { StatusBarBlur } from "@/components/layout/StatusBarBlur"
import {
  LayoutScrollProvider,
  useCoverScreen,
  useLayoutScroll,
} from "@/context/LayoutScrollContext"

function FullScreen() {
  useCoverScreen()
  return null
}

function Page({ isFullScreen }: { isFullScreen: boolean }) {
  const { handleScroll } = useLayoutScroll()
  return (
    <>
      <div data-testid="page" onScroll={handleScroll} />
      {isFullScreen && <FullScreen />}
      <StatusBarBlur />
    </>
  )
}

const app = (isFullScreen: boolean) => (
  <LayoutScrollProvider>
    <Page isFullScreen={isFullScreen} />
  </LayoutScrollProvider>
)
const lastStyle = () => mocks.setStyle.mock.lastCall?.[0].style

describe("StatusBarBlur", () => {
  beforeEach(() => {
    mocks.setStyle.mockClear()
    mocks.resolvedTheme = "light"
  })

  it("keeps the status bar readable while a view covers a scrolled page", () => {
    const { rerender } = render(app(false))
    expect(lastStyle()).toBe("LIGHT")

    fireEvent.scroll(screen.getByTestId("page"), { target: { scrollTop: 300 } })
    expect(lastStyle()).toBe("DARK")

    rerender(app(true))
    expect(lastStyle()).toBe("LIGHT")

    mocks.resolvedTheme = "dark"
    rerender(app(true))
    expect(lastStyle()).toBe("DARK")

    rerender(app(false))
    expect(lastStyle()).toBe("DARK")
  })
})
