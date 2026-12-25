import { Link } from 'react-router'
import { Compass } from 'lucide-react'
import { StatePanel } from '../components/ui'

export function NotFoundPage() {
  return (
    <StatePanel
      icon={<Compass className="size-6" />}
      title="Nothing on this page"
      action={
        <Link to="/" className="inline-flex h-10 items-center rounded-xl bg-gold px-4 text-sm font-semibold text-on-gold">
          Back to wallets
        </Link>
      }
    >
      The address does not match any page in the console.
    </StatePanel>
  )
}
