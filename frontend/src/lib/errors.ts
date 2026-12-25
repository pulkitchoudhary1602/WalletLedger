import { ApiError } from './api'

/** Failures where the server may or may not have done the work. The same
 * request, with the same Idempotency-Key, is safe to send again. */
export function isRetryable(error: unknown): error is ApiError {
  if (!(error instanceof ApiError)) return false
  if (error.kind !== 'http') return true // network error or timeout
  // 503 is the API's "database busy, retry". 502 and 504 come from a proxy that
  // lost the connection: the API may have committed, so they are just as unknown.
  return error.status === 502 || error.status === 503 || error.status === 504
}

export interface PlainError {
  title: string
  message: string
}

/** Turn a failed request into a sentence a person can act on. */
export function explain(error: unknown, context: 'payment' | 'read' = 'read'): PlainError {
  if (!(error instanceof ApiError)) {
    return { title: 'Something went wrong', message: 'An unexpected error happened in the page.' }
  }
  const unknownOutcome =
    context === 'payment'
      ? ' The payment may or may not have gone through. Retrying sends the same key, so it can never be charged twice.'
      : ''
  if (error.kind === 'network') {
    return { title: 'Could not reach the server', message: `Check that the API is running.${unknownOutcome}` }
  }
  if (error.kind === 'timeout') {
    return { title: 'No reply in 15 seconds', message: `The server took too long to answer.${unknownOutcome}` }
  }
  const detail = error.detail ?? ''
  switch (error.status) {
    case 400:
      if (/must be different/.test(detail)) {
        return { title: 'Same wallet', message: 'A wallet cannot send money to itself. Pick another receiver.' }
      }
      if (/system account/.test(detail)) {
        return { title: 'Not a wallet', message: 'That account belongs to the system and cannot take part in transfers.' }
      }
      return { title: 'Not allowed', message: detail || 'The server refused this request.' }
    case 404:
      return { title: 'Wallet not found', message: detail ? `${detail.replace('Account', 'Wallet')}. It may never have existed.` : 'That wallet does not exist.' }
    case 409:
      return { title: 'Not enough money', message: 'This wallet does not have enough money for that payment. Nothing was moved.' }
    case 422:
      if (/Idempotency-Key/.test(detail)) {
        return { title: 'Key already used', message: 'This idempotency key belongs to a different payment, so the server refused it. Nothing was moved.' }
      }
      return { title: 'Input rejected', message: 'The server could not accept these values. Check the amount and the wallets.' }
    case 502:
    case 504:
      return { title: 'The connection broke', message: `A proxy lost the connection to the API.${unknownOutcome}` }
    case 503:
      return { title: 'The database is busy', message: `The server gave up after several attempts.${unknownOutcome || ' Try again in a moment.'}` }
    default:
      return { title: `Server error (${error.status})`, message: detail || 'The server could not handle the request.' }
  }
}
