import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { motion } from 'motion/react'
import { Plus, RefreshCw, Search, SearchX, WalletCards, WifiOff } from 'lucide-react'
import { api, type Account } from '../lib/api'
import { explain } from '../lib/errors'
import { NewWalletDialog } from '../components/NewWalletDialog'
import { useToast } from '../components/Toast'
import { WalletTile, WalletTileSkeleton } from '../components/WalletCard'
import { Button, Money, PageHeader, StatePanel } from '../components/ui'

const PAGE_SIZE = 24

const list = { show: { transition: { staggerChildren: 0.045 } } }
const item = {
  hidden: { opacity: 0, y: 12 },
  show: { opacity: 1, y: 0, transition: { duration: 0.35, ease: [0.22, 1, 0.36, 1] as const } },
}

export function WalletsPage() {
  const toast = useToast()
  const [wallets, setWallets] = useState<Account[]>([])
  const [nextAfterId, setNextAfterId] = useState<number | null>(null)
  const [status, setStatus] = useState<'loading' | 'ready' | 'error'>('loading')
  const [loadingMore, setLoadingMore] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [query, setQuery] = useState('')
  const [dialogOpen, setDialogOpen] = useState(false)
  const firstLoad = useRef(true)

  const loadFirst = useCallback(async (signal?: AbortSignal) => {
    setStatus('loading')
    try {
      const page = await api.listAccounts(PAGE_SIZE, null, signal)
      setWallets(page.accounts)
      setNextAfterId(page.next_after_id)
      setStatus('ready')
    } catch (e) {
      if (signal?.aborted) return
      setError(e)
      setStatus('error')
    }
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    void loadFirst(controller.signal)
    return () => controller.abort()
  }, [loadFirst])

  useEffect(() => {
    if (status === 'ready') firstLoad.current = false
  }, [status])

  const loadMore = async () => {
    if (!nextAfterId) return
    setLoadingMore(true)
    try {
      const page = await api.listAccounts(PAGE_SIZE, nextAfterId)
      setWallets((all) => [...all, ...page.accounts])
      setNextAfterId(page.next_after_id)
    } catch (e) {
      const plain = explain(e)
      toast({ tone: 'error', title: plain.title, message: plain.message })
    } finally {
      setLoadingMore(false)
    }
  }

  const filtered = useMemo(() => {
    const q = query.trim().toLocaleLowerCase()
    return q ? wallets.filter((w) => w.name.toLocaleLowerCase().includes(q)) : wallets
  }, [wallets, query])

  const total = useMemo(() => wallets.reduce((sum, w) => sum + w.balance_paise, 0), [wallets])

  const onCreated = (account: Account) => {
    setDialogOpen(false)
    // The list is ordered by id, so a new wallet belongs at the end, once the
    // last page is loaded.
    if (nextAfterId === null) setWallets((all) => [...all, account])
    setQuery('')
    toast({ tone: 'success', title: 'Wallet created', message: `${account.name} is ready. Open it to add money.` })
  }

  const newButton = (
    <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={() => setDialogOpen(true)}>
      New wallet
    </Button>
  )

  return (
    <>
      <PageHeader eyebrow="Console" title="Wallets" actions={status === 'ready' && wallets.length > 0 ? newButton : undefined}>
        Every wallet is a user account in a double-entry ledger. Balances are whole paise, shown here in rupees.
      </PageHeader>

      {status === 'loading' && (
        <div role="status" aria-label="Loading wallets" className="grid grid-cols-1 gap-5 sm:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 6 }, (_, i) => <WalletTileSkeleton key={i} />)}
        </div>
      )}

      {status === 'error' && (
        <StatePanel
          tone="error"
          icon={<WifiOff className="size-6" />}
          title={explain(error).title}
          action={<Button icon={<RefreshCw className="size-4" aria-hidden />} onClick={() => void loadFirst()}>Try again</Button>}
        >
          {explain(error).message}
        </StatePanel>
      )}

      {status === 'ready' && wallets.length === 0 && (
        <StatePanel icon={<WalletCards className="size-6" />} title="No wallets yet" action={newButton}>
          Create the first wallet, give it a deposit, then send money between wallets and watch the ledger and audit stay
          in balance.
        </StatePanel>
      )}

      {status === 'ready' && wallets.length > 0 && (
        <>
          <div className="mb-8 flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
            <div className="w-full md:max-w-sm">
              <label htmlFor="wallet-search" className="mb-2 block text-[13px] font-semibold text-muted">
                Search by name
              </label>
              <div className="flex h-11 items-center gap-2.5 rounded-[14px] border border-line-strong bg-ink-0 px-4 transition-colors focus-within:border-gold">
                <Search className="size-4 text-faint" aria-hidden />
                <input
                  id="wallet-search"
                  type="search"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Filter the loaded wallets"
                  className="w-full bg-transparent text-sm text-text placeholder:text-faint focus-visible:outline-none"
                  autoComplete="off"
                />
              </div>
            </div>
            <dl className="flex gap-8 text-sm">
              <div>
                <dt className="eyebrow">Loaded</dt>
                <dd className="figures mt-1.5 text-lg">{wallets.length}{nextAfterId ? '+' : ''}</dd>
              </div>
              <div>
                <dt className="eyebrow">Held in loaded wallets</dt>
                <dd className="mt-1.5 text-lg"><Money paise={total} /></dd>
              </div>
            </dl>
          </div>

          <p className="sr-only" aria-live="polite">
            {query ? `${filtered.length} of ${wallets.length} loaded wallets match.` : ''}
          </p>

          {filtered.length === 0 ? (
            <StatePanel icon={<SearchX className="size-6" />} title="No wallet matches" action={<Button onClick={() => setQuery('')}>Clear search</Button>}>
              No loaded wallet has “{query.trim()}” in its name.
              {nextAfterId ? ' Load more wallets to search further.' : ''}
            </StatePanel>
          ) : (
            <motion.ul
              className="grid grid-cols-1 gap-5 sm:grid-cols-2 xl:grid-cols-3"
              variants={list}
              initial={firstLoad.current ? 'hidden' : false}
              animate="show"
            >
              {filtered.map((wallet) => (
                <motion.li key={wallet.id} variants={item}>
                  <WalletTile account={wallet} />
                </motion.li>
              ))}
            </motion.ul>
          )}

          {nextAfterId && (
            <div className="mt-10 flex justify-center">
              <Button busy={loadingMore} onClick={() => void loadMore()}>Load more wallets</Button>
            </div>
          )}
        </>
      )}

      <NewWalletDialog open={dialogOpen} onClose={() => setDialogOpen(false)} onCreated={onCreated} />
    </>
  )
}
