import { useEffect, useId, useState, type FormEvent } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { AlertCircle, ArrowDownLeft, ArrowUpRight, CheckCircle2, KeyRound, RotateCcw } from 'lucide-react'
import type { Account, PaymentRequest } from '../lib/api'
import { explain } from '../lib/errors'
import { formatPaise, parseRupees } from '../lib/money'
import { usePayment, type Attempt } from '../lib/usePayment'
import { AccountPicker } from './AccountPicker'
import { RequestDetails } from './RequestDetails'
import { useToast } from './Toast'
import { Button, Field, idLabel } from './ui'

export function PaymentPanel({
  kind,
  wallet,
  onSettled,
}: {
  kind: 'deposit' | 'transfer'
  wallet: Account
  onSettled: (attempt: Attempt) => void
}) {
  const toast = useToast()
  const headingId = useId()
  const lostReplyId = useId()
  const [amount, setAmount] = useState('')
  const [amountError, setAmountError] = useState<string | null>(null)
  const [receiver, setReceiver] = useState<Account | null>(null)
  const [receiverError, setReceiverError] = useState<string | null>(null)
  const [simulateLostReply, setSimulateLostReply] = useState(false)

  const payment = usePayment((attempt) => {
    if (attempt.outcome.type === 'success') {
      const what = kind === 'deposit' ? 'Deposit' : 'Transfer'
      toast({ tone: 'success', title: `${what} of ${formatPaise(attempt.payment.amountPaise)} done`, message: `Transfer #${attempt.outcome.exchange.responseBody.id} is in the ledger.` })
      setAmount('')
      setSimulateLostReply(false)
    } else {
      const plain = explain(attempt.outcome.error, 'payment')
      toast({ tone: 'error', title: plain.title, message: plain.message })
    }
    onSettled(attempt)
  })

  // If the wallet changes (navigating between wallets), start over.
  const { reset } = payment
  useEffect(() => {
    setAmount('')
    setReceiver(null)
  }, [wallet.id])

  const edited = () => {
    setAmountError(null)
    setReceiverError(null)
    reset()
  }

  const submit = (event: FormEvent) => {
    event.preventDefault()
    const parsed = parseRupees(amount)
    let ok = true
    if (!parsed.ok) {
      setAmountError(parsed.error)
      ok = false
    }
    if (kind === 'transfer' && !receiver) {
      setReceiverError('Choose who receives the money.')
      ok = false
    }
    if (!ok || !parsed.ok) return
    const request: PaymentRequest = {
      kind,
      accountId: wallet.id,
      toAccountId: receiver?.id,
      amountPaise: parsed.paise,
    }
    void payment.send(request, { simulateLostReply })
  }

  const busy = payment.phase === 'sending'
  const awaitingRetry = payment.phase === 'retryable' || payment.phase === 'waiting-to-retry'
  const last = payment.last
  const lastFailure = last?.outcome.type === 'failure' ? last.outcome : null
  const plain = lastFailure ? explain(lastFailure.error, 'payment') : null
  const Icon = kind === 'deposit' ? ArrowDownLeft : ArrowUpRight

  return (
    <section aria-labelledby={headingId} className="surface p-6">
      <div className="mb-6 flex items-center gap-3">
        <span className={`grid size-9 place-items-center rounded-xl ${kind === 'deposit' ? 'bg-credit-soft text-credit' : 'bg-gold-soft text-gold'}`} aria-hidden>
          <Icon className="size-[18px]" />
        </span>
        <div>
          <h2 id={headingId} className="text-[15px] font-semibold">{kind === 'deposit' ? 'Deposit' : 'Send money'}</h2>
          <p className="text-xs text-faint">{kind === 'deposit' ? 'Add play money from outside the system' : 'Move money to another wallet'}</p>
        </div>
      </div>

      <form onSubmit={submit} noValidate className="space-y-5">
        {kind === 'transfer' && (
          <AccountPicker
            excludeId={wallet.id}
            value={receiver}
            onChange={(a) => {
              setReceiver(a)
              edited()
            }}
            error={receiverError}
          />
        )}
        <Field
          label="Amount in rupees"
          adornment="₹"
          mono
          inputMode="decimal"
          autoComplete="off"
          placeholder="0.00"
          value={amount}
          onChange={(e) => {
            setAmount(e.target.value)
            edited()
          }}
          error={amountError}
          hint={kind === 'transfer' ? <>Available <span className="figures">{formatPaise(wallet.balance_paise)}</span></> : 'Up to ₹1,00,00,000.00 at a time'}
        />

        <div className="flex items-start gap-3">
          <input
            id={lostReplyId}
            type="checkbox"
            checked={simulateLostReply}
            onChange={(e) => {
              setSimulateLostReply(e.target.checked)
              edited()
            }}
            className="mt-0.5 size-4 shrink-0 accent-[var(--gold)]"
          />
          <label htmlFor={lostReplyId} className="text-[13px] leading-5 text-muted">
            Simulate a lost reply
            <span className="block text-xs text-faint">The server commits, but the page throws its answer away. Then retry with the same key.</span>
          </label>
        </div>

        <div className="flex items-center gap-2 rounded-xl bg-ink-1/70 px-3 py-2 text-xs text-faint">
          <KeyRound className="size-3.5 shrink-0 text-gold" aria-hidden />
          <span className="shrink-0">{awaitingRetry ? 'Retry key' : 'Next key'}</span>
          <span className="figures truncate text-muted" title={payment.key}>{payment.key}</span>
        </div>

        {!awaitingRetry && (
          <Button type="submit" variant="primary" size="lg" className="w-full" busy={busy}>
            {busy ? 'Sending…' : kind === 'deposit' ? 'Deposit' : 'Send'}
          </Button>
        )}
      </form>

      <div aria-live="polite" className="mt-5 space-y-4 empty:mt-0">
        <AnimatePresence mode="popLayout" initial={false}>
          {awaitingRetry && lastFailure && plain && (
            <motion.div
              key="retry"
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0 }}
              className="rounded-2xl border border-gold/30 bg-gold-soft p-4"
            >
              <p className="flex items-center gap-2 text-sm font-semibold">
                <AlertCircle className="size-4 text-gold" aria-hidden />
                {plain.title}
              </p>
              <p className="mt-1.5 text-[13px] leading-5 text-muted">{plain.message}</p>
              <div className="mt-4 flex flex-wrap gap-2">
                <Button
                  variant="primary"
                  size="md"
                  icon={<RotateCcw className="size-4" aria-hidden />}
                  disabled={payment.phase !== 'retryable'}
                  onClick={payment.retry}
                >
                  {payment.phase === 'waiting-to-retry' ? `Retry in ${payment.retryIn}s` : 'Retry with the same key'}
                </Button>
                <Button variant="ghost" onClick={edited}>Start over</Button>
              </div>
            </motion.div>
          )}
          {!awaitingRetry && last && (
            <motion.div key={last.id} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}>
              <LastResult attempt={last} />
            </motion.div>
          )}
        </AnimatePresence>
        {last && <RequestDetails key={last.id} attempt={last} balanceAccountId={wallet.id} />}
      </div>
    </section>
  )
}

