import { useId, useState } from 'react'
import { Icon } from '../shared/Art'
import { ProductPhoto } from '../shared/ProductPhoto'
import { useWords } from '../shared/ui'
import { fill } from '../shared/shopText'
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
      <span className="grow">{t(control.error)}</span>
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
    <ol className="process" aria-label={t('Order progress')}>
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
function extraRefund(rows: NonNullable<Order['extraRefunds']>) {
  if (rows.every((s) => s === 'processed')) return 'A second payment for this order was refunded.'
  if (rows.includes('failed'))
    return 'A second payment for this order could not be refunded. Check it in the Razorpay dashboard.'
  return 'A second payment for this order is being refunded.'
}

function stage(order: Order, merchant: boolean) {
  if (order.refundStatus === 'processed') return 'Your full refund was processed.'
  if (order.refundStatus === 'failed')
    return 'Refund failed. Contact the shop before placing another order.'
  if (order.refundStatus === 'simulated')
    return merchant
      ? 'You cancelled this paid order and released its stock. The payment was simulated, so no money moved.'
      : 'The shop cancelled this order. The payment was simulated, so no money moved.'
  if (order.refundStatus) return 'Refund in progress. Keep this order on hold.'
  switch (order.status) {
    case 'requested':
      return merchant
        ? 'Accept this order to set the groceries aside.'
        : 'Waiting for the shop to confirm your items.'
    case 'accepted':
      if (order.attemptFailed) return 'A payment attempt failed. Check payment before trying again.'
      if (order.paymentPending)
        return 'If checkout closed, check payment or cancel. Unpaid items are released after the hold ends.'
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
  const [cancel, ask] = useState<Step>()
  const { busy, submit, board } = control
  const next: { [key: string]: [Step, string] } = {
    requested: ['accept', 'Accept order'],
    paid: ['pack', 'Start packing'],
    packing: ['ready', 'Mark ready'],
    ready: ['complete', 'Complete pickup'],
  }
  const step = o.refundStatus ? undefined : next[o.status]
  const refundable = !merchant && o.status === 'paid' && o.paymentId && !o.refundStatus
  const releasable =
    merchant && ['paid', 'packing', 'ready'].includes(o.status) && !o.refundStatus
  const cancellation = merchant
    ? releasable
      ? 'release'
      : 'decline'
    : refundable
      ? 'refund'
      : 'cancel'
  const canCancel = merchant
    ? o.status === 'requested' || releasable
    : refundable || ['requested', 'accepted'].includes(o.status)
  const retry = merchant ? 'release' : 'refund'
  const pendingRefund =
    o.refundStatus && !['processed', 'simulated'].includes(o.refundStatus) && !terminal(o)
  const locked = Boolean(o.lockUntil && Date.parse(o.lockUntil) > Date.now())
  const action = (type: Step) => {
    ask(undefined)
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
        <span className="order-title" aria-live="polite">
          {t(
            o.refundStatus === 'processed'
              ? 'Refunded'
              : o.refundStatus === 'simulated'
                ? statuses[o.status]
                : o.refundStatus === 'failed'
                ? 'Refund failed'
                : o.refundStatus
                  ? 'Refund pending'
                  : statuses[o.status],
          )}
        </span>
        <bdi className="order-total">{money(o.total)}</bdi>
        <span className="order-preview">
          <b>
            {count} {t(count === 1 ? 'item' : 'items')}
          </b>
          <span>
            {o.items
              .slice(0, 2)
              .map((x) => t(x.name))
              .join(', ')}
          </span>
          {o.items.length > 2 && <bdi>+{o.items.length - 2}</bdi>}
        </span>
        <span className="order-meta">
          <bdi>{subtitle}</bdi> · <bdi>{shortCode(o)}</bdi> ·{' '}
          <time dateTime={o.createdAt}>
            {placedDate.format(new Date(o.createdAt))}, {time(o.createdAt)}
          </time>
        </span>
        <Icon name="down" size={19} />
      </button>
      {o.extraRefunds?.length ? (
        <p className="order-explanation">{t(extraRefund(o.extraRefunds))}</p>
      ) : null}
      {!done && (
        <p className="order-explanation">
          {t(stage(o, merchant))}{' '}
          {o.expiresAt && ['requested', 'accepted'].includes(o.status) && (
            <b>
              {fill(t(o.paymentPending ? 'Hold ends at {time} IST.' : 'By {time} IST.'), { time: time(o.expiresAt) })}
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
                      {t(x.unit)} · {fill(t('{price} each'), { price: money(x.price) })}
                    </small>
                  </span>
                  <b>{money(x.qty * x.price)}</b>
                </div>
              ))}
            </div>
            {!merchant && o.paymentId && <p className="small">{t('Payment reference')} · {o.paymentId}</p>}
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
              aria-label={t('Pickup PIN')}
              value={pin}
              maxLength={4}
              autoComplete="off"
              inputMode="numeric"
              placeholder={t('4 digits')}
              onChange={(e) => setPin(e.target.value.replace(/\D/g, ''))}
            />
          </label>
          {locked ? (
            <p className="small">{fill(t('Try again at {time}.'), { time: time(o.lockUntil!) })}</p>
          ) : (
            o.attemptsLeft < 5 && <p className="small warn">{fill(t('{count} attempts left'), { count: o.attemptsLeft })}</p>
          )}
        </>
      )}
      <div className="order-steps">
        {cancel === cancellation && canCancel ? (
          <>
            <p>
              {fill(
                t(
                  refundable
                    ? 'Cancel and refund {amount} to your original payment method?'
                    : releasable
                      ? 'Cancel this paid order and refund {amount}? Its stock is released.'
                      : merchant
                        ? 'Decline this order?'
                        : 'Cancel this order?',
                ),
                { amount: money(o.total) },
              )}
            </p>
            <div className="row">
              <button className="alt" onClick={() => ask(undefined)}>
                {t('Keep order')}
              </button>
              <button className="action" disabled={busy} onClick={() => action(cancellation)}>
                {t(
                  releasable || refundable
                    ? 'Yes, cancel and refund'
                    : merchant
                      ? 'Yes, decline'
                      : 'Yes, cancel',
                )}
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
            {pendingRefund && (
              <button className="alt" disabled={busy} onClick={() => action(retry)}>
                {t('Check refund')}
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
                    {fill(
                      t('Test payment only. Use {upi} for UPI or choose Netbanking, pick a bank and select Success. No money moves.'),
                      { upi: 'success@razorpay' },
                    )}
                  </p>
                )}
                {board?.checkoutEnabled && (
                  <button className="action" disabled={busy} onClick={() => action('checkout')}>
                    {fill(t(o.paymentPending ? 'Resume {amount}' : 'Pay {amount}'), { amount: money(o.total) })} · {t('Razorpay test')}
                  </button>
                )}
                {!board?.checkoutEnabled && board?.canSimulate && (
                  <button className="action" disabled={busy} onClick={() => action('pay')}>
                    {t('Simulate payment')} · {money(o.total)}
                  </button>
                )}
                {!board?.checkoutEnabled && !board?.canSimulate && (
                  <p className="warn">{t('Checkout is unavailable. Refresh to try again.')}</p>
                )}
              </>
            )}
            {canCancel && (
              <button className="link" disabled={busy} onClick={() => ask(cancellation)}>
                {t(
                  releasable || refundable
                    ? 'Cancel and refund'
                    : merchant
                      ? 'Decline order'
                      : 'Cancel order',
                )}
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
      {merchant && board && <Invite storeName={board.storeName} />}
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
      {!board && !control.error && <p className="small">{t('Checking orders…')}</p>}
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
