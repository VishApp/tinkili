import { useState } from 'react'
import { Icon } from '../shared/Art'
import { ProductPhoto, useProductPhoto } from '../shared/ProductPhoto'
import { Catalogue } from './Bills'
import { type Product, type Action, money, formatDate, total } from '../shared/model'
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

export function Suggest({ item }: { item: Product }) {
  const { review, open, busy } = useCounter(),
    { t, english } = useWords()
  return (
    <div className="actionrow agent-actions">
      {item.watch ? (
        <>
          <button className="action" onClick={() => open('buy')}>
            {t('Buy list')}
          </button>
          <button
            disabled={busy}
            className="alt"
            onClick={() => review({ type: 'watch', item: item.id, enabled: false })}
          >
            {t('Pause')}
          </button>
        </>
      ) : (
        <>
          <button
            className="action"
            disabled={busy}
            onClick={() => review({ type: 'watch', item: item.id, enabled: true })}
          >
            {t('Keep list updated')}
          </button>
          {item.suggested > 0 && (
            <button
              className="alt"
              disabled={busy}
              onClick={() => review({ type: 'buy', item: item.id, qty: item.suggested })}
            >
              {english
                ? 'Add ' + item.suggested + ' once'
                : '+' + item.suggested + ' · ' + t('Once')}
            </button>
          )}
        </>
      )}
    </div>
  )
}

export function Home() {
  const { shop, draft, open, nextCustomer } = useCounter(),
    { t, english } = useWords()
  const weekly = new Map(shop.reports.week.top.map(({ name, qty }) => [name, qty]))
  const highlights = [...shop.products]
    .sort((a, b) => (weekly.get(b.name) ?? 0) - (weekly.get(a.name) ?? 0))
    .slice(0, 6)
  const idea =
    shop.insights.find((x) => x.kind === 'restock' || x.kind === 'out') || shop.insights[0]
  const p = shop.products.find((p) => p.id === idea?.id)
  const buying = p && (idea?.kind === 'restock' || idea?.kind === 'out')
  const ready = shop.requests.find(
    (r) => r.item && !r.sharedOn && shop.products.some((p) => p.id === r.item && p.qty > 0),
  )
  const sale = draft.sale
  if (sale.items.length)
    return (
      <>
        <div className="row">
          <span className="label">
            <Icon name="receipt" size={17} />
            {t('Bill')} {draft.id}
          </span>
          <button className="link" onClick={() => open('waiting')}>
            Open bills <Icon name="go" size={15} />
          </button>
        </div>
        <div className="advice">
          <div>
            <h1>
              {money(total(sale, shop.products))} · {sale.customer || 'Walk-in'}
            </h1>
            <p className="note-text">
              {sale.items
                .map(
                  (line) =>
                    line.qty +
                    ' × ' +
                    t(shop.products.find((p) => p.id === line.item)?.name || line.item),
                )
                .join(', ')}
            </p>
          </div>
        </div>
        <div className="actionrow">
          <button className="action" onClick={() => open('bill')}>
            {english ? 'Continue bill' : t('Bill')}
          </button>
          <button className="alt" onClick={() => nextCustomer()}>
            {t('Next customer')}
          </button>
        </div>
      </>
    )
  return (
    <>
      <div className="row">
        <span className={'label ' + (p?.watch ? 'positive' : '')}>
          {p?.watch ? <i className="watch-mark" /> : <Icon name="magic" size={18} />}
          {p?.watch ? t('Tracking') + ' · ' + t(p.name) : t('Stock check')}
        </span>
        <button className="link" onClick={() => (buying ? open('why', p.id) : open('insights'))}>
          {buying ? t('Why') + ' ' + p.suggested + '?' : 'All insights'}
          <Icon name="go" size={15} />
        </button>
      </div>
      <div className="advice">
        <div className="grow">
          <h1>
            {idea
              ? !english && buying
                ? t('Low stock') + ' · ' + t(p.name)
                : t(idea.title)
              : 'Start with your first item'}
          </h1>
          <p className="note-text">
            {!english && buying
              ? t('Stock') + ' ' + p.qty + ' · ' + t('Buy') + ' ' + p.suggested
              : idea?.reason || 'Add a product and its price, then speak or type an order.'}
          </p>
        </div>
        <div className="hero-art">
          <ProductPhoto sku={p?.id} photo={p?.photo} name={p?.name || 'other'} hero />
        </div>
      </div>
      {buying ? (
        <Suggest item={p} />
      ) : (
        <button className="action" onClick={() => open(idea ? 'insights' : 'new')}>
          {idea ? 'See shop insights' : t('New item')}
        </button>
      )}
      {ready && (
        <button className="stock-lead" onClick={() => open('outreach', ready.item!)}>
          <Icon name="magic" size={18} />
          <span className="grow">{ready.name} is in stock · Share update</span>
          <Icon name="go" size={16} />
        </button>
      )}
      {highlights.length > 0 && (
        <section className="counter-stock">
          <button className="link" onClick={() => open('stock')}>
            <Icon name="box" size={17} />
            {t('Stock')} · {shop.products.length}
            <Icon name="go" size={16} />
          </button>
          {highlights.map(item => (
            <Entry
              key={item.id}
              icon={<ProductPhoto sku={item.id} photo={item.photo} name={item.name} />}
              title={<bdi>{item.name}</bdi>}
              description={money(item.price) + ' / ' + item.unit}
              end={<bdi>{item.qty}</bdi>}
              onClick={() => open('item', item.id)}
            />
          ))}
        </section>
      )}
    </>
  )
}

