import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, sendPayment, type Exchange, type PaymentRequest, type Transfer } from './api'
import { isRetryable } from './errors'

/** One request as sent and answered, for the "Request details" disclosure. */
export interface Attempt {
  id: string
  payment: PaymentRequest
  key: string
  at: Date
  /** How many times this key was sent before a definite answer. */
  sends: number
  outcome:
    | { type: 'success'; exchange: Exchange<Transfer>; lostReplySimulated: boolean }
    | { type: 'failure'; error: ApiError; retryable: boolean }
}

export type Phase = 'idle' | 'sending' | 'waiting-to-retry' | 'retryable'

function newKey(): string {
  return crypto.randomUUID()
}

/**
 * The idempotency rules of the console, in one place:
 * - a key is created before the first request of an attempt and kept in state;
 * - after a network error, timeout or 503 the same request is resent with the
 *   same key, after Retry-After seconds if the server sent that header;
 * - after a definite answer, or when the form is edited, a new key is made.
 */
export function usePayment(onSettled?: (attempt: Attempt) => void) {
  const [key, setKey] = useState(newKey)
  const [phase, setPhase] = useState<Phase>('idle')
  const [pending, setPending] = useState<{ payment: PaymentRequest; sends: number } | null>(null)
  const [retryIn, setRetryIn] = useState(0)
  const [last, setLast] = useState<Attempt | null>(null)
  const timer = useRef<number | undefined>(undefined)
  // True while the pending request's first reply was thrown away on purpose.
  const pendingWasSimulated = useRef(false)
  const settled = useRef(onSettled)
  settled.current = onSettled

  useEffect(() => () => window.clearInterval(timer.current), [])

  const startCountdown = useCallback((seconds: number) => {
    window.clearInterval(timer.current)
    setRetryIn(seconds)
    if (seconds <= 0) {
      setPhase('retryable')
      return
    }
    setPhase('waiting-to-retry')
    timer.current = window.setInterval(() => {
      setRetryIn((s) => {
        if (s <= 1) {
          window.clearInterval(timer.current)
          setPhase('retryable')
          return 0
        }
        return s - 1
      })
    }, 1000)
  }, [])

  const send = useCallback(
    async (payment: PaymentRequest, options: { simulateLostReply?: boolean; sends?: number } = {}) => {
      const sends = (options.sends ?? 0) + 1
      setPhase('sending')
      setPending({ payment, sends })
      const attemptKey = key
      try {
        const exchange = await sendPayment(payment, attemptKey)
        if (options.simulateLostReply) {
          // The server has committed and answered; the page throws the answer
          // away, exactly as if the connection had dropped on the way back.
          throw new ApiError('network', 'Reply discarded (simulated lost reply)')
        }
        const attempt: Attempt = {
          id: newKey(), payment, key: attemptKey, at: new Date(), sends,
          outcome: { type: 'success', exchange, lostReplySimulated: sends > 1 && pendingWasSimulated.current },
        }
        pendingWasSimulated.current = false
        setLast(attempt)
        setPending(null)
        setPhase('idle')
        setKey(newKey())
        settled.current?.(attempt)
      } catch (error) {
        const apiError = error instanceof ApiError ? error : new ApiError('network', String(error))
        if (isRetryable(apiError)) {
          if (options.simulateLostReply) pendingWasSimulated.current = true
          const attempt: Attempt = {
            id: newKey(), payment, key: attemptKey, at: new Date(), sends,
            outcome: { type: 'failure', error: apiError, retryable: true },
          }
          setLast(attempt)
          startCountdown(apiError.retryAfterSeconds ?? 0)
          return // keep the key and the pending request for Retry
        }
        pendingWasSimulated.current = false
        const attempt: Attempt = {
          id: newKey(), payment, key: attemptKey, at: new Date(), sends,
          outcome: { type: 'failure', error: apiError, retryable: false },
        }
        setLast(attempt)
        setPending(null)
        setPhase('idle')
        setKey(newKey())
        settled.current?.(attempt)
      }
    },
    [key, startCountdown],
  )

  const retry = useCallback(() => {
    if (pending && phase === 'retryable') void send(pending.payment, { sends: pending.sends })
  }, [pending, phase, send])

  /** The form changed: the next payment is a new attempt with a new key. */
  const reset = useCallback(() => {
    window.clearInterval(timer.current)
    pendingWasSimulated.current = false
    setPending(null)
    setPhase('idle')
    setRetryIn(0)
    setKey((k) => (phase === 'idle' && !pending ? k : newKey()))
  }, [phase, pending])

  return { key, phase, retryIn, last, pending, send, retry, reset }
}
