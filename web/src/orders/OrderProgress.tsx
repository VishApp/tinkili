import { useId, useState } from 'react'
import { Icon } from '../shared/Art'
import { ProductPhoto } from '../shared/ProductPhoto'
import { useWords } from '../shared/ui'
import { money } from '../shared/model'
import {
  type Order,
  type Step,
  type OrderControl,
  terminal,
  shortCode,
  statuses,
  time,
} from './orders'
import { Invite } from './Invite'

export function OrderError({ control }: { control: OrderControl }) {
  const { t } = useWords()
  if (!control.error) return null
  return (
    <div className="alert" role="alert">
      <span className="grow">{control.error}</span>
      <button className="link" onClick={control.sync}>
        {t('Refresh')}
      </button>
    </div>
  )
}
function Timeline({ order: o }: { order: Order }) {
  const { t } = useWords()
  const steps = ['requested', 'accepted', 'paid', 'packing', 'ready', 'completed']
  const index = steps.indexOf(o.status)
  if (index < 0) return null
  return (
    <ol className="process" aria-label="Order progress">
      {['Sent', 'Accepted', 'Paid', 'Packing', 'Ready', 'Picked up'].map((word, i) => (
        <li
          key={word}
          className={i <= index ? 'complete' : ''}
          aria-current={i === index ? 'step' : undefined}
        >
          <span>{i <= index ? <Icon name="tick" size={14} weight={2.8} /> : i + 1}</span>
          {t(word)}
        </li>
      ))}
    </ol>
  )
}
function stage(order: Order, merchant: boolean) {
  switch (order.status) {
    case 'requested':
      return merchant
        ? 'Accept this order to set the groceries aside.'
        : 'Waiting for the shop to confirm your items.'
    case 'accepted':
      if (order.paymentPending)
        return 'If payment was interrupted, check its status first. Check again after the hold ends to release unpaid items.'
      return merchant
        ? 'Waiting for the customer to pay.'
        : 'Pay to have your order packed for pickup.'
    case 'paid':
      return merchant
        ? 'Payment recorded. Open the item list to start packing.'
        : 'Payment complete. The shop will start packing soon.'
    case 'packing':
      return merchant
        ? 'Mark ready when the bag is on the pickup shelf.'
        : 'The shop is packing your groceries.'
    case 'ready':
      return merchant
        ? 'Ask the customer for the four-digit pickup PIN.'
        : 'Show this PIN at the shop when you collect your bag.'
    case 'completed':
      return merchant
        ? 'Handover complete. The sale is in Today.'
        : 'Your groceries have been picked up.'
    case 'declined':
      return 'The shop couldn’t fulfil this order.'
    case 'cancelled':
      return 'The customer cancelled this order.'
    case 'expired':
      return 'The time to confirm this order has passed.'
  }
}
const placedDate = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata',
  day: 'numeric',
  month: 'short',
})

