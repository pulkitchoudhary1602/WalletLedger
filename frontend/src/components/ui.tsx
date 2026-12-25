import { forwardRef, useId, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode } from 'react'
import { AlertTriangle, Loader2 } from 'lucide-react'
import { rupeeParts } from '../lib/money'

type Variant = 'primary' | 'secondary' | 'ghost'
type Size = 'sm' | 'md' | 'lg'

const variants: Record<Variant, string> = {
  primary:
    'bg-gold text-on-gold shadow-[0_1px_0_rgb(255_255_255/0.25)_inset,0_8px_20px_-10px_var(--gold)] hover:bg-gold-strong',
  secondary: 'bg-ink-3 text-text border border-line-strong hover:bg-ink-4',
  ghost: 'text-muted hover:text-text hover:bg-ink-3',
}
const sizes: Record<Size, string> = {
  sm: 'h-8 px-3 text-[13px] gap-1.5 rounded-[10px]',
  md: 'h-10 px-4 text-sm gap-2 rounded-xl',
  lg: 'h-12 px-5 text-[15px] gap-2 rounded-[14px]',
}

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant
  size?: Size
  busy?: boolean
  icon?: ReactNode
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = 'secondary', size = 'md', busy = false, icon, className = '', children, disabled, ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      className={`inline-flex shrink-0 items-center justify-center font-semibold tracking-[-0.005em] whitespace-nowrap transition-[background-color,color,transform,box-shadow] duration-150 active:translate-y-px disabled:cursor-not-allowed disabled:opacity-55 ${variants[variant]} ${sizes[size]} ${className}`}
      {...rest}
    >
      {busy ? <Loader2 className="size-4 animate-spin" aria-hidden /> : icon}
      {children}
    </button>
  )
})

interface FieldProps extends InputHTMLAttributes<HTMLInputElement> {
  label: string
  hint?: ReactNode
  error?: string | null
  adornment?: ReactNode
  mono?: boolean
}

export const Field = forwardRef<HTMLInputElement, FieldProps>(function Field(
  { label, hint, error, adornment, mono, className = '', id, ...rest },
  ref,
) {
  const autoId = useId()
  const inputId = id ?? autoId
  const hintId = `${inputId}-hint`
  const errorId = `${inputId}-error`
  const describedBy = [hint ? hintId : null, error ? errorId : null].filter(Boolean).join(' ') || undefined
  return (
    <div className={className}>
      <label htmlFor={inputId} className="mb-2 block text-[13px] font-semibold text-muted">
        {label}
      </label>
      <div
        className={`flex h-12 items-center gap-2 rounded-[14px] border bg-ink-0 px-4 transition-colors focus-within:border-gold ${
          error ? 'border-debit' : 'border-line-strong'
        }`}
      >
        {adornment && <span className="figures text-faint" aria-hidden>{adornment}</span>}
        <input
          ref={ref}
          id={inputId}
          aria-invalid={error ? true : undefined}
          aria-describedby={describedBy}
          className={`w-full min-w-0 bg-transparent text-[15px] text-text placeholder:text-faint focus-visible:outline-none ${mono ? 'figures' : ''}`}
          {...rest}
        />
      </div>
      {hint && !error && (
        <p id={hintId} className="mt-2 text-xs text-faint">
          {hint}
        </p>
      )}
      {error && (
        <p id={errorId} className="mt-2 flex items-start gap-1.5 text-xs font-medium text-debit">
          <AlertTriangle className="mt-px size-3.5 shrink-0" aria-hidden />
          {error}
        </p>
      )}
    </div>
  )
})

/** An amount in rupees from integer paise. The paise part is set smaller. */
export function Money({
  paise,
  sign,
  className = '',
  paiseClassName = 'opacity-60',
}: {
  paise: number
  /** Show "+" or "−" explicitly, for statement lines. */
  sign?: '+' | '-'
  className?: string
  paiseClassName?: string
}) {
  const parts = rupeeParts(paise)
  const shownSign = sign === '+' ? '+' : sign === '-' || parts.sign ? '−' : ''
  return (
    <span className={`figures whitespace-nowrap ${className}`}>
      {shownSign}
      <span className="mr-[0.08em] opacity-70">₹</span>
      {parts.rupees.split(',').map((group, i) => (
        <span key={i}>
          {i > 0 && <span className="-mx-[0.18em]">,</span>}
          {group}
        </span>
      ))}
      <span className={paiseClassName}>.{parts.paise}</span>
    </span>
  )
}

export function Skeleton({ className = '' }: { className?: string }) {
  return <div className={`skeleton ${className}`} aria-hidden />
}

export function StatePanel({
  icon,
  title,
  children,
  action,
  tone = 'neutral',
}: {
  icon: ReactNode
  title: string
  children?: ReactNode
  action?: ReactNode
  tone?: 'neutral' | 'error'
}) {
  return (
    <div className="surface relative flex flex-col items-center overflow-hidden px-6 py-14 text-center sm:px-10">
      <div
        className={`mb-6 grid size-14 place-items-center rounded-2xl border ${
          tone === 'error' ? 'border-debit/30 bg-debit-soft text-debit' : 'border-line-strong bg-gold-soft text-gold'
        }`}
        aria-hidden
      >
        {icon}
      </div>
      <h2 className="text-lg font-semibold tracking-[-0.01em]">{title}</h2>
      {children && <div className="mt-2 max-w-md text-sm leading-6 text-muted">{children}</div>}
      {action && <div className="mt-8">{action}</div>}
    </div>
  )
}

export function PageHeader({ eyebrow, title, children, actions }: {
  eyebrow?: string
  title: string
  children?: ReactNode
  actions?: ReactNode
}) {
  return (
    <header className="mb-8 flex flex-col gap-6 sm:mb-10 md:flex-row md:items-end md:justify-between">
      <div className="min-w-0">
        {eyebrow && <p className="eyebrow mb-3">{eyebrow}</p>}
        <h1 className="text-[28px] leading-tight font-semibold tracking-[-0.025em] sm:text-[34px]">{title}</h1>
        {children && <div className="mt-3 max-w-xl text-[15px] leading-6 text-muted">{children}</div>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-3">{actions}</div>}
    </header>
  )
}

export function idLabel(id: number): string {
  return `#${String(id).padStart(4, '0')}`
}