function ProductForm({ item: p, requested, product }: { item?: Product; requested?: string; product?: Route['product'] }) {
  const { review, busy } = useCounter(),
    { t } = useWords()
  const picture = useProductPhoto({
    photo: p?.photo,
    name: p?.name ?? product?.name ?? requested ?? 'Product',
    disabled: busy,
  })
  async function submit(form: HTMLFormElement) {
    if (picture.locked || busy) return
    const { value, number } = fieldData(form)
    const fields: Action & { type: 'product' } = { type: 'product', item: p?.id }
    if (!p || value('name') !== p.name) fields.name = value('name')
    if (!p || number('price') !== p.price) fields.price = number('price')
    if (number('cost') !== undefined && (!p?.costKnown || number('cost') !== p.cost))
      fields.cost = number('cost')
    if (number('qty') !== undefined && (!p || number('qty') !== p.qty)) fields.qty = number('qty')
    for (const k of ['unit', 'barcode', 'shelf'] as const)
      if (value(k) !== (p?.[k] || '')) fields[k] = value(k)
    const aliases = value('aliases')
      .split(',')
      .map((alias) => alias.trim())
      .filter(Boolean)
    if (aliases.join(',') !== p?.aliases.join(',') && (p || aliases.length))
      fields.aliases = aliases
    if (value('expiry') && value('expiry') !== p?.batches[0]?.expiry)
      fields.expiry = value('expiry')
    const updated = await picture.stage()
    if (!updated || !form.isConnected || form.closest('[hidden]')) return
    review({ ...fields, ...updated })
  }
  return (
    <>
      <Title back={p ? 'item' : 'stock'} id={p?.id}>
        {p ? t('Edit') + ' · ' + t(p.name) : t('New item')}
      </Title>
      <form
        className="stack"
        inert={picture.uploading}
        onSubmit={(e) => {
          e.preventDefault()
          void submit(e.currentTarget)
        }}
      >
        <div className="pair">
          <Field label={t('Name')} name="name" required defaultValue={p?.name ?? product?.name ?? requested} />
          <Field label={t('Pack / unit')} name="unit" defaultValue={p?.unit ?? product?.unit} />
        </div>
        <div className="pair">
          <Field
            label={t('Price') + ' ₹'}
            name="price"
            type="number"
            required
            min={0.01}
            defaultValue={p?.price ?? product?.price}
          />
          <Field
            label={t('Unit cost') + ' ₹'}
            name="cost"
            type="number"
            defaultValue={p?.costKnown ? p.cost : product?.cost ?? ''}
          />
        </div>
        {picture.field}
        <div className="pair">
          <Field
            label={t(p ? 'Count on hand' : 'Opening stock')}
            name="qty"
            type="number"
            step={0.001}
            inputMode="decimal"
            defaultValue={p?.qty ?? product?.qty ?? 0}
          />
          <Field label={t('Shelf')} name="shelf" defaultValue={p?.shelf} />
        </div>
        <Field
          label={t('Also called · separate with commas')}
          name="aliases"
          defaultValue={p?.aliases.join(', ')}
        />
        <Field label={t('Barcode')} name="barcode" defaultValue={p?.barcode} />
        {(!p || p.batches.length === 1) && (
          <Field
            label={t('Expiry')}
            type="date"
            name="expiry"
            defaultValue={p?.batches[0]?.expiry ?? product?.expiry ?? ''}
          />
        )}
        <ReviewButton disabled={picture.locked}>
          {picture.uploading ? t('Uploading photo…') : t('Review changes')}
        </ReviewButton>
      </form>
    </>
  )
}

type Receipt = Extract<Action, { type: 'receive' }>
export type InventoryRoute = Route & { received?: Receipt }

