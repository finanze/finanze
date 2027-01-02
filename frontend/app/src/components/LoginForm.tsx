import type React from "react"
import { useState, useEffect } from "react"
import { ArrowRight, Clock, Info, LockKeyhole, Plus, X } from "lucide-react"
import { useEntityWorkflow } from "@/context/EntityWorkflowContext"
import { useI18n } from "@/i18n"
import { Button } from "@/components/ui/Button"
import { Input } from "@/components/ui/Input"
import { SecretInput } from "@/components/ui/SecretInput"
import { Label } from "@/components/ui/Label"
import { Switch } from "@/components/ui/Switch"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/Card"
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/Popover"
import { CredentialType, InternalFeature } from "@/types"

export function LoginForm() {
  const {
    selectedEntity,
    login,
    storedCredentials,
    rememberDevice,
    setRememberDevice,
    selectedFeatures,
    fetchOptions,
    setView,
    resetState,
  } = useEntityWorkflow()
  const [credentials, setCredentials] = useState<Record<string, string>>({})
  const [showAccountName, setShowAccountName] = useState(false)
  const [accountName, setAccountName] = useState("")
  const { t } = useI18n()

  useEffect(() => {
    // Initialize with stored credentials if available
    if (storedCredentials) {
      setCredentials(storedCredentials)
    } else {
      setCredentials({})
    }
  }, [storedCredentials])

  if (!selectedEntity) return null

  const lastTransactionsFetchRaw = selectedEntity.last_fetch?.TRANSACTIONS
  const hasTransactionsHistory =
    typeof lastTransactionsFetchRaw === "string" &&
    lastTransactionsFetchRaw.trim() !== ""
  const isDeepFetch = Boolean(fetchOptions.deep)
  const showTransactionsLoadingNotice =
    selectedFeatures.includes("TRANSACTIONS") &&
    (!hasTransactionsHistory || isDeepFetch)

  const entityNote = (t.login as any).entityNotes?.[selectedEntity.id] as
    string | undefined

  const canRememberDevice = selectedEntity.internal_features?.includes(
    InternalFeature.REMEMBER_DEVICE,
  )

  const handleInputChange = (key: string, value: string) => {
    setCredentials(prev => ({ ...prev, [key]: value }))
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    login(credentials, undefined, accountName || undefined)
  }

  const handleCancel = () => {
    resetState()
    setView("entities")
  }

  const credentialFields = Object.entries(
    selectedEntity.credentials_template || {},
  ).filter(
    ([, type]) =>
      type !== CredentialType.INTERNAL && type !== CredentialType.INTERNAL_TEMP,
  )

  const isSecureCredentialType = (type: string) =>
    type === CredentialType.PASSWORD ||
    type === CredentialType.PIN ||
    type === CredentialType.API_TOKEN

  const sortedFields = [...credentialFields].sort((a, b) => {
    const [, typeA] = a
    const [, typeB] = b

    const isSecureA = isSecureCredentialType(typeA)
    const isSecureB = isSecureCredentialType(typeB)

    if (isSecureA && !isSecureB) return 1
    if (!isSecureA && isSecureB) return -1
    return 0
  })

  return (
    <Card className="mx-auto w-full max-w-md">
      <CardHeader>
        <CardTitle className="flex items-center justify-center gap-2">
          <span>
            {t.login.enterCredentials} {selectedEntity.name}
          </span>
          <Popover>
            <PopoverTrigger asChild>
              <button
                type="button"
                className="text-muted-foreground hover:text-foreground transition-colors flex-shrink-0"
              >
                <LockKeyhole className="h-3.5 w-3.5" />
              </button>
            </PopoverTrigger>
            <PopoverContent className="w-72 text-sm" side="bottom">
              <p className="font-medium text-green-600 dark:text-green-400 mb-1">
                {t.login.credentialsSecurityTitle}
              </p>
              <p className="text-muted-foreground">
                {t.login.credentialsSecurityBody}
              </p>
            </PopoverContent>
          </Popover>
        </CardTitle>
      </CardHeader>
      <CardContent>
        <form onSubmit={handleSubmit} className="space-y-4">
          {sortedFields.map(([key, type]) => {
            const isSecure = isSecureCredentialType(type)
            const placeholder =
              (t.login as any).credentialFields?.[key] ||
              t.login.credentials[type as keyof typeof t.login.credentials] ||
              key
            const fieldProps = {
              id: key,
              placeholder,
              value: credentials[key] || "",
              onChange: (e: React.ChangeEvent<HTMLInputElement>) =>
                handleInputChange(key, e.target.value),
              required: true,
            }

            return (
              <div key={key} className="space-y-2">
                <Label htmlFor={key}>{placeholder}</Label>
                {isSecure ? (
                  <SecretInput {...fieldProps} />
                ) : (
                  <Input
                    {...fieldProps}
                    type={type === CredentialType.EMAIL ? "email" : "text"}
                  />
                )}
              </div>
            )
          })}
          {canRememberDevice && (
            <div className="flex items-start justify-between gap-4">
              <div className="space-y-1">
                <Label htmlFor="rememberDevice">{t.login.rememberDevice}</Label>
                <p className="text-xs text-muted-foreground">
                  {t.login.rememberDeviceHint}
                </p>
              </div>
              <Switch
                id="rememberDevice"
                checked={rememberDevice}
                onCheckedChange={setRememberDevice}
              />
            </div>
          )}
          {entityNote && (
            <div className="flex items-start gap-2 rounded-lg border border-blue-200/50 bg-blue-50 px-3 py-2 text-xs text-blue-800 dark:border-blue-500/30 dark:bg-blue-500/10 dark:text-blue-100">
              <Info className="mt-[2px] h-4 w-4 flex-shrink-0" />
              <span>{entityNote}</span>
            </div>
          )}
          {!showAccountName ? (
            <button
              type="button"
              className="flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground transition-colors"
              onClick={() => setShowAccountName(true)}
            >
              <Plus className="h-3 w-3" />
              {t.login.addAccountName}
            </button>
          ) : (
            <div className="space-y-2">
              <Label htmlFor="accountName">{t.login.addAccountName}</Label>
              <Input
                id="accountName"
                type="text"
                placeholder={t.login.accountNamePlaceholder}
                value={accountName}
                onChange={e => setAccountName(e.target.value)}
              />
            </div>
          )}
          {showTransactionsLoadingNotice && (
            <div className="flex items-start gap-2 rounded-lg border border-amber-200/50 bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-100">
              <Clock className="mt-[2px] h-4 w-4 flex-shrink-0" />
              <span>{t.features.transactionsLoadingNotice}</span>
            </div>
          )}
          <div className="mt-6 flex gap-2">
            <Button
              type="button"
              variant="outline"
              className="flex-1"
              onClick={handleCancel}
            >
              <X className="mr-2 h-4 w-4" />
              {t.common.cancel}
            </Button>
            <Button type="submit" className="flex-1">
              <ArrowRight className="mr-2 h-4 w-4" />
              {t.common.submit}
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  )
}
