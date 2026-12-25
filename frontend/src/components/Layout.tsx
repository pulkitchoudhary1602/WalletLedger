import { NavLink, Outlet, useLocation } from 'react-router'
import { AnimatePresence, motion, useReducedMotion } from 'motion/react'
import { Moon, ShieldCheck, Sun, WalletCards } from 'lucide-react'
import { useTheme } from '../lib/theme'

export function Wordmark({ className = '' }: { className?: string }) {
  return (
    <span className={`inline-flex items-center gap-2.5 ${className}`}>
      <svg viewBox="0 0 24 24" className="size-6" aria-hidden>
        <rect x="0.5" y="0.5" width="23" height="23" rx="7" fill="none" stroke="var(--gold)" strokeOpacity="0.55" />
        <path d="M7 8.5h10M7 12h10M7 15.5h6" stroke="var(--gold)" strokeWidth="1.6" strokeLinecap="round" />
      </svg>
      <span className="text-[17px] font-semibold tracking-[-0.03em]">
        Wallet<span className="text-gold">Ledger</span>
      </span>
    </span>
  )
}

function ThemeToggle({ compact = false }: { compact?: boolean }) {
  const [theme, toggle] = useTheme()
  const next = theme === 'dark' ? 'light' : 'dark'
  return (
    <button
      type="button"
      onClick={toggle}
      aria-label={`Switch to ${next} theme`}
      title={`Switch to ${next} theme`}
      className={`inline-flex items-center gap-2.5 rounded-xl text-sm font-medium text-muted transition-colors hover:bg-ink-3 hover:text-text ${
        compact ? 'size-10 justify-center' : 'h-10 w-full px-3'
      }`}
    >
      {theme === 'dark' ? <Sun className="size-[18px]" aria-hidden /> : <Moon className="size-[18px]" aria-hidden />}
      {!compact && <span>{theme === 'dark' ? 'Light theme' : 'Dark theme'}</span>}
    </button>
  )
}

const NAV = [
  { to: '/', label: 'Wallets', icon: WalletCards, end: false },
  { to: '/audit', label: 'Audit', icon: ShieldCheck, end: true },
]

function isWalletsActive(pathname: string) {
  return pathname === '/' || pathname.startsWith('/wallets')
}

export function Layout() {
  const location = useLocation()
  const reduce = useReducedMotion()
  const section = location.pathname.startsWith('/audit') ? 'audit' : location.pathname

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[248px_1fr]">
      <a href="#main" className="sr-only-focusable fixed top-3 left-3 z-[80] rounded-lg bg-gold px-4 py-2 text-sm font-semibold text-on-gold">
        Skip to content
      </a>

      {/* Desktop sidebar */}
      <aside className="sticky top-0 hidden h-dvh flex-col border-r border-line px-5 py-8 lg:flex">
        <NavLink to="/" className="mb-12 px-3" aria-label="WalletLedger, home">
          <Wordmark />
        </NavLink>
        <nav aria-label="Main" className="flex flex-col gap-1">
          {NAV.map(({ to, label, icon: Icon }) => {
            const active = to === '/' ? isWalletsActive(location.pathname) : location.pathname.startsWith(to)
            return (
              <NavLink
                key={to}
                to={to}
                aria-current={active ? 'page' : undefined}
                className={`relative flex h-11 items-center gap-3 rounded-xl px-3 text-sm font-semibold transition-colors ${
                  active ? 'bg-ink-3 text-text' : 'text-muted hover:bg-ink-2 hover:text-text'
                }`}
              >
                {active && <span className="absolute top-1/2 -left-5 h-5 w-[3px] -translate-y-1/2 rounded-r-full bg-gold" aria-hidden />}
                <Icon className={`size-[18px] ${active ? 'text-gold' : ''}`} aria-hidden />
                {label}
              </NavLink>
            )
          })}
        </nav>
        <div className="mt-auto space-y-6">
          <ThemeToggle />
          <p className="px-3 text-xs leading-5 text-faint">
            A demo console with play money. There is no sign-in: anyone using this server can see and move every wallet.
          </p>
        </div>
      </aside>

      {/* Mobile top bar */}
      <header className="sticky top-0 z-40 flex h-16 items-center justify-between border-b border-line bg-[var(--glass)] px-4 backdrop-blur-xl lg:hidden">
        <NavLink to="/" aria-label="WalletLedger, home">
          <Wordmark />
        </NavLink>
        <ThemeToggle compact />
      </header>

      <div className="flex min-w-0 flex-col">
        <main id="main" tabIndex={-1} className="mx-auto w-full max-w-[1180px] flex-1 px-4 pt-8 pb-32 sm:px-8 lg:px-12 lg:pt-14 lg:pb-16">
          <AnimatePresence mode="wait" initial={false}>
            <motion.div
              key={section}
              initial={reduce ? { opacity: 0 } : { opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              exit={reduce ? { opacity: 0 } : { opacity: 0, y: -6 }}
              transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
            >
              <Outlet />
            </motion.div>
          </AnimatePresence>
        </main>
        <footer className="mx-auto w-full max-w-[1180px] px-4 pb-28 sm:px-8 lg:px-12 lg:pb-10">
          <div className="flex flex-col gap-2 border-t border-line pt-6 text-xs text-faint sm:flex-row sm:items-center sm:justify-between">
            <p>WalletLedger is a demo. All money here is play money, stored as whole paise.</p>
            <p>Double-entry ledger · idempotent payments · on-demand audit</p>
          </div>
        </footer>
      </div>

      {/* Mobile bottom bar */}
      <nav
        aria-label="Main"
        className="fixed inset-x-0 bottom-0 z-40 grid grid-cols-2 border-t border-line bg-[var(--glass)] px-4 pt-2 pb-[max(8px,env(safe-area-inset-bottom))] backdrop-blur-xl lg:hidden"
      >
        {NAV.map(({ to, label, icon: Icon }) => {
          const active = to === '/' ? isWalletsActive(location.pathname) : location.pathname.startsWith(to)
          return (
            <NavLink
              key={to}
              to={to}
              aria-current={active ? 'page' : undefined}
              className={`flex h-14 flex-col items-center justify-center gap-1 rounded-xl text-[11px] font-semibold tracking-wide ${
                active ? 'text-gold' : 'text-muted'
              }`}
            >
              <Icon className="size-5" aria-hidden />
              {label}
            </NavLink>
          )
        })}
      </nav>
    </div>
  )
}
