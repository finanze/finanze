import {
  createContext,
  useContext,
  useState,
  useEffect,
  useRef,
  type ReactNode,
} from "react"
import {
  checkStatus,
  login as apiLogin,
  logout as apiLogout,
  signup as apiSignup,
  changePassword as apiChangePassword,
  changeUsername as apiChangeUsername,
} from "@/services/api"
import { AuthResultCode, type User } from "@/types"
import { getFeatureFlags, setFeatureFlags } from "@/context/featureFlagsStore"
import {
  connectBackgroundWorker,
  disconnectBackgroundWorker,
  waitForFeatureFlags,
  waitForFreshFeatureFlags,
} from "@/lib/mobile"
import { isNativeMobile } from "@/lib/platform"
import { isDeviceInRestrictedRegion } from "@/lib/regionRestriction"
import { resetBackupStatusCache } from "@/hooks/useBackupStatus"

interface AuthContextType {
  isAuthenticated: boolean
  user: User | null
  isLoading: boolean
  isInitializing: boolean
  isChangingPassword: boolean
  lastLoggedUser: string | null
  pendingRegister: boolean
  apiSessionEnabled: boolean
  usernameChangeAllowed: boolean
  pendingPasswordChangeUser: string | null
  login: (
    username: string,
    password: string,
    remember?: boolean,
  ) => Promise<{ code: AuthResultCode; message?: string }>
  signup: (
    username: string,
    password: string,
    remember?: boolean,
  ) => Promise<boolean>
  guestSignup: (username: string) => Promise<boolean>
  logout: () => Promise<void>
  changePassword: (oldPassword: string, newPassword: string) => Promise<boolean>
  changeUsername: (newUsername: string) => Promise<void>
  setIsChangingPassword: (isChanging: boolean) => void
  startPasswordChange: () => Promise<void>
  cancelPasswordChange: () => void
}

