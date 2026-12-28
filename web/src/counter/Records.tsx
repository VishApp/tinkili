import { useEffect, useState } from 'react'
import { localeOptions } from '../shared/languages'
import { formatDate, money, type Account, type Period } from '../shared/model'
import { CounterError, inCloud, ownerEnabled, pickupPreview, message, refresh } from '../shared/api'
import { Icon } from '../shared/Art'
import { SavedReports } from './ReportTools'
import { fill } from '../shared/shopText'
import { insightText } from './insightText'
import {
  type Route,
  useCounter,
  useWords,
  Field,
  Title,
  Entry,
  ReviewButton,
  Options,
  DataRow,
  datalist,
  fieldData,
} from '../shared/ui'

function Reveal() {
  const { hide, privacy } = useCounter(),
    { t } = useWords()
  return (
    <button
      className="round"
      aria-label={t(hide ? 'Show balances' : 'Hide balances')}
      onClick={privacy}
    >
      <Icon name={hide ? 'closed' : 'eye'} />
    </button>
  )
}
function AccountDetail({ a, route }: { a: Account; route: Route }) {
  const { open, review, shop } = useCounter(),
    { t } = useWords()
  const [method, select] = useState<'cash' | 'upi'>('cash')
  const customer = a.kind === 'customer'
  return (
    <>
      <Title back={customer ? 'credit' : 'suppliers'}>{a.name}</Title>
      <DataRow label={customer ? t('To collect') : t('I owe')}>
        <span className="money">{money(a.balance)}</span>
      </DataRow>
      {a.due && <DataRow label={t('Due date')}>{formatDate(a.due)}</DataRow>}
      {a.promise && <DataRow label={t('Promised')}>{formatDate(a.promise)}</DataRow>}
      {route.page === 'promise' ? (
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault()
            review({
              type: 'promise',
              customer: a.id,
              due: fieldData(e.currentTarget).value('due'),
            })
          }}
        >
          <Field
            label={t('Promised payment date')}
            type="date"
            min={shop.today}
            name="due"
            defaultValue={a.promise ?? ''}
            required
          />
          <p className="small">{t('Keep the original due date and balance.')}</p>
          <ReviewButton />
        </form>
      ) : a.balance > 0 ? (
        <>
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault()
              review({
                type: 'payment',
                [a.kind]: a.id,
                method,
                amount: fieldData(e.currentTarget).number('amount')!,
              })
            }}
          >
            <Field
              label={fill(t(customer ? 'Received from {name}' : 'Paid to {name}'), { name: a.name }) + ' ₹'}
              name="amount"
              type="number"
              min={0.01}
              max={a.balance}
              required
              defaultValue={a.balance}
            />
            <Options
              choices={[
                ['cash', t('Cash')],
                ['upi', 'UPI'],
              ]}
              value={method}
              onChange={select}
            />
            <p className="small">{t('This records a payment without moving money.')}</p>
            <ReviewButton>{t('Review payment')}</ReviewButton>
          </form>
          {customer && (
            <button className="link" onClick={() => open('promise', a.id)}>
              <Icon name="cal" size={17} />
              {t('Promise to pay')}
            </button>
          )}
        </>
      ) : (
        <p className="positive">{t('Paid in full')}</p>
      )}
    </>
  )
}

