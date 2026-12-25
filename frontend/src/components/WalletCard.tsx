import { Link } from 'react-router'
import { motion, useReducedMotion } from 'motion/react'
import { ArrowUpRight } from 'lucide-react'
import type { Account } from '../lib/api'
import { Money, idLabel } from './ui'

const TILES = [
  ['var(--tile-a1)', 'var(--tile-a2)'],
  ['var(--tile-b1)', 'var(--tile-b2)'],
  ['var(--tile-c1)', 'var(--tile-c2)'],
] as const

/** Fine engraved lines, like the guilloche on a banknote, drawn at low contrast. */
function Engraving() {
  const rings = Array.from({ length: 14 }, (_, i) => i)
  return (
    <svg className="pointer-events-none absolute -right-24 -bottom-28 size-[340px] opacity-[0.16]" viewBox="0 0 200 200" aria-hidden>
      {rings.map((i) => (
        <ellipse
          key={i}
          cx="100"
          cy="100"
          rx={30 + i * 5}
          ry={22 + i * 4.2}
          transform={`rotate(${i * 7} 100 100)`}
          fill="none"
          stroke="var(--gold)"
          strokeWidth="0.45"
        />
      ))}
    </svg>
  )
}

export function WalletTile({ account }: { account: Account }) {
  const reduce = useReducedMotion()
  const [from, to] = TILES[account.id % TILES.length]
  return (
    <motion.div whileHover={reduce ? undefined : { y: -4 }} transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }} className="h-full">
      <Link
        to={`/wallets/${account.id}`}
        className="group relative flex aspect-[1.75/1] min-h-[188px] flex-col justify-between overflow-hidden rounded-[22px] border border-white/[0.07] p-6 text-tile-text shadow-card transition-shadow duration-200 hover:shadow-lift focus-visible:rounded-[22px]"
        style={{ background: `radial-gradient(120% 140% at 0% 0%, ${from}, ${to} 70%)` }}
        aria-label={`${account.name}, wallet ${idLabel(account.id)}, balance`}
      >
        <Engraving />
        {/* Grain and a soft top sheen give the tile a printed, physical feel. */}
        <div className="pointer-events-none absolute inset-0 bg-[linear-gradient(180deg,rgb(255_255_255/0.06),transparent_38%)]" aria-hidden />
        <div className="relative flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-[11px] font-semibold tracking-[0.16em] text-tile-muted uppercase">Wallet</p>
            <p className="mt-1.5 truncate text-lg font-semibold tracking-[-0.015em]">{account.name}</p>
          </div>
          <span className="figures rounded-full border border-white/10 bg-black/15 px-2.5 py-1 text-[12px] text-tile-muted">
            {idLabel(account.id)}
          </span>
        </div>
        <div className="relative flex items-end justify-between gap-3">
          <div className="min-w-0">
            <p className="text-[11px] font-semibold tracking-[0.16em] text-tile-muted uppercase">Balance</p>
            <Money paise={account.balance_paise} className="mt-1 block truncate text-[26px] leading-tight font-medium tracking-[-0.03em]" />
          </div>
          <ArrowUpRight
            className="size-5 shrink-0 text-tile-muted transition-transform duration-200 group-hover:translate-x-0.5 group-hover:-translate-y-0.5"
            aria-hidden
          />
        </div>
      </Link>
    </motion.div>
  )
}

export function WalletTileSkeleton() {
  return (
    <div className="surface flex aspect-[1.75/1] min-h-[188px] flex-col justify-between rounded-[22px] p-6" aria-hidden>
      <div className="flex justify-between">
        <div className="space-y-2.5">
          <div className="skeleton h-3 w-14" />
          <div className="skeleton h-5 w-36" />
        </div>
        <div className="skeleton h-6 w-14 rounded-full" />
      </div>
      <div className="space-y-2.5">
        <div className="skeleton h-3 w-16" />
        <div className="skeleton h-7 w-44" />
      </div>
    </div>
  )
}
