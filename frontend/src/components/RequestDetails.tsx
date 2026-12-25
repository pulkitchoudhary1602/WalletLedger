import { useState } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { Check, ChevronDown, Copy, Repeat2 } from 'lucide-react'
import { api, sendPayment, type Exchange, type Transfer } from '../lib/api'
import { explain } from '../lib/errors'
import { formatPaise } from '../lib/money'
import type { Attempt } from '../lib/usePayment'
import { Button } from './ui'

function CopyButton({ text, label }: { text: string; label: string }) {
  const [copied, setCopied] = useState(false)
  return (
    <button
      type="button"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text)
          setCopied(true)
          window.setTimeout(() => setCopied(false), 1500)
        } catch {
          /* clipboard blocked: nothing to do */
        }
      }}
      className="grid size-7 shrink-0 place-items-center rounded-lg text-faint hover:bg-ink-3 hover:text-text"
      aria-label={copied ? 'Copied' : label}
    >
      {copied ? <Check className="size-3.5 text-credit" aria-hidden /> : <Copy className="size-3.5" aria-hidden />}
    </button>
  )
}

function Row({ term, children }: { term: string; children: React.ReactNode }) {
  return (
    <div className="grid grid-cols-[88px_1fr] items-start gap-3 py-2">
      <dt className="pt-0.5 text-xs font-semibold text-faint">{term}</dt>
      <dd className="min-w-0">{children}</dd>
    </div>
  )
}

function pretty(text: string): string {
  try {
    return JSON.stringify(JSON.parse(text), null, 2)
  } catch {
    return text
  }
}

interface Replay {
  exchange: Exchange<Transfer>
  identical: boolean
  balanceBefore: number
  balanceAfter: number
}

/** The key, status and response of one payment, with a replay of the same
 * request to show that the server answers from its stored response. */
export function RequestDetails({ attempt, balanceAccountId }: { attempt: Attempt; balanceAccountId: number }) {
  const [open, setOpen] = useState(false)
  const [replaying, setReplaying] = useState(false)
  const [replay, setReplay] = useState<Replay | null>(null)
  const [replayError, setReplayError] = useState<string | null>(null)

  const path = attempt.payment.kind === 'deposit' ? `/accounts/${attempt.payment.accountId}/deposits` : '/transfers'
  const outcome = attempt.outcome
  const status = outcome.type === 'success' ? outcome.exchange.status : outcome.error.status
  const responseText =
    outcome.type === 'success'
      ? outcome.exchange.responseText
      : outcome.error.body !== null
        ? JSON.stringify(outcome.error.body)
        : `(no response: ${outcome.error.message})`

  const doReplay = async () => {
    if (outcome.type !== 'success') return
    setReplaying(true)
    setReplayError(null)
    try {
      const before = await api.getAccount(balanceAccountId)
      const exchange = await sendPayment(attempt.payment, attempt.key)
      const after = await api.getAccount(balanceAccountId)
      setReplay({
        exchange,
        identical: exchange.responseText === outcome.exchange.responseText,
        balanceBefore: before.balance_paise,
        balanceAfter: after.balance_paise,
      })
    } catch (e) {
      setReplayError(explain(e, 'payment').message)
    } finally {
      setReplaying(false)
    }
  }

  return (
    <div className="rounded-2xl border border-line bg-ink-1/60">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        className="flex w-full items-center justify-between gap-3 rounded-2xl px-4 py-3 text-left text-[13px] font-semibold text-muted hover:text-text"
      >
        <span>Request details</span>
        <span className="flex items-center gap-2">
          <span className="figures rounded-md bg-ink-3 px-1.5 py-0.5 text-[11px] text-muted">{status ?? '—'}</span>
          <ChevronDown className={`size-4 transition-transform duration-200 ${open ? 'rotate-180' : ''}`} aria-hidden />
        </span>
      </button>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: 'auto', opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
            className="overflow-hidden"
          >
            <div className="border-t border-line px-4 pt-2 pb-4">
              <dl className="divide-y divide-line text-[13px]">
                <Row term="Request">
                  <span className="figures break-all">POST {path}</span>
                </Row>
                <Row term="Key">
                  <span className="flex items-start gap-1">
                    <span className="figures pt-1 break-all text-gold">{attempt.key}</span>
                    <CopyButton text={attempt.key} label="Copy idempotency key" />
                  </span>
                </Row>
                <Row term="Sent">
                  <span className="figures">
                    {attempt.sends} {attempt.sends === 1 ? 'time' : 'times'}
                  </span>
                  {attempt.sends > 1 && <span className="text-faint"> with the same key</span>}
                </Row>
                <Row term="Status">
                  <span className="figures">{status ?? 'none'}</span>
                  {outcome.type === 'failure' && outcome.retryable && <span className="text-faint"> · outcome unknown</span>}
                </Row>
                <Row term="Response">
                  <pre className="figures max-h-48 overflow-auto rounded-lg bg-ink-0 p-3 text-[12px] leading-5 whitespace-pre-wrap text-muted">
                    {pretty(responseText)}
                  </pre>
                </Row>
              </dl>

              {outcome.type === 'success' ? (
                <div className="mt-4 space-y-3">
                  <Button size="sm" icon={<Repeat2 className="size-3.5" aria-hidden />} busy={replaying} onClick={() => void doReplay()}>
                    Send the same request again
                  </Button>
                  <div aria-live="polite">
                    {replay && (
                      <div className={`rounded-xl border p-3 text-[13px] leading-5 ${replay.identical && replay.balanceBefore === replay.balanceAfter ? 'border-credit/25 bg-credit-soft' : 'border-debit/30 bg-debit-soft'}`}>
                        <p className="font-semibold">
                          {replay.identical ? 'Identical stored response' : 'The response was different'}
                          {' · '}
                          <span className="figures">HTTP {replay.exchange.status}</span>
                        </p>
                        <p className="mt-1 text-muted">
                          Same key, same transfer <span className="figures text-text">#{replay.exchange.responseBody.id}</span>. Balance{' '}
                          <span className="figures text-text">{formatPaise(replay.balanceBefore)}</span> before and{' '}
                          <span className="figures text-text">{formatPaise(replay.balanceAfter)}</span> after:{' '}
                          {replay.balanceBefore === replay.balanceAfter ? 'no second transfer was made.' : 'the balance changed.'}
                        </p>
                      </div>
                    )}
                    {replayError && <p className="text-[13px] text-debit">{replayError}</p>}
                  </div>
                </div>
              ) : !outcome.retryable ? (
                <p className="mt-3 text-[12px] leading-5 text-faint">
                  A failed payment does not keep its key: the rollback removed it. Sending it again would run the payment
                  again, so the next attempt uses a new key.
                </p>
              ) : null}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}