const AuthContext = createContext<AuthContextType | undefined>(undefined)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [isAuthenticated, setIsAuthenticated] = useState(false)
  const [user, setUser] = useState<User | null>(null)
  const [isLoading, setIsLoading] = useState(false)
  const [isInitializing, setIsInitializing] = useState(true)
  const [isChangingPassword, setIsChangingPassword] = useState(false)
  const [lastLoggedUser, setLastLoggedUser] = useState<string | null>(null)
  const [pendingPasswordChangeUser, setPendingPasswordChangeUser] = useState<
    string | null
  >(null)
  const [pendingRegister, setPendingRegister] = useState(false)
  const [apiSessionEnabled, setApiSessionEnabled] = useState(false)
  const [usernameChangeAllowed, setUsernameChangeAllowed] = useState(false)
  const knownFlagsRef = useRef<Promise<void> | null>(null)

  const syncFeatureFlags = async (): Promise<void> => {
    const { features } = await checkStatus()
    setFeatureFlags(features)
  }

  // Mobile serves /status with the flags saved from the last run. The first
  // time there are none, so the region check waits for them to load.
  const waitForKnownFeatureFlags = (): Promise<void> => {
    if (!isNativeMobile()) return Promise.resolve()
    if (!knownFlagsRef.current) {
      knownFlagsRef.current = waitForFeatureFlags()
        .then(syncFeatureFlags)
        .catch(error => {
          console.error("Failed to load feature flags:", error)
          knownFlagsRef.current = null
        })
    }
    return knownFlagsRef.current
  }

  const refreshFeatureFlags = async (): Promise<void> => {
    if (!isNativeMobile()) return
    try {
      await waitForFreshFeatureFlags()
      await syncFeatureFlags()
    } catch (error) {
      console.error("Failed to refresh feature flags:", error)
    }
  }

  const isRegionBlocked = async (): Promise<boolean> => {
    await waitForKnownFeatureFlags()
    return isDeviceInRestrictedRegion(getFeatureFlags())
  }

  const syncStatus = async (): Promise<void> => {
    const {
      status,
      lastLogged: last_logged,
      features,
      user: statusUser,
      pendingRegister: pending,
      apiSession,
      usernameChangeAllowed: canChangeUsername,
    } = await checkStatus()

    setFeatureFlags(features)
    const isUnlocked = status === "UNLOCKED"
    setIsAuthenticated(isUnlocked)
    setUser(isUnlocked ? (statusUser ?? null) : null)
    setLastLoggedUser(last_logged || null)
    setPendingRegister(pending ?? false)
    setApiSessionEnabled(apiSession ?? false)
    setUsernameChangeAllowed(canChangeUsername ?? false)
  }

  useEffect(() => {
    const checkAuth = async () => {
      const retryDelay = 1500

      while (true) {
        try {
          await syncStatus()
          setIsInitializing(false)
          refreshFeatureFlags()
          return
        } catch {
          await new Promise(resolve => setTimeout(resolve, retryDelay))
        }
      }
    }

    checkAuth()
  }, [])

  const login = async (
    username: string,
    password: string,
    remember = false,
  ): Promise<{ code: AuthResultCode; message?: string }> => {
    setIsLoading(true)
    try {
      if (await isRegionBlocked()) {
        return { code: AuthResultCode.REGION_RESTRICTED }
      }
      const result = await apiLogin({ username, password, remember })
      const isSuccess = result.code === AuthResultCode.SUCCESS
      setIsAuthenticated(isSuccess)
      if (isSuccess) {
        connectBackgroundWorker(username)
        try {
          await syncStatus()
        } catch {
          setLastLoggedUser(username)
          setUser(null)
        }
      }
      return result
    } catch (error) {
      console.error("Login error:", error)
      setIsAuthenticated(false)
      setUser(null)
      return {
        code: AuthResultCode.UNEXPECTED_ERROR,
        message: error instanceof Error ? error.message : undefined,
      }
    } finally {
      setIsLoading(false)
    }
  }

  const signup = async (
    username: string,
    password: string,
    remember = false,
  ): Promise<boolean> => {
    setIsLoading(true)
    try {
      if (await isRegionBlocked()) return false
      const { success } = await apiSignup({ username, password, remember })
      if (success) {
        // Signup automatically logs the user in, so set auth state
        connectBackgroundWorker(username)
        try {
          await syncStatus()
        } catch {
          setIsAuthenticated(true)
          setLastLoggedUser(username)
          setUser(null)
        }
      }
      return success
    } catch (error) {
      console.error("Signup error:", error)
      return false
    } finally {
      setIsLoading(false)
    }
  }

  const guestSignup = async (username: string): Promise<boolean> => {
    setIsLoading(true)
    try {
      if (await isRegionBlocked()) return false
      const { success } = await apiSignup({ username, guest: true })
      if (success) {
        try {
          await syncStatus()
        } catch {
          setLastLoggedUser(username)
        }
      }
      return success
    } catch (error) {
      console.error("Guest signup error:", error)
      return false
    } finally {
      setIsLoading(false)
    }
  }

  const logout = async (): Promise<void> => {
    setIsLoading(true)
    try {
      await disconnectBackgroundWorker()
      await apiLogout()
      resetBackupStatusCache()
      setIsAuthenticated(false)
      setUser(null)
      // Always preserve lastLoggedUser - it should only be cleared when a new user logs in
      // This ensures that after logout, the login page shows for the last logged user
    } catch (error) {
      console.error("Logout error:", error)
    } finally {
      setIsLoading(false)
    }
  }

  const changePassword = async (
    oldPassword: string,
    newPassword: string,
  ): Promise<boolean> => {
    // Use pendingPasswordChangeUser if available, otherwise fall back to lastLoggedUser
    const username = pendingPasswordChangeUser || lastLoggedUser
    if (!username) {
      console.error("changePassword: No username available")
      return false
    }

    setIsLoading(true)
    try {
      await disconnectBackgroundWorker()
      await apiChangePassword({
        username,
        oldPassword,
        newPassword,
      })
      // After successful password change, reset the flow state and preserve the user for login
      setIsChangingPassword(false)
      setPendingPasswordChangeUser(null)
      setLastLoggedUser(username) // Ensure the user is set for normal login view
      return true
    } catch (error) {
      console.error("Change password error:", error)
      throw error
    } finally {
      setIsLoading(false)
    }
  }

  const changeUsername = async (newUsername: string): Promise<void> => {
    await apiChangeUsername({ username: newUsername })
    setLastLoggedUser(newUsername)
    setUser(current => current && { ...current, username: newUsername })
  }

  const startPasswordChange = async (): Promise<void> => {
    if (!lastLoggedUser) {
      console.error("startPasswordChange: No lastLoggedUser available")
      return
    }

    setPendingPasswordChangeUser(lastLoggedUser)
    setIsChangingPassword(true)
    await logout()
  }

  const cancelPasswordChange = (): void => {
    const userForLogin = pendingPasswordChangeUser || lastLoggedUser
    setIsChangingPassword(false)
    setPendingPasswordChangeUser(null)
    if (userForLogin) {
      setLastLoggedUser(userForLogin)
    }
  }

  return (
    <AuthContext.Provider
      value={{
        isAuthenticated,
        user,
        isLoading,
        isInitializing,
        isChangingPassword,
        lastLoggedUser,
        pendingRegister,
        apiSessionEnabled,
        usernameChangeAllowed,
        pendingPasswordChangeUser,
        login,
        signup,
        guestSignup,
        logout,
        changePassword,
        changeUsername,
        setIsChangingPassword,
        startPasswordChange,
        cancelPasswordChange,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const context = useContext(AuthContext)
  if (context === undefined) {
    throw new Error("useAuth must be used within an AuthProvider")
  }
  return context
}
