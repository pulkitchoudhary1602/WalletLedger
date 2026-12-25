import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router'
import { ArrowLeft, Landmark, ReceiptText, RefreshCw, SearchX, WifiOff } from 'lucide-react'
import { ApiError, api, type Account, type StatementEntry } from '../lib/api'
import { lookupCounterparty, type Counterparty } from '../lib/counterparty'
import { explain } from '../lib/errors'
import type { Attempt } from '../lib/usePayment'
import { CountUp } from '../components/CountUp'
import { PaymentPanel } from '../components/PaymentPanel'
import { Sparkline } from '../components/Sparkline'
import { Timeline, TimelineSkeleton } from '../components/Timeline'
import { useToast } from '../components/Toast'
import { Button, Money, Skeleton, StatePanel, idLabel } from '../components/ui'

const STATEMENT_PAGE = 25

type Load =
  | { state: 'loading' }
  | { state: 'missing' }
  | { state: 'system' }
  | { state: 'error'; error: unknown }
  | { state: 'ready' }

export function WalletPage() {
  const { id: rawId } = useParams()
  const id = rawId && /^\d{1,15}$/.test(rawId) ? Number.parseInt(rawId, 10) : null
  const toast = useToast()
  const [load, setLoad] = useState<Load>({ state: 'loading' })
  const [wallet, setWallet] = useState<Account | null>(null)
  const [entries, setEntries] = useState<StatementEntry[]>([])
  const [nextAfterId, setNextAfterId] = useState<number | null>(null)
  const [loadingMore, setLoadingMore] = useState(false)
  const [counterparties, setCounterparties] = useState<Map<number, Counterparty>>(new Map())

  const loadWallet = useCallback(async (signal?: AbortSignal) => {
    if (id === null || id < 1) {
      setLoad({ state: 'missing' })
      return
    }
    setLoad({ state: 'loading' })
    try {
      const [account, who, statement] = await Promise.all([
        api.getAccount(id, signal),
        lookupCounterparty(id),
        api.getStatement(id, null, STATEMENT_PAGE, signal),
      ])
      if (who.kind === 'external') {
        setLoad({ state: 'system' })
        return
      }
      // The statement's balance comes from the same snapshot as its entries.
      setWallet({ ...account, balance_paise: statement.balance_paise })
      setEntries(statement.entries)
      setNextAfterId(statement.next_after_id)
      setLoad({ state: 'ready' })
    } catch (e) {
      if (signal?.aborted) return
      if (e instanceof ApiError && e.status === 404) setLoad({ state: 'missing' })
      else setLoad({ state: 'error', error: e })
    }
  }, [id])

  useEffect(() => {
    const controller = new AbortController()
    void loadWallet(controller.signal)
    return () => controller.abort()
  }, [loadWallet])

  // Resolve the names of the other side of each entry, once per account id.
  useEffect(() => {
    const unknown = [...new Set(entries.map((e) => e.counterparty_account_id))].filter((cid) => !counterparties.has(cid))
    if (unknown.length === 0) return
    let cancelled = false
    void Promise.allSettled(unknown.map(lookupCounterparty)).then((results) => {
      if (cancelled) return
      setCounterparties((prev) => {
        const next = new Map(prev)
        results.forEach((r) => r.status === 'fulfilled' && next.set(r.value.id, r.value))
        return next
      })
    })
    return () => {
      cancelled = true
    }
  }, [entries, counterparties])

  const loadMore = async () => {
    if (!id || !nextAfterId) return
    setLoadingMore(true)
    try {
      const statement = await api.getStatement(id, nextAfterId, STATEMENT_PAGE)
      setEntries((all) => [...all, ...statement.entries])
      setNextAfterId(statement.next_after_id)
    } catch (e) {
      const plain = explain(e)
      toast({ tone: 'error', title: plain.title, message: plain.message })
    } finally {
      setLoadingMore(false)
    }
  }

  // After a payment, refresh the balance, and append new entries if the
  // statement is loaded to its end (otherwise they arrive with "Load more").
  const onSettled = async (attempt: Attempt) => {
    if (!id || attempt.outcome.type !== 'success') return
    try {
      const account = await api.getAccount(id)
      setWallet(account)
      if (nextAfterId === null) {
        const lastId = entries.length ? entries[entries.length - 1].id : null
        const statement = await api.getStatement(id, lastId, 200)
        setEntries((all) => {
          const seen = new Set(all.map((e) => e.id))
          return [...all, ...statement.entries.filter((e) => !seen.has(e.id))]
        })
        setNextAfterId(statement.next_after_id)
      }
    } catch {
      /* the next load will catch up */
    }
  }

  const sparkValues = useMemo(() => {
    if (entries.length === 0) return []
    const first = entries[0]
    const before = first.direction === 'credit' ? first.balance_after_paise - first.amount_paise : first.balance_after_paise + first.amount_paise
    return [before, ...entries.map((e) => e.balance_after_paise)]
  }, [entries])

  const totals = useMemo(() => {
    let inflow = 0
    let outflow = 0
    for (const e of entries) {
      if (e.direction === 'credit') inflow += e.amount_paise
      else outflow += e.amount_paise
    }
    return { inflow, outflow }
  }, [entries])

  const back = (
    <Link to="/" className="mb-8 inline-flex items-center gap-2 rounded-lg text-sm font-semibold text-muted transition-colors hover:text-text">
      <ArrowLeft className="size-4" aria-hidden />
      All wallets
    </Link>
  )

  if (load.state === 'missing' || load.state === 'system' || load.state === 'error') {
    return (
      <>
        {back}
        {load.state === 'missing' && (
          <StatePanel icon={<SearchX className="size-6" />} title="Wallet not found">
            There is no wallet {id ? <span className="figures">{idLabel(id)}</span> : 'at this address'}. It may never have existed.
          </StatePanel>
        )}
        {load.state === 'system' && (
          <StatePanel icon={<Landmark className="size-6" />} title="This is a system account">
            Account <span className="figures">{id ? idLabel(id) : ''}</span> is one of the ten external accounts that deposits come from. It is not a
            wallet, so it has no page here.
          </StatePanel>
        )}
        {load.state === 'error' && (
          <StatePanel
            tone="error"
            icon={<WifiOff className="size-6" />}
            title={explain(load.error).title}
            action={<Button icon={<RefreshCw className="size-4" aria-hidden />} onClick={() => void loadWallet()}>Try again</Button>}
          >
            {explain(load.error).message}
          </StatePanel>
        )}
      </>
    )
  }

  return (
    <>
      {back}
      {/* Small screens: hero, payments, statement. Wide screens: payments in a
          right-hand column beside the hero and statement. */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(320px,380px)] lg:grid-rows-[auto_1fr] lg:gap-8">
          {/* Hero */}
          <section className="surface relative min-w-0 overflow-hidden p-6 sm:p-8 lg:col-start-1 lg:row-start-1" aria-labelledby="wallet-name">
            <div className="pointer-events-none absolute -top-24 -right-24 size-72 rounded-full bg-[radial-gradient(closest-side,var(--gold-soft),transparent)]" aria-hidden />
            {load.state === 'loading' || !wallet ? (
              <div role="status" aria-label="Loading wallet" className="space-y-4">
                <Skeleton className="h-3 w-24" />
                <Skeleton className="h-7 w-48" />
                <Skeleton className="mt-6 h-14 w-72 max-w-full" />
                <Skeleton className="mt-6 h-[72px] w-full" />
              </div>
            ) : (
              <>
                <div className="relative flex flex-wrap items-start justify-between gap-4">
                  <div className="min-w-0">
                    <p className="eyebrow">
                      Wallet <span className="figures tracking-normal">{idLabel(wallet.id)}</span>
                    </p>
                    <h1 id="wallet-name" className="mt-2 truncate text-2xl font-semibold tracking-[-0.025em] sm:text-[28px]">
                      {wallet.name}
                    </h1>
                  </div>
                </div>
                <div className="relative mt-8">
                  <p className="text-[13px] font-semibold text-muted">Balance</p>
                  <p className="mt-1" aria-live="polite" aria-atomic="true">
                    <span className="sr-only">Balance </span>
                    <CountUp
                      paise={wallet.balance_paise}
                      className="block text-[40px] leading-none font-medium tracking-[-0.045em] sm:text-[56px]"
                      paiseClassName="text-[0.5em] tracking-[-0.02em] text-muted"
                    />
                  </p>
                </div>
                <div className="relative mt-8">
                  {sparkValues.length >= 2 ? (
                    <Sparkline values={sparkValues} label={`Balance over the ${entries.length} loaded statement entries`} />
                  ) : (
                    <div className="grid h-[72px] place-items-center rounded-xl border border-dashed border-line-strong text-xs text-faint">
                      The balance line appears after the first payment
                    </div>
                  )}
                  <dl className="mt-6 grid grid-cols-2 gap-4 border-t border-line pt-5 text-sm sm:grid-cols-3">
                    <div>
                      <dt className="eyebrow">Money in</dt>
                      <dd className="mt-1.5 text-credit"><Money paise={totals.inflow} sign="+" /></dd>
                    </div>
                    <div>
                      <dt className="eyebrow">Money out</dt>
                      <dd className="mt-1.5 text-debit"><Money paise={totals.outflow} sign="-" /></dd>
                    </div>
                    <div className="col-span-2 sm:col-span-1">
                      <dt className="eyebrow">Entries</dt>
                      <dd className="figures mt-1.5">{entries.length}{nextAfterId ? '+' : ''} loaded</dd>
                    </div>
                  </dl>
                </div>
              </>
            )}
          </section>

        {/* Payments */}
        <div className="space-y-6 lg:col-start-2 lg:row-span-2 lg:row-start-1">
          {wallet && load.state === 'ready' ? (
            <>
              <PaymentPanel kind="deposit" wallet={wallet} onSettled={(a) => void onSettled(a)} />
              <PaymentPanel kind="transfer" wallet={wallet} onSettled={(a) => void onSettled(a)} />
            </>
          ) : (
            <>
              <div className="surface h-[380px] p-6" aria-hidden><Skeleton className="h-9 w-40" /></div>
              <div className="surface h-[440px] p-6" aria-hidden><Skeleton className="h-9 w-40" /></div>
            </>
          )}
        </div>

          {/* Statement */}
          <section className="surface min-w-0 self-start p-4 sm:p-6 lg:col-start-1 lg:row-start-2" aria-labelledby="statement-heading">
            <div className="mb-4 flex items-baseline justify-between gap-4 px-1 sm:mb-6 sm:px-3">
              <h2 id="statement-heading" className="text-[17px] font-semibold tracking-[-0.01em]">Statement</h2>
              <p className="text-xs text-faint">Oldest first</p>
            </div>
            {load.state === 'loading' ? (
              <TimelineSkeleton />
            ) : entries.length === 0 ? (
              <div className="flex flex-col items-center px-6 py-12 text-center">
                <div className="mb-5 grid size-12 place-items-center rounded-2xl border border-line-strong bg-gold-soft text-gold" aria-hidden>
                  <ReceiptText className="size-5" />
                </div>
                <p className="font-semibold">No entries yet</p>
                <p className="mt-1.5 max-w-xs text-sm leading-6 text-muted">Make a deposit. Each payment adds one line here, with the balance after it.</p>
              </div>
            ) : (
              <>
                <Timeline entries={entries} counterparties={counterparties} />
                {nextAfterId && (
                  <div className="mt-6 flex justify-center">
                    <Button busy={loadingMore} onClick={() => void loadMore()}>Load more entries</Button>
                  </div>
                )}
              </>
            )}
          </section>

      </div>
    </>
  )
}
