import type { Wanted, Goods } from '../shared/model'
import { useEffect, useRef, useState } from 'react'
import { Brand, type SwitchView } from '../Storefront'
import { StorePhoto } from './StorePhoto'
import { basketKey, changed, restoreBasket, sameBasket, wanted, type Visit } from './market'
import { Icon } from '../shared/Art'
import { Preferences } from '../shared/Preferences'
import { ProductPhoto, catalogueIndex } from '../shared/ProductPhoto'
import { useWords } from '../shared/ui'
import { fill } from '../shared/shopText'
import { Directory } from './Directory'
import { customerView, isStores, matches, listRequest, requestedCount } from './discovery'
import { ListReview } from './ListReview'
import { leaveDemo, message, setStore } from '../shared/api'
import { money, type Line } from '../shared/model'
import { type Board, type OrderControl, type Quote, useOrders, terminal } from '../orders/orders'
import { OrderList, OrderError } from '../orders/OrderProgress'
import { ShopperVoice, Nearby, type Search } from './ShopperVoice'

type Props = { go: SwitchView; linked: boolean }
type StoreProps = Props & {
  browseStores: (query?: Search, items?: Wanted[]) => void
  initial?: Search
  visit?: Visit
}
type Mode = 'shop' | 'basket' | 'tracking'