export function Credit({ route }: { route: Route }) {
  const { shop, open, hide, review } = useCounter(),
    { t } = useWords()
  const { page, id } = route
  const customer = page !== 'suppliers'
  const a = shop.accounts.find((a) => a.id === id)
  if ((page === 'pay' || page === 'promise') && a) return <AccountDetail a={a} route={route} />
  const list = shop.accounts.filter((a) => a.kind === (customer ? 'customer' : 'supplier'))
  const show = (amount: number) => (hide ? '••••' : money(amount))
  return (
    <>
      <Title action={
        <div className="row">
          <button className="link" onClick={() => open('today')}>
            <Icon name="back" size={17} />{t('Today')}
          </button>
          <Reveal />
        </div>
      }>{t('Credit')}</Title>
      <Options
        choices={[
          ['credit', t('To collect')],
          ['creditRequest', t('Requests')],
          ['suppliers', t('I owe')],
        ]}
        value={page}
        onChange={(choice) => open(choice)}
      />
      {page === 'creditRequest' ? (
        <>
          <p className="small">{t('Only a confirmed credit sale adds to a balance.')}</p>
          <div>
            {shop.creditRequests?.map((r) => (
              <Entry
                key={r.name}
                icon="user"
                title={r.name}
                description={formatDate(r.date)}
                end={
                  <span className="inline">
                    {show(r.amount)}
                    <button
                      className="link"
                      onClick={() => review({ type: 'resolve_credit', customer: r.name })}
                    >
                      {t('Close')}
                    </button>
                  </span>
                }
              />
            ))}
          </div>
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault()
              const { value, number } = fieldData(e.currentTarget)
              review({ type: 'credit_request', customer: value('name'), amount: number('amount')! })
            }}
          >
            <div className="pair">
              <Field list="customer" label={t('Customer')} name="name" required />
              <Field label={t('Requested') + ' ₹'} type="number" name="amount" min={0.01} required />
            </div>
            {datalist('customer', shop)}
            <ReviewButton>{t('Review credit request')}</ReviewButton>
          </form>
        </>
      ) : (
        <>
          <div className="row">
            <p className="small">{t(customer ? 'Customer balances' : 'Supplier balances')}</p>
            <b className="money">{show(list.reduce((sum, a) => sum + a.balance, 0))}</b>
          </div>
          <div>
            {list.map((a) => (
              <Entry
                icon={customer ? 'user' : 'store'}
                key={a.id}
                title={a.name}
                description={
                  a.promise
                    ? fill(t('Promised {date}'), { date: formatDate(a.promise) })
                    : !a.balance
                      ? t('Paid in full')
                      : a.due
                        ? fill(t(a.due < shop.today ? 'Overdue · {date}' : 'Due {date}'), { date: formatDate(a.due) })
                        : t('No due date')
                }
                end={show(a.balance)}
                onClick={() => open('pay', a.id)}
              />
            ))}
          </div>
          <p className="noterow">
            {t(
              customer
                ? 'Record unpaid amounts when you save a bill.'
                : 'Record a supplier balance when receiving stock.',
            )}
          </p>
          <button className="alt" onClick={() => open(customer ? 'bill' : 'stock')}>
            {customer ? t('Bill') : t('Stock')}
            <Icon name="arr" size={18} />
          </button>
        </>
      )}
    </>
  )
}

