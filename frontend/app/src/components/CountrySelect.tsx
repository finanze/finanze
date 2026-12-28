import {
  memo,
  useCallback,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from "react"
import { Check, ChevronDown, Search } from "lucide-react"
import { CountryFlag } from "@/components/CountryFlag"
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/Popover"
import { ALL_COUNTRIES, EU_COUNTRIES } from "@/constants/countries"
import { useCountryName } from "@/hooks/useCountryName"
import { useI18n } from "@/i18n"
import { isNativeMobile } from "@/lib/platform"
import { cn } from "@/lib/utils"

interface CountrySelectProps {
  value: string | null
  onChange: (code: string) => void
  labelId: string
  badge?: ReactNode
  className?: string
}

const toSearchText = (value: string) =>
  value
    .normalize("NFD")
    .replace(/\p{Diacritic}/gu, "")
    .toLowerCase()
    .trim()

export function CountrySelect({
  value,
  onChange,
  labelId,
  badge,
  className,
}: CountrySelectProps) {
  const countryName = useCountryName()
  const [isOpen, setIsOpen] = useState(false)
  const valueId = useId()

  const handleSelect = useCallback(
    (code: string) => {
      setIsOpen(false)
      onChange(code)
    },
    [onChange],
  )

  return (
    <Popover open={isOpen} onOpenChange={setIsOpen}>
      <PopoverTrigger asChild>
        <button
          type="button"
          data-testid="country-select"
          aria-labelledby={`${labelId} ${valueId}`}
          className={cn(
            "flex h-10 items-center gap-2 rounded-md border border-input bg-background px-3 text-sm ring-offset-background focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2",
            className,
          )}
        >
          {value && <CountryFlag code={value} className="h-4 w-6 shrink-0" />}
          <span id={valueId} className="min-w-0 flex-1 truncate text-left">
            {value && countryName(value)}
          </span>
          {badge}
          <ChevronDown
            aria-hidden="true"
            className={cn(
              "h-4 w-4 shrink-0 transition-transform",
              isOpen && "rotate-180",
            )}
          />
        </button>
      </PopoverTrigger>
      <PopoverContent
        align="start"
        aria-labelledby={labelId}
        className="flex max-h-[--radix-popover-content-available-height] w-[max(var(--radix-popover-trigger-width),16rem)] flex-col p-0"
        onOpenAutoFocus={event => {
          if (isNativeMobile()) event.preventDefault()
        }}
      >
        <CountryList value={value} onSelect={handleSelect} labelId={labelId} />
      </PopoverContent>
    </Popover>
  )
}

interface CountryListProps {
  value: string | null
  onSelect: (code: string) => void
  labelId: string
}

function CountryList({ value, onSelect, labelId }: CountryListProps) {
  const { t, locale } = useI18n()
  const countryName = useCountryName()
  const listId = useId()
  const listRef = useRef<HTMLDivElement>(null)
  const [search, setSearch] = useState("")

  const countries = useMemo(
    () =>
      ALL_COUNTRIES.map(code => {
        const name = countryName(code)
        const isEu = EU_COUNTRIES.includes(code)
        return { code, name, isEu, searchText: toSearchText(name) }
      }).sort(
        (a, b) =>
          Number(b.isEu) - Number(a.isEu) ||
          a.name.localeCompare(b.name, locale),
      ),
    [countryName, locale],
  )
  const matches = useMemo(() => {
    const term = toSearchText(search)
    return countries.filter(
      country =>
        country.searchText.includes(term) ||
        country.code.toLowerCase() === term,
    )
  }, [countries, search])

  const groups = [
    {
      id: `${listId}-eu`,
      label: t.countryGroups.europeanUnion,
      countries: matches.filter(country => country.isEu),
    },
    {
      id: `${listId}-other`,
      label: t.countryGroups.otherCountries,
      countries: matches.filter(country => !country.isEu),
    },
  ].filter(group => group.countries.length > 0)

  const [activeCode, setActiveCode] = useState(value)
  const activeIndex = Math.max(
    matches.findIndex(country => country.code === activeCode),
    0,
  )
  const active = matches[activeIndex]
  const optionId = (code: string) => `${listId}-${code}`

  useLayoutEffect(() => {
    const list = listRef.current
    const option = list?.querySelectorAll("[role=option]")[activeIndex]
    if (!list || !(option instanceof HTMLElement)) return
    const top = option.offsetTop
    const bottom = top + option.offsetHeight
    if (activeIndex === 0) {
      list.scrollTop = 0
    } else if (top < list.scrollTop) {
      list.scrollTop = top
    } else if (bottom > list.scrollTop + list.clientHeight) {
      list.scrollTop = bottom - list.clientHeight
    }
  }, [activeIndex, matches])

  const handleKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (!active) return
    if (event.key === "Enter") {
      event.preventDefault()
      onSelect(active.code)
      return
    }
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key]
    if (!step) return
    event.preventDefault()
    const next = (activeIndex + step + matches.length) % matches.length
    setActiveCode(matches[next].code)
  }

  return (
    <>
      <div className="flex items-center gap-2 border-b px-3">
        <Search
          aria-hidden="true"
          className="h-4 w-4 shrink-0 text-muted-foreground"
        />
        <input
          type="text"
          role="combobox"
          aria-expanded="true"
          aria-autocomplete="list"
          aria-controls={listId}
          aria-activedescendant={active && optionId(active.code)}
          aria-labelledby={labelId}
          autoComplete="off"
          placeholder={t.common.search}
          value={search}
          onChange={event => {
            setSearch(event.target.value)
            setActiveCode(null)
          }}
          onKeyDown={handleKeyDown}
          className="h-10 w-full bg-transparent text-sm outline-none placeholder:text-muted-foreground"
        />
      </div>
      <div
        ref={listRef}
        id={listId}
        role="listbox"
        aria-labelledby={labelId}
        className="relative max-h-72 min-h-0 overflow-y-auto overscroll-contain p-1"
      >
        {groups.map(({ id, label, countries: options }) => (
          <div key={id} role="group" aria-labelledby={id}>
            <div
              id={id}
              className="px-2 pb-1 pt-2 text-xs font-medium text-muted-foreground"
            >
              {label}
            </div>
            {options.map(({ code, name }) => (
              <CountryOption
                key={code}
                id={optionId(code)}
                code={code}
                name={name}
                isActive={code === active.code}
                isSelected={code === value}
                onSelect={onSelect}
              />
            ))}
          </div>
        ))}
      </div>
      {matches.length === 0 && (
        <p className="px-3 pb-3 text-center text-sm text-muted-foreground">
          {t.common.noOptionsFound}
        </p>
      )}
    </>
  )
}

interface CountryOptionProps {
  id: string
  code: string
  name: string
  isActive: boolean
  isSelected: boolean
  onSelect: (code: string) => void
}

const CountryOption = memo(function CountryOption({
  id,
  code,
  name,
  isActive,
  isSelected,
  onSelect,
}: CountryOptionProps) {
  return (
    <div
      id={id}
      role="option"
      aria-selected={isSelected}
      data-testid={`country-option-${code}`}
      onClick={() => onSelect(code)}
      className={cn(
        "flex cursor-pointer items-center gap-2 rounded-sm px-2 py-2 text-sm hover:bg-accent hover:text-accent-foreground",
        isActive && "bg-accent text-accent-foreground",
      )}
    >
      <CountryFlag code={code} className="h-4 w-6 shrink-0" />
      <span className="min-w-0 flex-1 truncate">{name}</span>
      {isSelected && <Check aria-hidden="true" className="h-4 w-4 shrink-0" />}
    </div>
  )
})
