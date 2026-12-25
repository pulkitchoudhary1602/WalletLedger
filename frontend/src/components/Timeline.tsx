import { motion } from 'motion/react'
import { ArrowDownLeft, ArrowUpRight, Landmark } from 'lucide-react'
import type { StatementEntry } from '../lib/api'
import type { Counterparty } from '../lib/counterparty'
import { Money, idLabel } from './ui'

const dayFormat = new Intl.DateTimeFormat('en-IN', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' })
const timeFormat = new Intl.DateTimeFormat('en-IN', { hour: '2-digit', minute: '2-digit', second: '2-digit' })

function counterpartyLabel(entry: StatementEntry, who: Counterparty | undefined) {
  if (!who) return { title: entry.direction === 'credit' ? 'Received' : 'Sent', sub: idLabel(entry.counterparty_account_id) }
  if (who.kind === 'external') return { title: 'External deposit', sub: 'From outside the system' }
  return { title: `${entry.direction === 'credit' ? 'From' : 'To'} ${who.name}`, sub: idLabel(who.id) }
}

/** Statement entries grouped by day. Credits and debits differ in colour, icon,
 * sign and words, so colour is never the only signal. */
export function Timeline({ entries, counterparties }: { entries: StatementEntry[]; counterparties: Map<number, Counterparty> }) {
  const groups: { day: string; entries: StatementEntry[] }[] = []
  for (const entry of entries) {
    const day = dayFormat.format(new Date(entry.created_at))
    const group = groups[groups.length - 1]
    if (group && group.day === day) group.entries.push(entry)
    else groups.push({ day, entries: [entry] })
  }

  return (
    <div className="space-y-8">
      {groups.map((group) => (
        <section key={`${group.day}-${group.entries[0].id}`} aria-label={group.day}>
          <h3 className="eyebrow mb-3 pl-1">{group.day}</h3>
          <ol className="relative">
            {group.entries.map((entry) => {
              const credit = entry.direction === 'credit'
              const who = counterparties.get(entry.counterparty_account_id)
              const label = counterpartyLabel(entry, who)
              const external = who?.kind === 'external'
              const Icon = external ? Landmark : credit ? ArrowDownLeft : ArrowUpRight
              return (
                <motion.li
                  key={entry.id}
                  layout="position"
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.3, ease: [0.22, 1, 0.36, 1] }}
                  className="group relative flex items-center gap-4 rounded-2xl px-1 py-3 sm:px-3"
                >
                  {/* the connecting line */}
                  <span className="absolute top-0 bottom-0 left-[calc(1.25rem+3px)] w-px bg-line group-first:top-1/2 group-last:bottom-1/2 sm:left-[calc(1.25rem+11px)]" aria-hidden />
                  <span
                    className={`relative grid size-10 shrink-0 place-items-center rounded-full border ${
                      credit ? 'border-credit/30 bg-credit-soft text-credit' : 'border-debit/30 bg-debit-soft text-debit'
                    }`}
                    aria-hidden
                  >
                    <Icon className="size-[18px]" />
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-semibold">{label.title}</p>
                    <p className="mt-0.5 truncate text-xs text-faint">
                      <span className="sr-only">{credit ? 'Credit. ' : 'Debit. '}</span>
                      <time dateTime={entry.created_at}>{timeFormat.format(new Date(entry.created_at))}</time>
                      <span aria-hidden> · </span>
                      <span>{label.sub}</span>
                      <span className="hidden sm:inline">
                        <span aria-hidden> · </span>
                        <span className="figures">transfer #{entry.transfer_id}</span>
                      </span>
                    </p>
                  </div>
                  <div className="shrink-0 text-right">
                    <Money paise={entry.amount_paise} sign={credit ? '+' : '-'} className={`text-[15px] font-medium ${credit ? 'text-credit' : 'text-debit'}`} />
                    <p className="mt-0.5 text-xs text-faint">
                      <span className="hidden sm:inline">Balance </span>
                      <Money paise={entry.balance_after_paise} />
                    </p>
                  </div>
                </motion.li>
              )
            })}
          </ol>
        </section>
      ))}
    </div>
  )
}

export function TimelineSkeleton() {
  return (
    <div className="space-y-2" aria-hidden>
      {Array.from({ length: 4 }, (_, i) => (
        <div key={i} className="flex items-center gap-4 px-3 py-3">
          <div className="skeleton size-10 rounded-full" />
          <div className="flex-1 space-y-2">
            <div className="skeleton h-3.5 w-40" />
            <div className="skeleton h-3 w-56 max-w-full" />
          </div>
          <div className="space-y-2">
            <div className="skeleton ml-auto h-3.5 w-20" />
            <div className="skeleton h-3 w-24" />
          </div>
        </div>
      ))}
    </div>
  )
}