function StockUpdate({ id }: { id?: string }) {
  const { shop, review, busy } = useCounter()
  const { t } = useWords()
  const request = shop.requests.find((r) => r.item === id)
  const pack = shop.products.find((p) => p.id === id)
  const [method, setMethod] = useState<'cash' | 'upi'>('upi')
  const [lang, setLang] = useState('en')
  const [copy, setCopy] = useState('')
  const [status, setStatus] = useState('')
  const [failed, setFailed] = useState(false)
  const [limited, setLimited] = useState(false)
  const [checking, setChecking] = useState(false)
  const shared = request?.sharedOn
  useEffect(() => {
    if (!pack || !request || shared) return
    let live = true
    setFailed(false)
    setLimited(false)
    setCopy('')
    setStatus('')
    pickupPreview(shop.revision, pack.id, lang).then(
      ({ text }) => {
        if (live) setCopy(text)
      },
      (e) => {
        if (live) {
          setStatus(message(e))
          setLimited(e instanceof CounterError && e.aiLimited)
          setFailed(true)
        }
      },
    )
    return () => {
      live = false
    }
  }, [pack, request, shared, shop.revision, lang])
  if (!request || !pack?.qty)
    return (
      <>
        <Title back="requests">{t('Stock update')}</Title>
        <p>{t('This pack is unavailable.')}</p>
      </>
    )
  async function share(clipboard: boolean) {
    setChecking(true)
    setStatus('')
    try {
      const latest = await refresh()
      if (
        latest.shopId !== shop.shopId ||
        latest.revision !== shop.revision ||
        latest.today !== shop.today
      ) {
        setCopy('')
        setFailed(true)
        setStatus('Stock may have changed. Reload before sharing.')
        return
      }
      if (clipboard) {
        await navigator.clipboard.writeText(copy)
        setStatus('Copied. Paste it into your status or a customer chat.')
      } else {
        await navigator.share({ text: copy })
        setStatus('If you posted the update, mark it as shared below.')
      }
    } catch (e) {
      if (e instanceof DOMException && e.name === 'AbortError') return
      setStatus(
        navigator.onLine
          ? 'Check stock, then press and hold the message to copy it.'
          : 'Reconnect to check stock.',
      )
    } finally {
      setChecking(false)
    }
  }
  return (
    <>
      <Title back="requests">{t(shared ? 'Record pickup' : 'Share stock update')}</Title>
      <div className="pack-summary">
        <span className="symbol">
          <Icon name={shared ? 'basket' : 'magic'} size={21} />
        </span>
        <div className="grow">
          <h3>{t(pack.name)}</h3>
          <p className="small">
            {shared
              ? fill(t('Shared {date}'), { date: formatDate(shared) })
              : fill(t(request.count === 1 ? '{count} request in 7 days' : '{count} requests in 7 days'), {
                  count: request.count,
                })}{' '}
            · {fill(t('{count} available'), { count: pack.qty })}
          </p>
        </div>
        <b>{money(pack.price)}</b>
      </div>
      {shared ? (
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault()
            review({
              type: 'pickup',
              item: pack.id,
              qty: fieldData(e.currentTarget).number('qty')!,
              method,
            })
          }}
        >
          <p className="noterow">
            {t('Use this for a new purchase from your update. Skip it if you already billed the customer.')}
          </p>
          <Field
            label={t('Quantity picked up')}
            name="qty"
            type="number"
            min={1}
            max={pack.qty}
            step={1}
            inputMode="numeric"
            defaultValue={1}
            required
          />
          <Options
            choices={[
              ['cash', t('Cash')],
              ['upi', 'UPI'],
            ]}
            value={method}
            onChange={setMethod}
          />
          <ReviewButton>{t('Review pickup sale')}</ReviewButton>
        </form>
      ) : (
        <>
          <label className="row">
            {t('Message language')}
            <select
              className="update-language"
              value={lang}
              disabled={checking}
              onChange={(e) => setLang(e.target.value)}
            >
              <option value="en">English</option>
              <option value="hinglish">Hinglish</option>
              {shop.voice &&
                localeOptions
                  .filter((l) => l.id !== 'en')
                  .map((l) => (
                    <option value={l.id} key={l.id}>
                      {l.native}
                    </option>
                  ))}
            </select>
          </label>
          {copy && (
            <p className="customer-copy" dir="auto">
              {copy}
            </p>
          )}
          <p role="status" className={failed ? 'error' : 'small'}>
            {t(
              status ||
                (!copy
                  ? 'Checking stock…'
                  : 'Share on WhatsApp Status or with someone who asked. You choose who sees it.'),
            )}
          </p>
          {limited ? (
            <div className="actionrow">
              <button className="alt" onClick={() => setLang('en')}>
                English
              </button>
              <button className="alt" onClick={() => setLang('hinglish')}>
                Hinglish
              </button>
            </div>
          ) : failed && (
            <button className="alt" onClick={() => location.reload()}>
              {t('Reload shop')}
            </button>
          )}
          {copy && (
            <div className="actionrow">
              {typeof navigator.share === 'function' && (
                <button className="action" disabled={checking} onClick={() => share(false)}>
                  {t('Share')}
                </button>
              )}
              <button
                className={typeof navigator.share === 'function' ? 'alt' : 'action'}
                disabled={checking}
                onClick={() => share(true)}
              >
                {t('Copy message')}
              </button>
            </div>
          )}
          {copy && (
            <button
              className="link"
              disabled={busy || checking}
              onClick={() => review({ type: 'shared', item: pack.id })}
            >
              <Icon name="tick" size={17} />{t('I shared this')}
            </button>
          )}
        </>
      )}
    </>
  )
}

