import { useState } from 'react'
import { Icon } from '../shared/Art'
import { ProductPhoto } from '../shared/ProductPhoto'
import { type Draft, type Product, type Sale, changeQty, total, money, visible } from '../shared/model'
import { fill } from '../shared/shopText'
import { useCounter, useWords, Field, Title, Entry, ReviewButton, Options, datalist } from '../shared/ui'

export function DraftSummary({ bill }: { bill: Draft }) {
  const { shop, choose } = useCounter(),
    { t } = useWords()
  const list = bill.sale.items
    .map(
      (line) =>
        line.qty + ' × ' + t(shop.products.find((p) => p.id === line.item)?.name || line.item),
    )
    .join(', ')
  return (
    <Entry
      icon="receipt"
      title={t('Bill') + ' ' + bill.id + (bill.sale.customer ? ' · ' + bill.sale.customer : '')}
      description={[list, bill.pendingText || bill.text].filter(Boolean).join(' · ')}
      end={money(total(bill.sale, shop.products))}
      onClick={() => choose(bill.id)}
    />
  )
}

export function Waiting() {
  const { waiting, draft, nextCustomer, open } = useCounter(),
    { t } = useWords()
  return (
    <>
      <Title back="bill">{t('Open bills')}</Title>
      {visible(draft) && <DraftSummary bill={draft} />}
      {waiting.map((b) => (
        <DraftSummary key={b.id} bill={b} />
      ))}
      {!visible(draft) && !waiting.length && (
        <p className="note-text">{t('Your parked bills will appear here.')}</p>
      )}
      <div className="actionrow">
        <button className="action" onClick={() => nextCustomer()}>
          {t('New bill')}
        </button>
        {visible(draft) && (
          <button className="alt" onClick={() => open('discard')}>
            {fill(t('Discard #{id}'), { id: draft.id })}
          </button>
        )}
      </div>
    </>
  )
}

function Quantity({ product, qty }: { product: Product; qty: number }) {
  const { draft, edit } = useCounter(),
    { t } = useWords()
  const [text, set] = useState<string | null>(null)
  const change = (value: number) => edit(changeQty(draft.sale, product.id, value))
  return (
    <span className="qty">
      <button
        type="button"
        aria-label={fill(t('Remove one {item}'), { item: t(product.name) })}
        onClick={() => change(Math.max(0, Number((qty - 1).toFixed(3))))}
      >
        <Icon name="minus" size={30} />
      </button>
      <input
        aria-label={fill(t('{item} quantity'), { item: t(product.name) })}
        inputMode="decimal"
        value={text ?? qty}
        type="text"
        maxLength={11}
        onFocus={(e) => e.target.select()}
        onChange={(e) => {
          const value = e.target.value
          if (!/^\d*(?:\.\d{0,3})?$/.test(value)) return
          set(value)
          if (Number(value) > 0) change(Number(value))
        }}
        onBlur={() => {
          if (text === '0') change(0)
          set(null)
        }}
      />
      <button
        type="button"
        aria-label={fill(t('Add one {item}'), { item: t(product.name) })}
        onClick={() => change(Number((qty + 1).toFixed(3)))}
      >
        <Icon name="add" size={30} />
      </button>
    </span>
  )
}
export function Catalogue({ stock = false }: { stock?: boolean }) {
  const { shop, draft, edit, open } = useCounter(),
    { t } = useWords()
  const [query, search] = useState('')
  const products = shop.products.filter((p) =>
    [p.name, t(p.name), p.barcode, p.unit, p.shelf, ...p.aliases].some((s) =>
      s?.toLowerCase().includes(query.trim().toLowerCase()),
    ),
  )
  function add(product: Product) {
    const qty = draft.sale.items.find((line) => line.item === product.id)?.qty ?? 0
    edit(changeQty(draft.sale, product.id, Number((qty + 1).toFixed(3))))
    open('bill')
  }
  return (
    <>
      <input
        className="input search"
        aria-label={t('Find an item')}
        type="search"
        value={query}
        placeholder={t('Name, barcode or shelf')}
        onChange={(e) => search(e.target.value)}
      />
      {stock ? (
        <div>
          {products.map((p) => (
            <Entry
              key={p.id}
              icon={<ProductPhoto sku={p.id} photo={p.photo} name={p.name} />}
              title={t(p.name)}
              description={[p.unit && t(p.unit), p.shelf, money(p.price)].filter(Boolean).join(' · ')}
              onClick={() => open('item', p.id)}
              end={<b className={p.qty <= 0 ? 'error' : p.suggested > 0 ? 'warn' : ''}>{p.qty}</b>}
            />
          ))}
        </div>
      ) : (
        <div className="matrix">
          {products.map((p) => (
            <button
              type="button"
              key={p.id}
              aria-label={t('Add') + ' ' + t(p.name)}
              onClick={() => add(p)}
              disabled={p.qty <= 0}
            >
              <ProductPhoto sku={p.id} photo={p.photo} name={p.name} />
              <span>{t(p.name)}</span>
              <span className="small">
                {p.qty <= 0 ? t('Sold out') : money(p.price) + (p.unit ? ' · ' + t(p.unit) : '')}
              </span>
            </button>
          ))}
          <button onClick={() => open('new')}>
            <Icon name="add" size={24} />
            {t('New item')}
          </button>
        </div>
      )}
      {!products.length && (
        <button className="alt" onClick={() => open('request', query)}>
          {fill(t('Asked for “{item}”'), { item: query })}
        </button>
      )}
    </>
  )
}