function OrderCard({
  control,
  order: o,
  merchant,
}: {
  control: OrderControl
  order: Order
  merchant: boolean
}) {
  const { t } = useWords()
  const [expanded, expand] = useState(false)
  const details = useId()
  const [pin, setPin] = useState('')
  const [cancel, ask] = useState(false)
  const { busy, submit, board } = control
  const next: { [key: string]: [Step, string] } = {
    requested: ['accept', 'Accept order'],
    paid: ['pack', 'Start packing'],
    packing: ['ready', 'Mark ready'],
    ready: ['complete', 'Complete pickup'],
  }
  const step = next[o.status]
  const canCancel = merchant
    ? o.status === 'requested'
    : !o.paymentPending && ['requested', 'accepted'].includes(o.status)
  const locked = Boolean(o.lockUntil && Date.parse(o.lockUntil) > Date.now())
  const action = (type: Step) => {
    ask(false)
    void submit(type, o, type === 'complete' ? { pin } : undefined)
    setPin('')
  }
  const subtitle = merchant ? o.customer : board?.store
  const count = o.items.reduce((total, line) => total + line.qty, 0)
  const done = terminal(o)
  const positive = o.status === 'completed' || o.status === 'ready'
  const marker = positive ? 'tick' : done ? 'x' : o.status === 'packing' ? 'box' : 'receipt'
  return (
    <article className={'order-sheet' + (merchant ? ' merchant' : '')}>
      <button
        type="button"
        className="order-toggle"
        aria-expanded={expanded}
        aria-controls={details}
        onClick={() => expand(!expanded)}
      >
        <span className={'order-mark' + (positive ? ' success' : done ? ' closed' : '')}>
          <Icon name={marker} size={18} weight={2.3} />
        </span>
        <span className="order-title" aria-live="polite">{t(statuses[o.status])}</span>
        <bdi className="order-total">{money(o.total)}</bdi>
        <span className="order-preview">
          <b>{count} {t(count === 1 ? 'item' : 'items')}</b>
          <span>{o.items.slice(0, 2).map((x) => t(x.name)).join(', ')}</span>
          {o.items.length > 2 && <bdi>+{o.items.length - 2}</bdi>}
        </span>
        <span className="order-meta">
          <bdi>{subtitle}</bdi> · <bdi>{shortCode(o)}</bdi> ·{' '}
          <time dateTime={o.createdAt}>{placedDate.format(new Date(o.createdAt))}, {time(o.createdAt)}</time>
        </span>
        <Icon name="down" size={19} />
      </button>
      {!done && (
        <p className="order-explanation">
          {t(stage(o, merchant))}{' '}
          {o.expiresAt && ['requested', 'accepted'].includes(o.status) && (
            <b>
              {o.paymentPending ? 'Hold ends at' : 'By'} {time(o.expiresAt)} IST.
            </b>
          )}
        </p>
      )}
      <div className="order-details" id={details} hidden={!expanded}>
        {expanded && (
          <>
            {!merchant && <Timeline order={o} />}
            {done && <p className="order-explanation">{t(stage(o, merchant))}</p>}
            <div className="packed-items">
              {o.items.map((x) => (
                <div key={x.item} className="quote-row">
                  <ProductPhoto
                    sku={x.item}
                    name={x.name}
                    photo={board?.products.find((p) => p.id === x.item)?.photo}
                  />
                  <span className="grow">
                    {x.qty} × {t(x.name)}
                    <small>
                      {t(x.unit)} · {money(x.price)} each
                    </small>
                  </span>
                  <b>{money(x.qty * x.price)}</b>
                </div>
              ))}
            </div>
            {!merchant && o.paymentId && <p className="small">Payment reference · {o.paymentId}</p>}
          </>
        )}
      </div>
      {!merchant && o.pin && !terminal(o) && (
        <div className="pickup-pin">
          <span>{t('Pickup PIN')}</span>
          <b>{o.pin}</b>
        </div>
      )}
      {merchant && o.status === 'ready' && (
        <>
          <label className="pin-label">
            {t('Pickup PIN')}
            <input
              className="input"
              aria-label="Pickup PIN"
              value={pin}
              maxLength={4}
              autoComplete="off"
              inputMode="numeric"
              placeholder="4 digits"
              onChange={(e) => setPin(e.target.value.replace(/\D/g, ''))}
            />
          </label>
          {locked ? (
            <p className="small">Try again at {time(o.lockUntil!)}.</p>
          ) : (
            o.attemptsLeft < 5 && <p className="small warn">{o.attemptsLeft} attempts left</p>
          )}
        </>
      )}
      <div className="order-steps">
        {cancel && canCancel ? (
          <>
            <p>Are you sure you want to {merchant ? 'decline' : 'cancel'} the order?</p>
            <div className="row">
              <button className="alt" onClick={() => ask(false)}>
                Keep order
              </button>
              <button className="action" onClick={() => action(merchant ? 'decline' : 'cancel')}>
                Yes, {merchant ? 'decline' : 'cancel'}
              </button>
            </div>
          </>
        ) : (
          <>
            {merchant && step && (
              <button
                className="action"
                disabled={busy || (step[0] === 'complete' && (pin.length !== 4 || locked))}
                onClick={() => action(step[0])}
              >
                {t(step[1])} <Icon name="arr" size={18} />
              </button>
            )}
            {o.paymentPending && (
              <button className="alt" disabled={busy} onClick={() => action('reconcile')}>
                {t('Check payment')}
              </button>
            )}
            {!merchant && o.status === 'accepted' && (!o.paymentPending || o.canResume) && (
              <>
                {board?.checkoutEnabled && (
                  <p className="small">
                    Test payment only. Use <bdi>success@razorpay</bdi> for UPI or choose Netbanking,
                    pick a bank and select Success. No money moves.
                  </p>
                )}
                {board?.checkoutEnabled && (
                  <button className="action" disabled={busy} onClick={() => action('checkout')}>
                    {o.paymentPending ? 'Resume' : 'Pay'} {money(o.total)} · Razorpay test
                  </button>
                )}
                {!board?.checkoutEnabled && board?.canSimulate && (
                  <button className="action" disabled={busy} onClick={() => action('pay')}>
                    Simulate payment · {money(o.total)}
                  </button>
                )}
                {!board?.checkoutEnabled && !board?.canSimulate && (
                  <p className="warn">Checkout is unavailable. Refresh to try again.</p>
                )}
              </>
            )}
            {canCancel && (
              <button className="link" disabled={busy} onClick={() => ask(true)}>
                {t(merchant ? 'Decline order' : 'Cancel order')}
              </button>
            )}
          </>
        )}
      </div>
    </article>
  )
}
export function OrderList({
  control,
  merchant = false,
}: {
  control: OrderControl
  merchant?: boolean
}) {
  const { t } = useWords()
  const { board, busy, sync } = control
  const open = board?.orders.filter((o) => !terminal(o)) || []
  const past = board?.orders.filter(terminal) || []
  const [filter, choose] = useState<'All' | 'Active' | 'Past'>('All')
  const groups = { All: [...open, ...past], Active: open, Past: past }
  const selected = groups[filter].length ? filter : 'All'
  return (
    <div className="order-list">
      <div className="order-heading">
        <h2>{t(merchant ? 'Pickup orders' : 'Your orders')}</h2>
        <button className="link" onClick={sync} disabled={busy}>
          <Icon name="history" size={17} />
          {t('Refresh')}
        </button>
      </div>
      {merchant && <Invite />}
      {groups.All.length > 0 && (
        <div className="order-filters" role="group" aria-label={t('Orders')}>
          {(['All', 'Active', 'Past'] as const).map((key) => (
            <button
              type="button"
              key={key}
              aria-pressed={key === selected}
              disabled={!groups[key].length}
              onClick={() => choose(key)}
            >
              {t(key)} <b>{groups[key].length}</b>
            </button>
          ))}
        </div>
      )}
      <OrderError control={control} />
      {!board && !control.error && <p className="small">Checking orders…</p>}
      {board && !open.length && !past.length && (
        <div className="no-orders">
          <Icon name="basket" size={35} />
          <h3>{t('No pickup orders yet')}</h3>
          <p className="small">
            {t(
              merchant
                ? 'New orders will appear here.'
                : 'Pick your groceries to start a pickup order.',
            )}
          </p>
        </div>
      )}
      {groups[selected].map((o) => (
        <OrderCard key={o.id} order={o} control={control} merchant={merchant} />
      ))}
    </div>
  )
}
