import { api } from './api'

// The statement gives only the other account's id. To tell a wallet from one of
// the ten external system accounts, ask GET /accounts (which lists user accounts
// only) for the first user account at or after that id: if it is that id, it is
// a wallet; otherwise it is a system account, so the entry is a deposit.

export type Counterparty = { kind: 'wallet'; id: number; name: string } | { kind: 'external'; id: number }

const cache = new Map<number, Promise<Counterparty>>()

export function lookupCounterparty(id: number): Promise<Counterparty> {
  let found = cache.get(id)
  if (!found) {
    found = api.listAccounts(1, id > 1 ? id - 1 : null).then((page): Counterparty => {
      const first = page.accounts[0]
      return first && first.id === id ? { kind: 'wallet', id, name: first.name } : { kind: 'external', id }
    })
    found.catch(() => cache.delete(id)) // try again next time
    cache.set(id, found)
  }
  return found
}