function ShopperHeader({ go, linked, busy }: { busy: boolean } & Props) {
  return (
    <header className="market-top">
      <Brand onHome={linked ? undefined : () => go('start')} busy={busy} />
      <Preferences disabled={busy} />
    </header>
  )
}
function Disconnect({ busy }: { busy: boolean }) {
  const { t } = useWords()
  const [error, fail] = useState('')
  return (
    <>
      <button
        className="link"
        disabled={busy}
        onClick={() =>
          leaveDemo()
            .then(() => location.replace('/'))
            .catch((e) => fail(message(e)))
        }
      >
        {t('Leave store')}
        <Icon name="arr" size={17} />
      </button>
      {error && <p className="alert">{error}</p>}
    </>
  )
}
function Stepper({
  product,
  qty,
  update,
}: {
  product: Goods
  qty: number
  update: (newQty: number) => void
}) {
  const { t } = useWords()
  if (!qty)
    return (
      <button
        className="add-good"
        aria-label={t('Add') + ' ' + t(product.name)}
        onClick={() => update(1)}
        disabled={product.qty === 0}
      >
        {product.qty === 0 ? (
          t('Out of stock')
        ) : (
          <>
            <Icon name="add" size={16} />
            {t('Add')}
          </>
        )}
      </button>
    )
  return (
    <div className="units">
      <button aria-label={fill(t('Remove one {item}'), { item: t(product.name) })} onClick={() => update(qty - 1)}>
        <Icon name="minus" size={17} weight={2.2} />
      </button>
      <b>{qty}</b>
      <button
        aria-label={fill(t('Add one {item}'), { item: t(product.name) })}
        onClick={() => update(qty + 1)}
        disabled={qty >= product.qty}
      >
        <Icon name="add" size={17} weight={2.2} />
      </button>
    </div>
  )
}
function ProductView({ p }: { p: Goods }) {
  const { t } = useWords()
  const modal = useRef<HTMLDialogElement>(null)
  const [view, show] = useState(false)
  const image = <ProductPhoto sku={p.id} name={p.name} photo={p.photo} />
  if (!p.photo && catalogueIndex(p.id, p.name) < 0) return <div className="item-pic">{image}</div>
  return (
    <>
      <button
        className="item-pic zoom-photo"
        aria-label={t('Product photo') + ' · ' + t(p.name)}
        onClick={() => {
          show(true)
          modal.current?.showModal()
        }}
      >
        {image}
      </button>
      <dialog
        ref={modal}
        className="photo-viewer"
        onClick={(e) => {
          if (e.target === e.currentTarget) modal.current?.close()
        }}
        onClose={() => show(false)}
        aria-label={t(p.name)}
      >
        <header>
          <strong>{t(p.name)}</strong>
          <button className="round" aria-label={t('Back')} onClick={() => modal.current?.close()}>
            <Icon name="x" />
          </button>
        </header>
        {view && image}
        <p>
          {money(p.price)} / {t(p.unit)}
        </p>
      </dialog>
    </>
  )
}
function GroceryShop({
  board,
  control,
  go,
  linked,
  mode,
  show,
  browseStores,
  initial,
  visit,
}: { board: Board; control: OrderControl; mode: Mode; show: (mode: Mode) => void } & StoreProps) {
  const { t } = useWords()
  const [cart, set] = useState<Line[]>(() => restoreBasket(board.sessionId))
  const [addition, preview] = useState<{ lines: Line[]; result: Line[]; revision: number }>()
  const [offer, propose] = useState(visit?.offer)
  const [wording, remember] = useState<string>()
  const replacement = useRef<HTMLDialogElement>(null)
  const [quote, review] = useState<Quote>()
  const [pickupName, setPickupName] = useState('')
  const [query, search] = useState<Search>(initial ?? { text: '' })
  const [voiceError, warn] = useState('')
  const { busy } = control
  const products = board.products
  const availableCount = products.filter((p) => p.qty).length
  const subtotal =
    cart.reduce(
      (sum, l) =>
        sum + Math.round(100 * (products.find((p) => p.id === l.item)?.price ?? 0)) * l.qty,
      0,
    ) / 100
  const count = cart.reduce((sum, l) => sum + l.qty, 0)
  const orders = board.orders.filter((o) => !terminal(o)).length
  function change(lines: Line[], proof?: string) {
    remember(proof)
    review(undefined)
    warn('')
    set(lines)
    control.clearError()
    try {
      sessionStorage.setItem(basketKey(board.sessionId), JSON.stringify(lines))
    } catch {}
  }
  function acceptOffer() {
    if (!offer) return
    if (changed(offer, board.sessionId, products)) {
      propose(undefined)
      browseStores(undefined, offer.items)
      return
    }
    change(offer.items.map(({ item, qty }) => ({ item, qty })), visit?.wording)
    try {
      if (visit?.draftKey) sessionStorage.removeItem(visit.draftKey)
    } catch {}
    propose(undefined)
    show('basket')
  }
  useEffect(() => {
    if (!offer) return
    if (
      changed(offer, board.sessionId, products) ||
      (cart.length && !sameBasket(cart, offer.items))
    ) {
      replacement.current?.showModal()
    } else acceptOffer()
  }, [offer])
  function compareCart() {
    const lines: Wanted[] = []
    for (const row of cart) {
      const product = products.find((p) => p.id === row.item)
      if (!product) return
      lines.push(wanted(product, row.qty))
    }
    browseStores(undefined, lines)
  }
  function addLines(lines: Line[], existing: Line[], proof?: string) {
    preview(undefined)
    const result = cart.map((l) => ({ ...l }))
    for (const line of lines) {
      const p = products.find((p) => p.id === line.item)
      const accumulated = result.find((l) => l.item === line.item)
      if (!p || line.qty + (accumulated?.qty ?? 0) > p.qty) {
        warn(
          !p
            ? t('That product is unavailable. Please choose another item.')
            : fill(t('Only {count} {item} available. Your basket already has {basket}.'), {
                count: p.qty,
                item: t(p.name),
                basket: accumulated?.qty ?? 0,
              }),
        )
        return
      }
      if (accumulated) accumulated.qty += line.qty
      else result.push({ ...line })
    }
    if (result.length > 25 || result.some((l) => l.qty > 1000000)) {
      warn(t('Check your list'))
      return
    }
    if (lines.some((line) => existing.some((l) => l.item === line.item))) {
      preview({ lines, result, revision: board.revision })
      return
    }
    change(result, cart.length ? undefined : proof)
    show('basket')
  }
  function describe(lines: Line[]) {
    return lines.map((l) => {
      const p = products.find((p) => p.id === l.item)
      return p ? wanted(p, l.qty) : { ...l, name: 'Remove unavailable item', unit: 'item' }
    })
  }
  function update(item: string, qty: number) {
    if (busy) return
    const rest = cart.filter((l) => l.item !== item)
    change(
      qty === 0
        ? rest
        : cart.some((l) => l.item === item)
          ? cart.map((l) => (l.item === item ? { item, qty } : l))
          : [...cart, { item, qty }],
    )
  }
  const nearby = isStores(query.text)
  const filtered = matches(products, query.text)
  const shown = (nearby && !filtered.length) || listRequest(query.text, products) ? products : filtered
  async function check() {
    const result = await control.quote(cart)
    if (result) {
      review(result)
      show('basket')
    }
  }
  async function place() {
    if (!quote) return
    const response = await control.submit('order', undefined, {
      quote,
      wording,
      pickupName: pickupName.trim() || undefined,
    })
    if (response) {
      change([])
      show('tracking')
    } else review(undefined)
  }
  function browse() {
    show('shop')
    review(undefined)
  }
  const card = (
    <aside className="basket-panel" aria-label={t('Your basket')}>
      <div className="market-heading">
        <h2>{t(quote ? 'Review order' : 'Your basket')}</h2>
        {mode === 'basket' ? (
          <button className="link" onClick={browse} disabled={busy}>
            <Icon name="pen" size={16} />
            {t('Edit basket')}
          </button>
        ) : (
          <Icon name="basket" />
        )}
      </div>
      {!quote && (
        <div className="basket-shop">
          <StorePhoto store={board.storeKey} />
          <strong>{board.store}</strong>
          {!linked &&
            cart.length > 0 &&
            cart.every((row) => products.some((p) => p.id === row.item)) && (
              <button className="link" disabled={busy} onClick={compareCart}>
                {t('Compare shops')}
              </button>
            )}
        </div>
      )}
      {quote && (
        <>
          <p className="order-explanation">
            {board.store} · {t('Pay after the shop accepts.')}
            {linked && ' ' + t('Use this browser to retrieve your order and PIN.')}
          </p>
          <label className="pickup-name">
            {t('Pickup name (optional)')}
            <input
              autoComplete="name"
              maxLength={60}
              placeholder={board.customer}
              value={pickupName}
              onChange={(event) => setPickupName(event.target.value)}
            />
          </label>
        </>
      )}
      {!cart.length ? (
        <div className="empty-basket">
          <Icon name="basket" size={38} />
          <b>{t('Your basket is empty')}</b>
          <p>{t('Add an item to start a pickup order.')}</p>
          {mode === 'basket' && (
            <button className="alt" onClick={browse}>
              {t('Shop groceries')}
            </button>
          )}
        </div>
      ) : (
        <>
          <div className="basket-lines">
            {(quote?.items ?? cart).map((line) => {
              const p = products.find((p) => p.id === line.item)
              const priced = quote?.items.find((q) => q.item === line.item)
              if (!p)
                return (
                  <button key={line.item} className="link" onClick={() => update(line.item, 0)}>
                    {t('Remove unavailable item')}
                  </button>
                )
              return (
                <div key={line.item} className="quote-row">
                  <ProductPhoto sku={p.id} name={p.name} photo={p.photo} />
                  <div className="grow">
                    <b>{t(p.name)}</b>
                    <small>
                      {line.qty} × {money(priced?.price ?? p.price)} · {t(p.unit)}
                    </small>
                    {!quote && (
                      <Stepper product={p} qty={line.qty} update={(qty) => update(p.id, qty)} />
                    )}
                  </div>
                  <b>{money((priced?.price ?? p.price) * line.qty)}</b>
                </div>
              )
            })}
          </div>
          <div className="cart-total">
            <span>{t('Total')}</span>
            <strong>{money(quote?.total ?? subtotal)}</strong>
          </div>
          <OrderError control={control} />
          {quote ? (
            <button className="action" disabled={busy} onClick={place}>
              {t(busy ? 'Sending…' : 'Send order')} <Icon name="arr" size={19} />
            </button>
          ) : (
            <button className="action" disabled={busy} onClick={check}>
              {t('Review pickup')} <Icon name="arr" size={19} />
            </button>
          )}
          {!quote && <p className="basket-foot">{t('Pay after the shop accepts.')}</p>}
        </>
      )}
    </aside>
  )
  return (
    <>
      <ShopperHeader go={go} linked={linked} busy={busy} />
      {addition && (
        <ListReview
          before={describe(cart)}
          after={describe(addition.result)}
          cancel={() => preview(undefined)}
          accept={() => {
            if (addition.revision === board.revision) addLines(addition.lines, [])
            else {
              preview(undefined)
              warn(t('Prices or availability changed. Review your list.'))
            }
          }}
        />
      )}
      {offer && (
        <dialog
          ref={replacement}
          className="store-menu replace-basket"
          aria-labelledby="replace-title"
          onCancel={() => propose(undefined)}
        >
          <h2 id="replace-title">
            {t(
              changed(offer, board.sessionId, products)
                ? 'Prices or availability changed. Review your list.'
                : 'Replace basket?',
            )}
          </h2>
          <p>
            {board.store} · {money(offer.total)}
          </p>
          <p>{offer.items.map((i) => i.qty + ' × ' + t(i.name)).join(' · ')}</p>
          <button className="action" onClick={acceptOffer}>
            {t(changed(offer, board.sessionId, products) ? 'Check your list' : 'Replace')}
          </button>
          <button className="alt" onClick={() => propose(undefined)}>
            {t('Keep basket')}
          </button>
        </dialog>
      )}
      {!linked && (
        <button className="back-stores" disabled={busy} onClick={() => browseStores()}>
          <Icon name="back" size={17} />
          {t('All stores')}
        </button>
      )}
      <div className="shop-tabs" aria-label={t('Customer views')}>
        <button aria-pressed={mode === 'shop'} onClick={browse} disabled={busy}>
          <Icon name="store" size={18} />
          {t('Groceries')}
        </button>
        <button aria-pressed={mode === 'tracking'} disabled={busy} onClick={() => show('tracking')}>
          <Icon name="receipt" size={18} />
          {t('My orders')}
          {orders > 0 && <span>{orders}</span>}
        </button>
        <button aria-pressed={mode === 'basket'} disabled={busy} onClick={() => show('basket')}>
          <Icon name="basket" size={18} />
          {t('Basket')}
          {count > 0 && <span>{count}</span>}
        </button>
      </div>
      {mode === 'tracking' ? (
        <div className="tracking-view">
          <OrderList control={control} />
          {linked && <Disconnect busy={busy} />}
          <button className="alt" onClick={browse} disabled={busy}>
            {t('Shop groceries')} <Icon name="arr" size={17} />
          </button>
        </div>
      ) : mode === 'basket' ? (
        <div className="checkout-view">{card}</div>
      ) : (
        <div className="store-layout">
          <div className="grocery-dept">
            <section className="shop-hero">
              <div>
                <span>
                  <Icon name="store" size={16} />
                  {t('Pickup only')}
                </span>
                <h1>{board.store}</h1>
                <p>
                  {availableCount} {t(availableCount === 1 ? 'item' : 'items')}
                </p>
              </div>
              <StorePhoto store={board.storeKey} />
            </section>
            <ShopperVoice
              products={products}
              list={control.list}
              dock={{
                left: (
                  <button
                    type="button"
                    className="dock-side"
                    disabled={busy}
                    onClick={() => (linked ? show('tracking') : browseStores())}
                  >
                    <Icon name={linked ? 'receipt' : 'store'} size={21} />
                    {t(linked ? 'My orders' : 'Stores')}
                  </button>
                ),
                right: (
                  <button
                    type="button"
                    className="dock-side"
                    disabled={busy}
                    onClick={() => show('basket')}
                    aria-label={t('View basket') + ' · ' + count}
                  >
                    <Icon name="basket" size={22} />
                    {count ? money(subtotal) : t('Basket')}
                    {count > 0 && <b>{count}</b>}
                  </button>
                ),
              }}
              busy={busy}
              add={addLines}
              query={query}
              search={search}
              basket={cart}
              submit={(q) => {
                const target = customerView(q.text)
                if (target) {
                  search({ text: '' })
                  show(target)
                } else if (isStores(q.text) && !linked) browseStores(q)
              }}
            />
            {nearby && <Nearby />}
            {voiceError && (
              <p className="alert" role="alert">
                {t(voiceError)}
              </p>
            )}
            <div className="market-heading">
              <h2>
                {t(
                  query.text && !nearby && !listRequest(query.text, products)
                    ? 'Search results'
                    : 'Everyday groceries',
                )}
              </h2>
              {query.text && (
                <button className="link" onClick={() => search({ text: '' })}>
                  {t('Show all')}
                </button>
              )}
            </div>
            <div className="goods-grid">
              {shown.map((p, index) => {
                const qty = cart.find((l) => l.item === p.id)?.qty ?? 0
                const requested = requestedCount(query.text, p)
                return (
                  <section key={p.id} className={'grocery good-' + (index % 5)}>
                    <ProductView p={p} />
                    <h3>{t(p.name)}</h3>
                    <div className="good-detail">
                      {t(p.unit)}
                      {p.qty > 0 && (p.qty <= 5 || requested)
                        ? ' · ' + p.qty + ' ' + t('left')
                        : ''}
                      {requested && requested <= p.qty && (
                        <bdi>
                          {' '}
                          · {requested} × {money(p.price)} = {money(p.price * requested)}
                        </bdi>
                      )}
                    </div>
                    <div className="product-action">
                      <b>{money(p.price)}</b>
                      <Stepper product={p} qty={qty} update={(qty) => update(p.id, qty)} />
                    </div>
                  </section>
                )
              })}
            </div>
            {!shown.length && <p className="noterow">{t('No matching items')}</p>}
          </div>
          {card}
        </div>
      )}
    </>
  )
}

