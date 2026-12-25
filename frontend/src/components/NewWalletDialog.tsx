import { useState, type FormEvent } from 'react'
import { api, type Account } from '../lib/api'
import { explain } from '../lib/errors'
import { Dialog } from './Dialog'
import { Button, Field } from './ui'

export function NewWalletDialog({ open, onClose, onCreated }: {
  open: boolean
  onClose: () => void
  onCreated: (account: Account) => void
}) {
  const [name, setName] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const close = () => {
    if (busy) return
    setName('')
    setError(null)
    onClose()
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    const trimmed = name.trim()
    if (!trimmed) return setError('Give the wallet a name.')
    if (trimmed.length > 100) return setError('Use at most 100 characters.')
    setBusy(true)
    setError(null)
    try {
      const account = await api.createAccount(trimmed)
      setName('')
      onCreated(account)
    } catch (e) {
      setError(explain(e).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog open={open} onClose={close} title="New wallet" description="A wallet starts at ₹0.00. Add money with a deposit from its page.">
      <form onSubmit={submit} noValidate className="space-y-6">
        <Field
          label="Wallet name"
          value={name}
          onChange={(e) => {
            setName(e.target.value)
            setError(null)
          }}
          placeholder="For example, Asha's savings"
          maxLength={100}
          autoComplete="off"
          error={error}
          hint="Names do not need to be unique. Each wallet gets its own number."
          data-autofocus
        />
        <div className="flex flex-col-reverse gap-3 sm:flex-row sm:justify-end">
          <Button type="button" variant="ghost" onClick={close}>Cancel</Button>
          <Button type="submit" variant="primary" busy={busy}>Create wallet</Button>
        </div>
      </form>
    </Dialog>
  )
}
