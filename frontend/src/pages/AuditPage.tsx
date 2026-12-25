import { useCallback, useEffect, useState } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { CheckCircle2, RefreshCw, ShieldAlert, ShieldCheck, WifiOff, XCircle } from 'lucide-react'
import { api, type Reconciliation } from '../lib/api'
import { explain } from '../lib/errors'
import { Button, PageHeader, Skeleton, StatePanel } from '../components/ui'

/** Plain descriptions of the seven checks in app/reconciliation.py. */
const CHECKS: Record<string, { title: string; body: string }> = {
  ledger_balanced: { title: 'Debits equal credits', body: 'Across the whole ledger, money out equals money in.' },
  balances_sum_to_zero: { title: 'Balances sum to zero', body: 'Wallets plus the external accounts add up to exactly ₹0.00.' },
  transfer_entries: { title: 'Two entries per transfer', body: 'Every transfer has one debit and one credit for its amount.' },
  account_balance: { title: 'Stored balances match', body: 'Each account’s stored balance equals the sum of its entries.' },
  entry_running_balance: { title: 'Running balances match', body: 'Each entry’s “balance after” equals the running total up to it.' },
  no_negative_user_balance: { title: 'No wallet below zero', body: 'Only the external system accounts may be negative.' },
  idempotency_key_transfer: { title: 'Keys point to transfers', body: 'Every saved idempotency key points to a transfer that exists.' },
}

const timeFormat = new Intl.DateTimeFormat('en-IN', { hour: '2-digit', minute: '2-digit', second: '2-digit' })

export function AuditPage() {
  const [result, setResult] = useState<Reconciliation | null>(null)
  const [ranAt, setRanAt] = useState<Date | null>(null)
  const [running, setRunning] = useState(false)
  const [error, setError] = useState<unknown>(null)

  const run = useCallback(async () => {
    setRunning(true)
    setError(null)
    try {
      setResult(await api.reconcile())
      setRanAt(new Date())
    } catch (e) {
      setError(e)
    } finally {
      setRunning(false)
    }
  }, [])

  useEffect(() => {
    void run()
  }, [run])

  const problems = new Map((result?.problems ?? []).map((p) => [p.check, p]))

  return (
    <>
      <PageHeader
        eyebrow="Reconciliation"
        title="Audit"
        actions={
          <>
            {ranAt && (
              <p className="text-xs text-faint">
                Last run <time dateTime={ranAt.toISOString()} className="figures text-muted">{timeFormat.format(ranAt)}</time>
              </p>
            )}
            <Button variant="primary" icon={<RefreshCw className="size-4" aria-hidden />} busy={running} onClick={() => void run()}>
              Run audit
            </Button>
          </>
        }
      >
        The server recomputes everything from the ledger entries in one consistent snapshot and compares it with the stored
        data. It only reports problems; it never repairs them.
      </PageHeader>

      <div aria-live="polite" aria-busy={running}>
        {error && !result ? (
          <StatePanel
            tone="error"
            icon={<WifiOff className="size-6" />}
            title={explain(error).title}
            action={<Button onClick={() => void run()}>Try again</Button>}
          >
            {explain(error).message}
          </StatePanel>
        ) : !result ? (
          <div role="status" aria-label="Running audit">
            <Skeleton className="mb-8 h-[104px] w-full rounded-[20px]" />
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
              {Array.from({ length: 7 }, (_, i) => <Skeleton key={i} className="h-[148px] rounded-[20px]" />)}
            </div>
          </div>
        ) : (
          <>
            {error && (
              <p className="mb-4 rounded-xl border border-debit/30 bg-debit-soft px-4 py-3 text-sm text-debit">
                The latest run failed: {explain(error).message} Showing the previous result.
              </p>
            )}
            <AnimatePresence mode="wait">
              <motion.div
                key={ranAt?.getTime()}
                initial={{ opacity: 0, y: 6 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0 }}
                transition={{ duration: 0.25 }}
                className={`surface relative mb-8 flex items-center gap-5 overflow-hidden p-6 sm:p-7 ${
                  result.ok ? '' : 'border-debit/40'
                }`}
              >
                <div className={`absolute inset-y-0 left-0 w-1 ${result.ok ? 'bg-credit' : 'bg-debit'}`} aria-hidden />
                <div className={`grid size-12 shrink-0 place-items-center rounded-2xl ${result.ok ? 'bg-credit-soft text-credit' : 'bg-debit-soft text-debit'}`} aria-hidden>
                  {result.ok ? <ShieldCheck className="size-6" /> : <ShieldAlert className="size-6" />}
                </div>
                <div>
                  <p className="text-lg font-semibold tracking-[-0.01em]">
                    {result.ok ? 'The books balance' : `${result.problems.length} of ${result.checks.length} checks found problems`}
                  </p>
                  <p className="mt-1 text-sm text-muted">
                    {result.ok
                      ? `All ${result.checks.length} checks passed. Every rupee is accounted for.`
                      : 'Something stored no longer matches the ledger. This points to a bug: find the cause before changing any data.'}
                  </p>
                </div>
              </motion.div>
            </AnimatePresence>

            <motion.ul
              className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3"
              initial="hidden"
              animate="show"
              key={`cards-${ranAt?.getTime()}`}
              variants={{ show: { transition: { staggerChildren: 0.04 } } }}
            >
              {result.checks.map((check) => {
                const info = CHECKS[check.name] ?? { title: check.name, body: '' }
                const problem = problems.get(check.name)
                return (
                  <motion.li
                    key={check.name}
                    variants={{ hidden: { opacity: 0, y: 10 }, show: { opacity: 1, y: 0, transition: { duration: 0.3 } } }}
                    className={`surface flex flex-col p-5 ${check.ok ? '' : 'border-debit/40'}`}
                  >
                    <div className="flex items-start justify-between gap-3">
                      <p className="font-semibold tracking-[-0.01em]">{info.title}</p>
                      <span
                        className={`inline-flex shrink-0 items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold ${
                          check.ok ? 'bg-credit-soft text-credit' : 'bg-debit-soft text-debit'
                        }`}
                      >
                        {check.ok ? <CheckCircle2 className="size-3.5" aria-hidden /> : <XCircle className="size-3.5" aria-hidden />}
                        {check.ok ? 'OK' : 'Problem'}
                      </span>
                    </div>
                    <p className="mt-2 text-[13px] leading-5 text-muted">{info.body}</p>
                    <p className="figures mt-auto pt-4 text-[11px] text-faint">{check.name}</p>
                    {problem && (
                      <div className="mt-4 rounded-xl border border-debit/25 bg-debit-soft p-3 text-[13px]">
                        <p className="font-semibold text-debit">
                          <span className="figures">{problem.total}</span> {problem.total === 1 ? 'record' : 'records'} failed
                        </p>
                        {problem.detail && <p className="mt-1 text-muted">{problem.detail}</p>}
                        {problem.ids.length > 0 && (
                          <>
                            <p className="mt-2 text-xs text-faint">
                              {problem.ids.length < problem.total ? `First ${problem.ids.length} ids` : 'Ids'}
                            </p>
                            <ul className="figures mt-1 flex max-h-28 flex-wrap gap-1.5 overflow-auto text-xs">
                              {problem.ids.map((pid) => (
                                <li key={String(pid)} className="rounded-md bg-ink-0 px-1.5 py-0.5 text-text">{String(pid)}</li>
                              ))}
                            </ul>
                          </>
                        )}
                      </div>
                    )}
                  </motion.li>
                )
              })}
            </motion.ul>
          </>
        )}
      </div>
    </>
  )
}
