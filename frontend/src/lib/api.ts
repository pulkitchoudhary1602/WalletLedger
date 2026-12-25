// A small client for the WalletLedger API. Every call has a 15-second timeout
// and returns a description of the exchange, so the UI can show the key, the
// status and the raw response.

const BASE_URL = (import.meta.env.VITE_API_URL ?? '/api').replace(/\/+$/, '')
export const API_BASE_URL = BASE_URL
export const REQUEST_TIMEOUT_MS = 15_000

export interface Account {
  id: number
  name: string
  balance_paise: number
}

export interface AccountPage {
  accounts: Account[]
  next_after_id: number | null
}

export interface StatementEntry {
  id: number
  transfer_id: number
  direction: 'debit' | 'credit'
  amount_paise: number
  created_at: string
  counterparty_account_id: number
  balance_after_paise: number
}

export interface Statement {
  balance_paise: number
  entries: StatementEntry[]
  next_after_id: number | null
}

export interface Transfer {
  id: number
  from_account_id: number
  to_account_id: number
  amount_paise: number
  created_at: string
}

export interface Reconciliation {
  ok: boolean
  checks: { name: string; ok: boolean }[]
  problems: { check: string; total: number; ids: (number | string)[]; detail: string | null }[]
}

/** Why a request failed. 'network' and 'timeout' mean the outcome is unknown:
 * the server may or may not have done the work. */
export type FailureKind = 'network' | 'timeout' | 'http'

export class ApiError extends Error {
  readonly kind: FailureKind
  readonly status: number | null
  readonly body: unknown
  readonly retryAfterSeconds: number | null

  constructor(kind: FailureKind, message: string, status: number | null = null,
    body: unknown = null, retryAfterSeconds: number | null = null) {
    super(message)
    this.name = 'ApiError'
    this.kind = kind
    this.status = status
    this.body = body
    this.retryAfterSeconds = retryAfterSeconds
  }

  /** The text of FastAPI's {"detail": "..."} body, if it is a string. */
  get detail(): string | null {
    const detail = (this.body as { detail?: unknown } | null)?.detail
    return typeof detail === 'string' ? detail : null
  }
}

export interface Exchange<T> {
  method: string
  path: string
  idempotencyKey: string | null
  requestBody: unknown
  status: number
  responseBody: T
  responseText: string
}

interface RequestOptions {
  method?: 'GET' | 'POST'
  body?: unknown
  idempotencyKey?: string
  signal?: AbortSignal
}

function parseRetryAfter(value: string | null): number | null {
  if (value === null || !/^\d+$/.test(value.trim())) return null
  return Math.min(Number.parseInt(value, 10), 60)
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<Exchange<T>> {
  const method = options.method ?? 'GET'
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (options.body !== undefined) headers['Content-Type'] = 'application/json'
  if (options.idempotencyKey) headers['Idempotency-Key'] = options.idempotencyKey

  const controller = new AbortController()
  let timedOut = false
  const timer = setTimeout(() => {
    timedOut = true
    controller.abort()
  }, REQUEST_TIMEOUT_MS)
  const onOuterAbort = () => controller.abort()
  options.signal?.addEventListener('abort', onOuterAbort)

  let response: Response
  let text: string
  try {
    response = await fetch(`${BASE_URL}${path}`, {
      method,
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: controller.signal,
    })
    text = await response.text()
  } catch (error) {
    if (timedOut) {
      throw new ApiError('timeout', `No reply within ${REQUEST_TIMEOUT_MS / 1000} seconds`)
    }
    if (options.signal?.aborted) throw error
    throw new ApiError('network', 'Could not reach the server')
  } finally {
    clearTimeout(timer)
    options.signal?.removeEventListener('abort', onOuterAbort)
  }

  let body: unknown = null
  try {
    body = text ? JSON.parse(text) : null
  } catch {
    body = text
  }
  if (!response.ok) {
    throw new ApiError('http', `HTTP ${response.status}`, response.status, body,
      parseRetryAfter(response.headers.get('Retry-After')))
  }
  return {
    method,
    path,
    idempotencyKey: options.idempotencyKey ?? null,
    requestBody: options.body ?? null,
    status: response.status,
    responseBody: body as T,
    responseText: text,
  }
}

async function data<T>(promise: Promise<Exchange<T>>): Promise<T> {
  return (await promise).responseBody
}

export const api = {
  listAccounts: (limit: number, afterId?: number | null, signal?: AbortSignal) => {
    const params = new URLSearchParams({ limit: String(limit) })
    if (afterId) params.set('after_id', String(afterId))
    return data(request<AccountPage>(`/accounts?${params}`, { signal }))
  },
  getAccount: (id: number, signal?: AbortSignal) =>
    data(request<Account>(`/accounts/${id}`, { signal })),
  createAccount: (name: string) =>
    data(request<Account>('/accounts', { method: 'POST', body: { name } })),
  getStatement: (id: number, afterId?: number | null, limit = 25, signal?: AbortSignal) => {
    const params = new URLSearchParams({ limit: String(limit) })
    if (afterId) params.set('after_id', String(afterId))
    return data(request<Statement>(`/accounts/${id}/statement?${params}`, { signal }))
  },
  reconcile: () => data(request<Reconciliation>('/reconciliation')),
}

export interface PaymentRequest {
  kind: 'deposit' | 'transfer'
  accountId: number // the wallet for a deposit, the sender for a transfer
  toAccountId?: number
  amountPaise: number
}

/** Send a deposit or transfer with the given Idempotency-Key. */
export function sendPayment(payment: PaymentRequest, key: string): Promise<Exchange<Transfer>> {
  if (payment.kind === 'deposit') {
    return request<Transfer>(`/accounts/${payment.accountId}/deposits`, {
      method: 'POST',
      body: { amount_paise: payment.amountPaise },
      idempotencyKey: key,
    })
  }
  return request<Transfer>('/transfers', {
    method: 'POST',
    body: {
      from_account_id: payment.accountId,
      to_account_id: payment.toAccountId,
      amount_paise: payment.amountPaise,
    },
    idempotencyKey: key,
  })
}