function Store({ go, linked, browseStores, initial, visit }: StoreProps) {
  const { t } = useWords()
  const [mode, select] = useState<Mode>()
  const control = useOrders('shopper', mode === 'tracking' || mode === undefined)
  const { board } = control
  useEffect(() => {
    if (board && mode === undefined) {
      let previous = ''
      try {
        previous = sessionStorage.getItem('tinkili-mode-' + board.sessionId) || ''
      } catch {}
      select(
        visit?.mode ??
          (!initial && (previous === 'tracking' || board.orders.some((o) => !terminal(o)))
            ? 'tracking'
            : 'shop'),
      )
    }
  }, [board, mode])
  function show(view: Mode) {
    select(view)
    control.clearError()
    if (view === 'tracking' || view === 'shop') control.sync()
    try {
      sessionStorage.setItem('tinkili-mode-' + board?.sessionId, view)
    } catch {}
    document.getElementById('root')?.scrollTo(0, 0)
  }
  return (
    <main id="market">
      <div className="market-wrap">
        {board && mode ? (
          <GroceryShop
            key={board.sessionId}
            board={board}
            mode={mode}
            show={show}
            control={control}
            go={go}
            linked={linked}
            browseStores={browseStores}
            initial={initial}
            visit={visit}
          />
        ) : (
          <>
            <ShopperHeader linked={linked} go={go} busy={false} />
            {control.error ? (
              <>
                <OrderError control={control} />
                {linked ? (
                  <Disconnect busy={false} />
                ) : (
                  <button className="link" onClick={() => browseStores()}>
                    {t('All stores')}
                  </button>
                )}
              </>
            ) : (
              <p className="market-wait">{t('Loading…')}</p>
            )}
          </>
        )}
      </div>
    </main>
  )
}