function LastResult({ attempt }: { attempt: Attempt }) {
  if (attempt.outcome.type === 'success') {
    const transfer = attempt.outcome.exchange.responseBody
    return (
      <div className="flex items-start gap-3 rounded-2xl border border-credit/25 bg-credit-soft p-4">
        <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-credit" aria-hidden />
        <div className="text-[13px] leading-5">
          <p className="font-semibold">
            {formatPaise(transfer.amount_paise)} {attempt.payment.kind === 'deposit' ? 'deposited' : `sent to ${idLabel(transfer.to_account_id)}`}
          </p>
          <p className="text-muted">
            Transfer <span className="figures">#{transfer.id}</span>
            {attempt.sends > 1 && <> · answered on send {attempt.sends} with the same key, so it happened once</>}
          </p>
        </div>
      </div>
    )
  }
  const plain = explain(attempt.outcome.error, 'payment')
  return (
    <div className="flex items-start gap-3 rounded-2xl border border-debit/30 bg-debit-soft p-4">
      <AlertCircle className="mt-0.5 size-4 shrink-0 text-debit" aria-hidden />
      <div className="text-[13px] leading-5">
        <p className="font-semibold">{plain.title}</p>
        <p className="text-muted">{plain.message}</p>
      </div>
    </div>
  )
}