export function Reports({ route }: { route: Route }) {
  const { shop, open, hide, review } = useCounter(),
    { t } = useWords()
  const [range, setRange] = useState<Period>(route.period || 'day')
  const report = shop.reports[range]
  const show = (amount: number) => (hide ? '••••' : money(amount))
  if (route.page === 'outreach') return <StockUpdate id={route.id} />
  if (route.page === 'request')
    return (
      <>
        <Title back="requests">{t('Log missing item')}</Title>
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault()
            const { value, number } = fieldData(e.currentTarget)
            review({ type: 'request', name: value('name'), qty: number('qty')! })
          }}
        >
          <Field
            label={t('Item and pack size')}
            required
            name="name"
            defaultValue={route.id}
          />
          <Field
            label={t('Number of requests')}
            required
            type="number"
            min={1}
            step={1}
            inputMode="numeric"
            name="qty"
            defaultValue={1}
          />
          <ReviewButton />
        </form>
      </>
    )
  if (route.page === 'requests')
    return (
      <>
        <Title back="today">{t('Missing items')}</Title>
        <p className="small">
          {t('What people couldn’t buy in the last 7 days. Share an update when the exact pack arrives.')}
        </p>
        <div>
          {shop.requests.map((r) => {
            const p = shop.products.find((p) => p.id === r.item)
            return (
              <div key={r.name} className="request-pack">
                <Entry
                  icon={p?.qty ? 'magic' : 'ask'}
                  title={r.name}
                  description={
                    (r.count
                      ? fill(t(r.count === 1 ? '{count} request' : '{count} requests'), { count: r.count })
                      : t('Recent update')) +
                    ' · ' +
                    (p ? fill(t('{count} available'), { count: p.qty }) : t('Not stocked'))
                  }
                  onClick={() => open('request', r.name)}
                />
                <button
                  className={p?.qty ? 'action' : 'alt'}
                  onClick={() =>
                    p ? open(p.qty ? 'outreach' : 'receive', p.id) : open('new', r.name)
                  }
                >
                  {t(
                    r.sharedOn
                      ? 'Record pickup'
                      : p?.qty
                        ? 'Share stock update'
                        : p
                          ? 'Receive stock'
                          : 'Add this pack',
                  )}
                  <Icon name="arr" size={17} />
                </button>
              </div>
            )
          })}
        </div>
        <button className="action" onClick={() => open('request')}>
          <Icon name="add" size={18} />
          {t('Log a request')}
        </button>
      </>
    )
  if (route.page === 'insights')
    return (
      <>
        <Title back="today">{t('Shop insights')}</Title>
        <div>
          {shop.insights.map((i, index) => (
            <Entry
              icon={
                i.kind === 'expiry'
                  ? 'cal'
                  : i.kind === 'unpaid'
                    ? 'book'
                    : i.kind === 'demand'
                      ? 'ask'
                      : 'box'
              }
              key={index}
              title={insightText(t, i).title}
              description={insightText(t, i).reason}
              onClick={() =>
                open(
                  i.kind === 'demand'
                    ? 'requests'
                    : i.kind === 'unpaid'
                      ? 'pay'
                      : i.kind === 'expiry' || i.kind === 'slow'
                        ? 'item'
                        : 'why',
                  i.id,
                )
              }
            />
          ))}
        </div>
        {!shop.insights.length && <p className="small">{t('Nothing needs your attention right now.')}</p>}
      </>
    )
  return (
    <>
      <Title action={
        <div className="row">
          <button className="link" onClick={() => open('credit')}>
            <Icon name="book" size={18} />{t('Credit')}
          </button>
          <Reveal />
        </div>
      }>
        {t('Sales')} · {fill(t(report.sales === 1 ? '{count} bill' : '{count} bills'), { count: report.sales })}
      </Title>
      <Options
        choices={[
          ['day', t('Today')],
          ['week', fill(t('{count} days'), { count: 7 })],
          ['month', fill(t('{count} days'), { count: 30 })],
        ]}
        value={range}
        onChange={setRange}
      />
      <div className="pair">
        <div className="metric">
          <span className="small">{t('Sales')}</span>
          <b dir="ltr">{show(report.revenue)}</b>
        </div>
        <div className="metric">
          <span className="small">{t('Gross profit')}</span>
          <b dir="ltr">{show(report.profit)}</b>
        </div>
      </div>
      {report.pickups > 0 && (
        <div className="pickup-total">
          <Icon name="basket" size={21} />
          <span className="grow">
            {fill(
              t(
                report.online
                  ? report.pickups === 1 ? '{count} pickup' : '{count} pickups'
                  : report.pickups === 1 ? '{count} pickup from updates' : '{count} pickups from updates',
              ),
              { count: report.pickups },
            )}
            <small>{t('Included in sales')}</small>
          </span>
          <strong>{show(report.pickupRevenue)}</strong>
        </div>
      )}
      {!report.profitKnown && (
        <p className="small warn">{t('Profit includes only items with a recorded cost.')}</p>
      )}
      <div className="noterow breakdown">
        <DataRow label={t('Cash')}>{show(report.cash)}</DataRow>
        <DataRow label="UPI">{show(report.upi)}</DataRow>
        {Boolean(report.online) && <DataRow label={t('Online pickup')}>{show(report.online!)}</DataRow>}
        <DataRow label={t('Credit')}>{show(report.credit)}</DataRow>
        <DataRow label={t('Older credit collected')}>{show(report.collected)}</DataRow>
      </div>
      <div>
        <Entry
          icon="magic"
          title={t('Shop insights')}
          end={shop.insights.length}
          onClick={() => open('insights')}
        />
        <Entry icon="cal" title={t('Expiry')} onClick={() => open('expiry')} />
        <Entry
          icon="ask"
          title={t('Missing items')}
          description={
            t(
              shop.requests.some((r) => r.sharedOn)
                ? 'Record a pickup from your update'
                : 'See requests and share what’s in stock',
            )
          }
          end={shop.requests.reduce((sum, x) => sum + x.count, 0)}
          onClick={() => open('requests')}
        />
      </div>
      {(['top', 'slow'] as const).map((key) => (
        <section key={key}>
          <h3 className="bold">{t(key === 'top' ? 'Most sold' : 'Slow sellers')}</h3>
          {report[key].map((r) => (
            <DataRow key={r.name} label={t(r.name)}>
              {fill(t('{count} sold'), { count: r.qty })}
            </DataRow>
          ))}
          {!report[key].length && <p className="small">{t('No items for this period.')}</p>}
        </section>
      ))}
      <p className="small">{t('Based on recorded sales · India time')}</p>
    </>
  )
}