function Receive({ item: p, received }: { item: Product; received?: Receipt }) {
  const { shop, review } = useCounter(),
    { t } = useWords()
  const [supplier, set] = useState(() =>
    shop.accounts.find((a) => a.kind === 'supplier' && a.id === received?.supplier)?.name
      ?? received?.supplier ?? '',
  )
  return (
    <>
      <Title back="item" id={p.id}>
        Receive · {t(p.name)}
      </Title>
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault()
          const { value, number } = fieldData(e.currentTarget)
          review({
            type: 'receive',
            item: p.id,
            qty: number('qty')!,
            cost: number('cost'),
            expiry: value('expiry') || undefined,
            supplier: supplier.trim() || undefined,
            paid: number('paid'),
            due: value('due') || undefined,
          })
        }}
      >
        <div className="pair">
          <Field
            label="Units received"
            name="qty"
            type="number"
            inputMode="decimal"
            step={0.001}
            min={0.001}
            defaultValue={received?.qty}
            required
          />
          <Field
            label={t('Unit cost') + ' ₹'}
            name="cost"
            type="number"
            defaultValue={received?.cost ?? (p.costKnown ? p.cost : '')}
            required={Boolean(supplier.trim())}
          />
        </div>
        <Field label={t('Expiry')} name="expiry" type="date" defaultValue={received?.expiry} />
        <Field
          label="Supplier"
          list="supplier"
          placeholder="Optional"
          value={supplier}
          onChange={(e) => set(e.target.value)}
        />
        {datalist('supplier', shop)}
        {supplier.trim() && (
          <div className="pair">
            <Field
              label={t('Paid') + ' ₹'}
              name="paid"
              type="number"
              defaultValue={received?.paid}
              required
            />
            <Field label="Due date" name="due" type="date" defaultValue={received?.due} />
          </div>
        )}
        <ReviewButton />
      </form>
    </>
  )
}

function ProductDetails({ item: p }: { item: Product }) {
  const { open, shop, review } = useCounter(),
    { t } = useWords()
  return (
    <>
      <Title back="stock">{t(p.name)}</Title>
      <div className="line">
        <span className={p.photo ? 'tk-detail-pic' : undefined}>
          <ProductPhoto sku={p.id} photo={p.photo} name={p.name} />
        </span>
        <span className="grow">
          {p.unit}
          <small>
            {[p.shelf && t('Shelf') + ' ' + p.shelf, p.barcode].filter(Boolean).join(' · ')}
          </small>
        </span>
        <b>{money(p.price)}</b>
      </div>
      <DataRow label={t('Stock')}>{p.qty}</DataRow>
      {Boolean(p.reserved) && <DataRow label="Reserved for pickup">{p.reserved}</DataRow>}
      <DataRow label="Unit cost">{p.costKnown ? money(p.cost) : 'Unknown'}</DataRow>
      {p.aliases.length > 0 && <DataRow label="Also called">{p.aliases.join(', ')}</DataRow>}
      <div className="actionrow">
        <button className="action" onClick={() => open('receive', p.id)}>
          <Icon name="add" size={17} />
          Receive stock
        </button>
        <button className="alt" onClick={() => open('edit', p.id)}>
          <Icon name="pen" size={17} />
          {t('Edit')}
        </button>
      </div>
      {p.qty > 0 && <details className="stock-loss">
        <summary>Damaged or lost stock</summary>
        <form className="stack" onSubmit={event => {
          event.preventDefault()
          review({type: 'writeoff', item: p.id, qty: fieldData(event.currentTarget).number('qty')!})
        }}>
          <Field type="number" name="qty" label={'Remove · ' + p.unit} min={0.001} max={p.qty} step={0.001} required />
          <ReviewButton />
        </form>
      </details>}
      {p.batches
        .filter((b) => b.qty > 0)
        .map((b, index) => (
          <DataRow
            key={index}
            label={
              b.expiry
                ? (b.expiry < shop.today ? 'Expired · ' : 'Expiry · ') + formatDate(b.expiry)
                : 'No date recorded'
            }
          >
            {b.qty} × {p.unit || t('Item')}
          </DataRow>
        ))}
      <Entry
        icon="basket"
        title={t('Buy list')}
        description={p.reason}
        end={p.suggested || ''}
        onClick={() => open('why', p.id)}
      />
    </>
  )
}
function BuyItem({ item: p }: { item: Product }) {
  const { shop, review } = useCounter(),
    { t } = useWords()
  const entry = shop.buy.find((b) => b.id === p.id)
  return (
    <>
      <Title back="buy">
        {t(p.name)} · {t('Buy list')}
      </Title>
      <div className="noterow">{p.reason}</div>
      <DataRow label={t('Stock')}>{p.qty}</DataRow>
      {Boolean(p.reserved) && <DataRow label="Reserved for pickup">{p.reserved}</DataRow>}
      <DataRow label={t('Buy')}>{p.suggested}</DataRow>
      {p.watch && (
        <span className="label positive">
          <i className="watch-mark" />
          {t('Tracking')}
        </span>
      )}
      <p className="small">
        Tracking adjusts the list as stock changes. No order goes to a supplier.
      </p>
      <Suggest item={p} />
      <form
        className="row"
        onSubmit={(e) => {
          e.preventDefault()
          review({ type: 'buy', item: p.id, qty: fieldData(e.currentTarget).number('qty')! })
        }}
      >
        <Field
          className="input"
          label="Set quantity once"
          type="number"
          min={0}
          step={1}
          inputMode="numeric"
          name="qty"
          required
          defaultValue={entry?.qty ?? p.suggested}
        />
        <button className="alt align-bottom">{t('Edit')}</button>
        {entry && (
          <button
            type="button"
            className="link align-bottom"
            onClick={() => review({ type: 'buy', item: p.id, qty: 0 })}
          >
            Remove
          </button>
        )}
      </form>
    </>
  )
}

