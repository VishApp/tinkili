import { useEffect, useRef, useState } from 'react'
import { request, CounterError, message } from '../shared/api'
import { payTest } from './checkout'
import type { Line, Goods } from '../shared/model'

export type OrderStatus =
  | 'requested'
  | 'accepted'
  | 'paid'
  | 'packing'
  | 'ready'
  | 'completed'
  | 'declined'
  | 'cancelled'
  | 'expired'
export type Step =
  | 'accept'
  | 'decline'
  | 'cancel'
  | 'pay'
  | 'refund'
  | 'release'
  | 'checkout'
  | 'reconcile'
  | 'pack'
  | 'ready'
  | 'complete'
export type OrderLine = Line & { name: string; unit: string; price: number }
export type Quote = { revision: number; items: OrderLine[]; total: number }
export type Order = {
  id: string
  customer: string
  status: OrderStatus
  items: OrderLine[]
  total: number
  createdAt: string
  expiresAt: string | null
  pin?: string
  attemptsLeft: number
  lockUntil?: string | null
  paymentId?: string
  paymentPending?: boolean
  attemptFailed?: boolean
  refundStatus?: 'requested' | 'pending' | 'processed' | 'failed' | 'simulated'
  extraRefunds?: ('requested' | 'pending' | 'processed' | 'failed')[]
  canResume?: boolean
}
export type Board = {
  revision: number
  store: string
  storeKey: string
  storeName?: string | null
  customer: string
  products: Goods[]
  orders: Order[]
  sessionId: string
  checkoutEnabled: boolean
  canSimulate: boolean
}
export const statuses: Record<OrderStatus, string> = {
  requested: 'Order requested',
  accepted: 'Payment due',
  paid: 'Paid',
  packing: 'Packing',
  ready: 'Ready for pickup',
  completed: 'Picked up',
  cancelled: 'Cancelled',
  declined: 'Declined',
  expired: 'Expired',
}
export const terminal = (order: Order) =>
  ['cancelled', 'declined', 'expired', 'completed'].includes(order.status)
export const time = (stamp: string) =>
  new Date(stamp).toLocaleTimeString('en-IN', {
    hour: 'numeric',
    minute: '2-digit',
    timeZone: 'Asia/Kolkata',
  })
export const shortCode = (order: Order) => '#' + order.id.slice(-6).toUpperCase()
export const readBoard = (view: 'shopper' | 'merchant', signal?: AbortSignal) =>
  request<Board>('orders?view=' + view, undefined, signal)

export function useOrders(
  view: 'shopper' | 'merchant',
  polling: boolean,
  onChange?: (board: Board) => void,
  enabled = true,
  interval = 6000,
) {
  const [board, set] = useState<Board>()
  const [busy, spin] = useState(false)
  const [error, fail] = useState('')
  const [reload, changed] = useState(0)
  const step = useRef(0)
  const locking = useRef(false)
  const accept = useRef(onChange)
  accept.current = onChange
  function apply(board: Board) {
    set(board)
    accept.current?.(board)
  }
  const sync = () => changed((i) => i + 1)
  const watch =
    polling &&
    (view === 'merchant' ||
      Boolean(
        board?.orders.some(
          (o) =>
            !terminal(o) ||
            o.refundStatus === 'pending' ||
            o.refundStatus === 'requested' ||
            Boolean(o.extraRefunds?.some((s) => s === 'pending' || s === 'requested')),
        ),
      ))
  useEffect(() => {
    if (!enabled) return
    let cancelled = false
    let waiting = false
    const load = async () => {
      if (cancelled || waiting || document.hidden || locking.current) return
      waiting = true
      const token = step.current
      try {
        const result = await readBoard(view)
        if (!cancelled && token === step.current) apply(result)
      } catch (error) {
        if (!cancelled && token === step.current) {
          if (error instanceof CounterError && [401, 403].includes(error.status)) set(undefined)
          fail(message(error))
        }
      } finally {
        waiting = false
      }
    }
    void load()
    const timer = watch ? window.setInterval(load, interval) : undefined
    window.addEventListener('focus', load)
    document.addEventListener('visibilitychange', load)
    return () => {
      cancelled = true
      clearInterval(timer)
      window.removeEventListener('focus', load)
      document.removeEventListener('visibilitychange', load)
    }
  }, [view, watch, reload, enabled, interval])
  async function task<T>(work: () => Promise<T>) {
    if (locking.current) return
    locking.current = true
    step.current++
    spin(true)
    fail('')
    try {
      return await work()
    } catch (error) {
      fail(message(error))
      if (error instanceof CounterError && [401, 403].includes(error.status)) set(undefined)
      if (error instanceof CounterError && [409, 422].includes(error.status)) sync()
    } finally {
      locking.current = false
      spin(false)
    }
  }
  async function preview<T>(path: 'basket' | 'orders/quote', body: object, signal?: AbortSignal) {
    if (!board) throw new Error('Open the shop again.')
    const read = (revision: number) => request<T>(path, { revision, ...body }, signal)
    try {
      return await read(board.revision)
    } catch (error) {
      if (!(error instanceof CounterError && error.refreshCatalogue)) throw error
      const current = await readBoard('shopper', signal)
      if (current.sessionId !== board.sessionId) throw new Error('Reopen your basket.')
      apply(current)
      return read(current.revision)
    }
  }
  function quote(items: Line[]) {
    return task(() => preview<Quote>('orders/quote', { items }))
  }
  function list(text: string, lang: string, signal?: AbortSignal) {
    return preview<{ items: Line[]; wording?: string }>('basket', { text, lang }, signal)
  }
  async function submit(
    action: Step | 'order',
    order?: Order,
    params?: { pin?: string; quote?: Quote; wording?: string; pickupName?: string },
  ) {
    if (!board) return
    const path = 'orders' + (order ? '/' + encodeURIComponent(order.id) + '/' + action : '')
    const items = params?.quote?.items.map(({ item, qty }) => ({ item, qty }))
    const fingerprint = JSON.stringify([path, items, params?.pickupName])
    const key = 'tinkili-order-' + board.sessionId
    const transaction = {
      revision: params?.quote?.revision ?? board.revision,
      requestId: crypto.randomUUID(),
    }
    try {
      const prior = JSON.parse(sessionStorage.getItem(key) || 'null')
      if (prior?.fingerprint === fingerprint) Object.assign(transaction, prior.transaction)
      sessionStorage.setItem(key, JSON.stringify({ fingerprint, transaction }))
    } catch {}
    function clear() {
      try {
        sessionStorage.removeItem(key)
      } catch {}
    }
    return task(async () => {
      try {
        let value: Board
        if (action === 'reconcile' && order) {
          value = await request<Board>(path + '?view=' + view, transaction)
        } else if (action === 'checkout' && order) {
          await payTest(order.id, transaction.revision, transaction.requestId)
          value = await readBoard(view)
        } else {
          value = await request<Board>(path, {
            ...transaction,
            items,
            pin: params?.pin,
            wording: params?.wording,
            pickupName: params?.pickupName,
          })
        }
        clear()
        apply(value)
        return value
      } catch (error) {
        if (['checkout', 'refund', 'release', 'cancel'].includes(action)) sync()
        if (error instanceof CounterError && error.status >= 400 && error.status < 500) clear()
        throw error
      }
    })
  }
  return {
    board,
    busy,
    error,
    sync: () => {
      fail('')
      sync()
    },
    submit,
    quote,
    list,
    clearError: () => fail(''),
  }
}
export type OrderControl = ReturnType<typeof useOrders>