function routeStore() {
  const key = location.hash.match(/^#customer\/([a-z0-9][a-z0-9_-]{0,63})$/)?.[1]
  if (key) setStore(key)
  return key
}
export function Customer({ go, linked }: Props) {
  const [store, select] = useState(() => (linked ? 'invited' : routeStore()))
  const [initial, query] = useState<Search>()
  const [visit, setVisit] = useState<Visit>()
  const [compareItems, setCompareItems] = useState<Wanted[]>()
  function navigate(key?: string, q?: Search, target?: Visit, items?: Wanted[]) {
    if (linked) return
    if (key) setStore(key)
    history.pushState(null, '', key ? '#customer/' + key : '#customer')
    query(q)
    setVisit(target)
    setCompareItems(items)
    select(key)
    document.getElementById('root')?.scrollTo(0, 0)
  }
  useEffect(() => {
    if (linked) return
    function read() {
      query(undefined)
      setVisit(undefined)
      setCompareItems(undefined)
      select(routeStore())
      document.getElementById('root')?.scrollTo(0, 0)
    }
    window.addEventListener('popstate', read)
    window.addEventListener('hashchange', read)
    return () => {
      window.removeEventListener('popstate', read)
      window.removeEventListener('hashchange', read)
    }
  }, [linked])
  if (!store)
    return <Directory go={go} openStore={navigate} initial={initial} compareItems={compareItems} />
  return (
    <Store
      key={store}
      go={go}
      linked={linked}
      visit={visit}
      browseStores={(q, items) => navigate(undefined, q, undefined, items)}
      initial={initial}
    />
  )
}
