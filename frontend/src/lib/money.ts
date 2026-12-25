// Money is integer paise everywhere, exactly like the API. Nothing in this file
// uses floating-point arithmetic on amounts: formatting and parsing work on the
// digits as strings.

export const MIN_AMOUNT_PAISE = 1
export const MAX_AMOUNT_PAISE = 1_000_000_000 // the API's per-payment limit

/** Group the digits of a non-negative integer string the Indian way:
 * the last three digits, then pairs. "1234567" -> "12,34,567". */
export function groupIndian(digits: string): string {
  if (digits.length <= 3) return digits
  const last3 = digits.slice(-3)
  let rest = digits.slice(0, -3)
  const pairs: string[] = []
  while (rest.length > 2) {
    pairs.unshift(rest.slice(-2))
    rest = rest.slice(0, -2)
  }
  if (rest) pairs.unshift(rest)
  return `${pairs.join(',')},${last3}`
}

export interface RupeeParts {
  sign: '' | '-'
  rupees: string // grouped, e.g. "1,23,456"
  paise: string // always two digits, e.g. "50"
}

/** Split integer paise into sign, grouped rupees and two paise digits. */
export function rupeeParts(paise: number): RupeeParts {
  if (!Number.isSafeInteger(paise)) {
    throw new RangeError(`Amount is not a safe integer number of paise: ${paise}`)
  }
  const sign = paise < 0 ? '-' : ''
  const digits = String(Math.abs(paise)).padStart(3, '0')
  return {
    sign,
    rupees: groupIndian(digits.slice(0, -2).replace(/^0+(?=\d)/, '')),
    paise: digits.slice(-2),
  }
}

/** 12345650 -> "₹1,23,456.50"; -500 -> "-₹5.00". */
export function formatPaise(paise: number, { symbol = true } = {}): string {
  const { sign, rupees, paise: p } = rupeeParts(paise)
  return `${sign}${symbol ? '₹' : ''}${rupees}.${p}`
}

export type ParseResult = { ok: true; paise: number } | { ok: false; error: string }

const AMOUNT_PATTERN = /^(\d+)(?:\.(\d{0,2}))?$/

/** Parse what a person typed, such as "100.25", into integer paise. Accepts
 * digits with an optional dot and at most two decimals (and an optional leading
 * rupee sign). Everything else is rejected with a message, never guessed at. */
export function parseRupees(input: string): ParseResult {
  const text = input.trim().replace(/^₹\s*/, '')
  if (text === '') return { ok: false, error: 'Enter an amount.' }
  const match = AMOUNT_PATTERN.exec(text)
  if (!match) {
    if (/^-/.test(text)) return { ok: false, error: 'The amount must be positive.' }
    if (text.includes(',')) {
      return { ok: false, error: 'Leave out the commas: type 1000, not 1,000.' }
    }
    if (/^\.\d+$/.test(text)) return { ok: false, error: `Add a leading zero: 0${text}.` }
    if (/^\d*\.\d{3,}$/.test(text)) {
      return { ok: false, error: 'Use at most two decimals: 1 rupee = 100 paise.' }
    }
    return { ok: false, error: 'Use digits only, like 250 or 99.50.' }
  }
  const rupees = match[1].replace(/^0+(?=\d)/, '')
  const fraction = (match[2] ?? '').padEnd(2, '0')
  const digits = (rupees + fraction).replace(/^0+(?=\d)/, '')
  // Compare lengths and strings before converting, so huge inputs never become
  // imprecise numbers.
  const max = String(MAX_AMOUNT_PAISE)
  if (digits.length > max.length || (digits.length === max.length && digits > max)) {
    return { ok: false, error: `The most you can move at once is ${formatPaise(MAX_AMOUNT_PAISE)}.` }
  }
  const paise = Number.parseInt(digits, 10)
  if (paise < MIN_AMOUNT_PAISE) {
    return { ok: false, error: 'The amount must be at least ₹0.01 (1 paisa).' }
  }
  return { ok: true, paise }
}