export function Inventory({ route }: { route: InventoryRoute }) {
  const { shop, open } = useCounter(),
    { t } = useWords()
  const { page, id } = route
  const p = shop.products.find((p) => p.id === id)
  if (page === 'new') return <ProductForm requested={id} product={route.product} />
  if (page === 'edit' && p) return <ProductForm item={p} />
  if (page === 'receive' && p) return <Receive item={p} received={route.received} />
  if (page === 'item' && p) return <ProductDetails item={p} />
  if (page === 'why' && p) return <BuyItem item={p} />
  const batches = shop.products
    .flatMap((product) => product.batches.filter((b) => b.qty > 0).map((b) => ({ ...b, product })))
    .sort((a, b) => (a.expiry || 'z').localeCompare(b.expiry || 'z'))
  return (
    <>
      <Title
        action={
          <button className="link" onClick={() => open('new')}>
            <Icon name="add" size={17} />
            {t('New item')}
          </button>
        }
      >
        {t('Stock')}
      </Title>
      <Options
        choices={[
          ['stock', t('Stock')],
          ['expiry', t('Expiry')],
          ['buy', t('Buy list')],
        ]}
        value={page}
        onChange={(choice) => open(choice)}
      />
      {page === 'stock' && <Catalogue stock />}
      {page === 'expiry' && (
        <div>
          {batches.map(({ product: p, qty, expiry }, index) => (
            <Entry
              key={index}
              icon={<ProductPhoto sku={p.id} photo={p.photo} name={p.name} />}
              title={t(p.name) + ' · ' + qty}
              description={[p.shelf, p.unit].filter(Boolean).join(' · ')}
              end={
                expiry ? (
                  <span className={expiry < shop.today ? 'error' : ''}>
                    {expiry < shop.today ? 'Expired · ' : ''}
                    {formatDate(expiry)}
                  </span>
                ) : (
                  'Undated'
                )
              }
              onClick={() => open('item', p.id)}
            />
          ))}
          {!batches.length && <p className="small">No batches on hand.</p>}
        </div>
      )}
      {page === 'buy' && (
        <>
          <p className="small">Your list only. No orders are sent.</p>
          <div>
            {shop.buy.map((b) => (
              <Entry
                key={b.id}
                icon={
                  <ProductPhoto
                    sku={b.id}
                    photo={shop.products.find((product) => product.id === b.id)?.photo}
                    name={b.name}
                  />
                }
                title={t(b.name)}
                description={b.watch ? t('Tracking') : t('Once')}
                end={b.qty}
                onClick={() => open('why', b.id)}
              />
            ))}
            {!shop.buy.length && <p className="noterow">Your buy list is empty.</p>}
          </div>
          <h3 className="bold">Restock suggestions</h3>
          <div>
            {shop.products
              .filter((p) => p.suggested > 0 && !shop.buy.some((b) => b.id === p.id))
              .map((p) => (
                <Entry
                  key={p.id}
                  title={t(p.name)}
                  description={p.reason}
                  end={'+' + p.suggested}
                  onClick={() => open('why', p.id)}
                />
              ))}
          </div>
          <button className="link" onClick={() => open('stock')}>
            Choose from all stock <Icon name="arr" size={16} />
          </button>
        </>
      )}
    </>
  )
}
