import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { Check, ChevronsUpDown, Loader2 } from 'lucide-react'
import { api, type Account } from '../lib/api'
import { idLabel } from './ui'

const MAX_LOADED = 1000

/** Loads user accounts page by page (keyset pagination), up to MAX_LOADED. */
function useAllWallets() {
  const [wallets, setWallets] = useState<Account[] | null>(null)
  const [failed, setFailed] = useState(false)
  const [truncated, setTruncated] = useState(false)
  useEffect(() => {
    const controller = new AbortController()
    ;(async () => {
      const all: Account[] = []
      let after: number | null = null
      try {
        do {
          const page = await api.listAccounts(200, after, controller.signal)
          all.push(...page.accounts)
          after = page.next_after_id
        } while (after !== null && all.length < MAX_LOADED)
        setTruncated(after !== null)
        setWallets(all)
      } catch {
        if (!controller.signal.aborted) setFailed(true)
      }
    })()
    return () => controller.abort()
  }, [])
  return { wallets, failed, truncated }
}

/** A searchable list of receivers, following the ARIA combobox pattern. */
export function AccountPicker({
  excludeId,
  value,
  onChange,
  error,
}: {
  excludeId: number
  value: Account | null
  onChange: (account: Account | null) => void
  error?: string | null
}) {
  const { wallets, failed, truncated } = useAllWallets()
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const inputId = useId()
  const listId = useId()
  const errorId = useId()
  const listRef = useRef<HTMLUListElement>(null)

  const options = useMemo(() => {
    const q = query.trim().toLocaleLowerCase().replace(/^#0*/, '')
    return (wallets ?? [])
      .filter((w) => w.id !== excludeId)
      .filter((w) => !q || w.name.toLocaleLowerCase().includes(q) || String(w.id) === q)
      .slice(0, 50)
  }, [wallets, query, excludeId])

  useEffect(() => setActive(0), [query])
  useEffect(() => {
    listRef.current?.querySelector(`[data-index="${active}"]`)?.scrollIntoView({ block: 'nearest' })
  }, [active])

  const choose = (account: Account) => {
    onChange(account)
    setQuery('')
    setOpen(false)
  }

  const onKeyDown = (event: React.KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'ArrowDown') {
      event.preventDefault()
      setOpen(true)
      setActive((i) => Math.min(i + 1, options.length - 1))
    } else if (event.key === 'ArrowUp') {
      event.preventDefault()
      setActive((i) => Math.max(i - 1, 0))
    } else if (event.key === 'Enter' && open && options[active]) {
      event.preventDefault()
      choose(options[active])
    } else if (event.key === 'Escape' && open) {
      event.preventDefault()
      setOpen(false)
    }
  }

  const shown = open ? query : value ? `${value.name}  ${idLabel(value.id)}` : query
  const activeId = open && options[active] ? `${listId}-${options[active].id}` : undefined

  return (
    <div className="relative">
      <label htmlFor={inputId} className="mb-2 block text-[13px] font-semibold text-muted">
        Receiver
      </label>
      <div
        className={`flex h-12 items-center gap-2 rounded-[14px] border bg-ink-0 px-4 transition-colors focus-within:border-gold ${
          error ? 'border-debit' : 'border-line-strong'
        }`}
      >
        <input
          id={inputId}
          role="combobox"
          aria-expanded={open}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={activeId}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? errorId : undefined}
          value={shown}
          placeholder={wallets ? 'Search by name or number' : 'Loading wallets…'}
          onChange={(e) => {
            setQuery(e.target.value)
            setOpen(true)
            if (value) onChange(null)
          }}
          onFocus={() => setOpen(true)}
          onBlur={() => window.setTimeout(() => setOpen(false), 120)}
          onKeyDown={onKeyDown}
          autoComplete="off"
          className="w-full min-w-0 bg-transparent text-[15px] text-text placeholder:text-faint focus-visible:outline-none"
        />
        {wallets ? <ChevronsUpDown className="size-4 shrink-0 text-faint" aria-hidden /> : <Loader2 className="size-4 shrink-0 animate-spin text-faint" aria-hidden />}
      </div>
      {error && (
        <p id={errorId} className="mt-2 text-xs font-medium text-debit">
          {error}
        </p>
      )}
      {open && (
        <ul
          ref={listRef}
          id={listId}
          role="listbox"
          aria-label="Wallets"
          className="absolute inset-x-0 top-[calc(100%+6px)] z-30 max-h-64 overflow-y-auto rounded-2xl border border-line-strong bg-ink-2 p-1.5 shadow-lift"
        >
          {failed && <li className="px-3 py-3 text-sm text-debit">Could not load wallets.</li>}
          {!failed && wallets && options.length === 0 && (
            <li className="px-3 py-3 text-sm text-faint">{wallets.length <= 1 ? 'Create another wallet to send money to.' : 'No wallet matches.'}</li>
          )}
          {options.map((w, i) => (
            <li
              key={w.id}
              id={`${listId}-${w.id}`}
              data-index={i}
              role="option"
              aria-selected={value?.id === w.id}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => choose(w)}
              onMouseEnter={() => setActive(i)}
              className={`flex cursor-pointer items-center justify-between gap-3 rounded-xl px-3 py-2.5 text-sm ${i === active ? 'bg-ink-3' : ''}`}
            >
              <span className="flex min-w-0 items-center gap-2">
                <Check className={`size-4 shrink-0 text-gold ${value?.id === w.id ? '' : 'invisible'}`} aria-hidden />
                <span className="truncate font-medium">{w.name}</span>
              </span>
              <span className="figures shrink-0 text-xs text-faint">{idLabel(w.id)}</span>
            </li>
          ))}
          {truncated && <li className="px-3 py-2 text-xs text-faint">Showing the first {MAX_LOADED} wallets.</li>}
        </ul>
      )}
    </div>
  )
}