export function Bill({ adding }: { adding: boolean }) {
  const { shop, draft, waiting, nextCustomer, open, edit, review } = useCounter(),
    { t } = useWords()
  const sale = draft.sale
  const amount = total(sale, shop.products)
  const credit = sale.paid !== undefined || sale.method === 'credit'
  const balance = Math.round((amount - (sale.paid ?? 0)) * 100) / 100
  function payment(choice: Sale['method']) {
    if (choice === 'credit') edit({ ...sale, method: 'upi', paid: 0 })
    else edit({ type: 'sale', items: sale.items, method: choice })
  }
  const update = (patch: Partial<Sale>) => edit({ ...sale, ...patch })
  return (
    <>
      <div className="row title">
        <button className="bold" onClick={() => open('waiting')}>
          {t('Bill')} {draft.id}
          {waiting.length ? ' · ' + fill(t('{count} waiting'), { count: waiting.length }) : ''} <Icon name="down" size={16} />
        </button>
        {adding ? (
          <button className="link" onClick={() => open('bill')}>
            {t('Back')}
          </button>
        ) : (
          <button className="link" onClick={() => nextCustomer()}>
            <Icon name="add" size={17} />
            {t('Next customer')}
          </button>
        )}
      </div>
      {!sale.items.length || adding ? (
        <Catalogue />
      ) : (
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault()
            review({ ...sale, method: credit && !sale.paid ? 'credit' : sale.method })
          }}
        >
          <div>
            {sale.items.map((line) => {
              const p = shop.products.find((p) => p.id === line.item)
              if (!p)
                return (
                  <button
                    type="button"
                    className="link"
                    key={line.item}
                    onClick={() => edit(changeQty(sale, line.item, 0))}
                  >
                    {t('Remove unavailable item')}
                  </button>
                )
              return (
                <div className="line bill-line" key={p.id}>
                  <ProductPhoto sku={p.id} photo={p.photo} name={p.name} />
                  <span className="grow">
                    {t(p.name)}
                    <small>
                      {money(p.price)}
                      {line.qty > p.qty && <span className="error"> · {p.qty} {t('left')}</span>}
                    </small>
                  </span>
                  <Quantity product={p} qty={line.qty} />
                  <b dir="ltr">{money(line.qty * p.price)}</b>
                </div>
              )
            })}
          </div>
          <div className="row">
            <button type="button" className="link" onClick={() => open('add')}>
              <Icon name="add" size={17} />
              {t('Item')}
            </button>
            <b dir="ltr" className="money">
              {money(amount)}
            </b>
          </div>
          <Options
            choices={[
              ['cash', t('Cash')],
              ['upi', 'UPI'],
              ['credit', t('Credit')],
            ]}
            value={credit ? 'credit' : sale.method}
            onChange={payment}
          />
          {credit && (
            <>
              <div className="pair">
                <Field
                  label={t('Customer')}
                  list="customer"
                  required
                  value={sale.customer ?? ''}
                  placeholder={t('Name')}
                  onChange={(e) => update({ customer: e.target.value })}
                />
                {datalist('customer', shop)}
                <Field
                  label={t('Due date')}
                  type="date"
                  value={sale.due ?? ''}
                  onChange={(e) => update({ due: e.target.value || undefined })}
                />
              </div>
              <div className="pair">
                <Field
                  label={t('Amount paid') + ' ₹'}
                  type="number"
                  value={sale.paid ?? ''}
                  max={amount}
                  onChange={(e) =>
                    update({
                      paid: Number(e.target.value),
                      method: sale.method === 'credit' ? 'upi' : sale.method,
                    })
                  }
                />
                <label>
                  {t('Paid by')}
                  <select
                    className="input"
                    value={sale.method === 'cash' ? 'cash' : 'upi'}
                    onChange={(e) => update({ method: e.target.value as Sale['method'] })}
                  >
                    <option value="upi">UPI</option>
                    <option value="cash">{t('Cash')}</option>
                  </select>
                </label>
              </div>
              <div className="row">
                <span className="small">{t('Credit')}</span>
                <b className={balance < 0 ? 'error' : ''}>{money(balance)}</b>
              </div>
            </>
          )}
          <ReviewButton disabled={credit && (!sale.customer?.trim() || balance < 0)}>
            {t('Review sale')} · {money(amount)}
          </ReviewButton>
        </form>
      )}
    </>
  )
}