export function History() {
  const { shop, review, account, busy } = useCounter(),
    { t } = useWords()
  return (
    <>
      <Title>{t('History')}</Title>
      {shop.canUndo && (
        <button className="alt" disabled={busy} onClick={() => review({ type: 'undo' })}>
          <Icon name="undo" size={18} />
          {t('Undo')} · {shop.history[0]?.title}
        </button>
      )}
      <div>
        {shop.history.map((h, i) => (
          <details key={i} className="activity">
            <summary>
              {h.title} {h.undone && <span className="small">· {t('Undone')}</span>}
            </summary>
            <span className="small">
              {new Date(h.time).toLocaleString('en-IN', {
                timeZone: 'Asia/Kolkata',
                dateStyle: 'medium',
                timeStyle: 'short',
              })}
            </span>
            {h.lines.map((l, j) => (
              <p className="small" key={j}>
                {l}
              </p>
            ))}
          </details>
        ))}
      </div>
      {!shop.history.length && (
        <p className="small">{t('Your next confirmed action will appear here.')}</p>
      )}
      <SavedReports key={shop.shopId} />
      <footer className="shop-settings">
        <strong>{t(shop.demo ? 'Shop data' : 'Owner account')}</strong>
        <p className="small">
          {t(
            shop.demo
              ? 'Temporary records expire after 24 hours. Use fictional details only.'
              : 'Your signed-in shop records are private.',
          )}
        </p>
        <div className="row">
          {shop.demo && (
            <button className="link" onClick={() => review({ type: 'reset' })}>
              {t('Reset shop data')}
            </button>
          )}
          {inCloud() && (!shop.demo || ownerEnabled()) && (
            <button className="link" onClick={() => account(shop.demo)}>
              {t(shop.demo ? 'Owner sign-in' : 'Sign out')}
            </button>
          )}
        </div>
      </footer>
    </>
  )
}
