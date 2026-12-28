import type { Listing, Wanted } from '../shared/model'
import { useEffect, useState, type ReactNode } from 'react'
import { Brand, type SwitchView } from '../Storefront'
import { Preferences } from '../shared/Preferences'
import { message } from '../shared/api'
import { Icon } from '../shared/Art'
import { useWords } from '../shared/ui'
import { fill } from '../shared/shopText'
import { money } from '../shared/model'
import { findStores } from '../shared/StoreChoice'
import {
  customerView,
  isStores,
  matches,
  requestedCount,
  sameName,
  comparisonText,
} from './discovery'
import { ListReview } from './ListReview'
import { Nearby, ShopperVoice, type Search } from './ShopperVoice'
import { ProductPhoto } from '../shared/ProductPhoto'
import { StorePhoto } from './StorePhoto'
import {
  combine,
  readList,
  compare,
  identity,
  lookup,
  restoreBasket,
  shelf,
  suggestion,
  wanted,
  type Match,
  type Visit,
} from './market'
import './directory.css'

type View = 'market' | 'shops' | 'saved' | 'items' | 'compare' | 'baskets' | 'orders'
type Props = {
  go: SwitchView
  openStore: (key: string, q?: Search, visit?: Visit) => void
  initial?: Search
  compareItems?: Wanted[]
}
function Heading({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="aisle-heading">
      <h2>{children}</h2>
      {action}
    </div>
  )
}
function Photo({ shop, row }: { shop: Listing; row: Wanted }) {
  const p = lookup(shop.products, row)
  return <ProductPhoto sku={row.item} catalogue={shop.key} name={row.name} photo={p?.photo} />
}
function QuickBasket({
  match,
  repeat,
  select,
}: {
  match: Match
  repeat: boolean
  select: () => void
}) {
  const { t } = useWords()
  const { shop, items, total } = match
  return (
    <section className="quick-basket">
      <div>
        <small>
          <Icon name={repeat ? 'history' : 'basket'} size={16} />
          {t(repeat ? 'Buy again' : 'Everyday picks')}
        </small>
        <h2>
          {items
            .slice(0, 2)
            .map((i) => i.qty + ' × ' + t(i.name))
            .join(' + ')}
          {items.length > 2 ? ' + ' + (items.length - 2) : ''}
        </h2>
        <span>{shop.name}</span>
        <button onClick={select}>
          {t('Add all')} · {money(total)}
          <Icon name="add" size={16} />
        </button>
      </div>
      <div className="combo-pics" aria-hidden="true">
        {items
          .slice(0, 2)
          .reverse()
          .map((i) => (
            <Photo key={i.item} shop={shop} row={i} />
          ))}
      </div>
    </section>
  )
}

function CompareShops({
  shops,
  items,
  update,
  choose,
  extend,
  refresh,
}: {
  shops: Listing[]
  items: Wanted[]
  update: (items: Wanted[]) => void
  choose: (offer: Match) => void
  extend: () => void
  refresh: () => void
}) {
  const { t } = useWords()
  const offers = compare(shops, items)
  function step(index: number, delta: number) {
    update(
      items
        .map((row, i) => (i === index ? { ...row, qty: row.qty + delta } : row))
        .filter((row) => row.qty > 0),
    )
  }
  return (
    <section className="comparison">
      <Heading
        action={
          <button onClick={extend} disabled={items.length >= 25}>
            <Icon name="add" size={16} />
            {t('Add items')}
          </button>
        }
      >
        {t('Your list')}
      </Heading>
      <div className="compare-lines">
        {items.map((row, index) => {
          const source = offers[0]?.shop ?? shops.find((s) => lookup(s.products, row))
          return (
            <div key={identity(row)} className="compare-row">
              {source && <Photo shop={source} row={row} />}
              <span className="grow">
                <strong>{t(row.name)}</strong>
                <small>{t(row.unit)}</small>
              </span>
              <div className="units">
                <button aria-label={fill(t('Remove one {item}'), { item: t(row.name) })} onClick={() => step(index, -1)}>
                  <Icon name="minus" size={17} />
                </button>
                <b>{row.qty}</b>
                <button
                  aria-label={fill(t('Add one {item}'), { item: t(row.name) })}
                  disabled={row.qty >= 1000000}
                  onClick={() => step(index, 1)}
                >
                  <Icon name="add" size={17} />
                </button>
              </div>
            </div>
          )
        })}
      </div>
      <Heading action={<button onClick={refresh}>{t('Refresh')}</button>}>
        {t('Compare shops')}
      </Heading>
      <div className="offer-list" aria-live="polite">
        {!offers.length && <p className="no-result">{t('No shop has the full list in stock.')}</p>}
        {offers.map((offer, index) => (
          <button
            className="shop-tile offer"
            key={offer.shop.key}
            aria-label={offer.shop.name}
            aria-description={money(offer.total)}
            onClick={() => choose(offer)}
          >
            <StorePhoto store={offer.shop.key} />
            <span className="grow shop-summary">
              <small>
                <Icon size={14} name={index === 0 && offers.length > 1 ? 'tag' : 'tick'} />
                {t(index === 0 && offers.length > 1 ? 'Lowest total' : 'In stock')}
              </small>
              <strong>{offer.shop.name}</strong>
              <span>
                {items.length === 1
                  ? money(lookup(offer.shop.products, items[0])!.price) + ' / ' + t(items[0].unit)
                  : items.length <= 3
                    ? items
                        .map((i) => i.qty + ' × ' + money(lookup(offer.shop.products, i)!.price))
                        .join(' + ')
                    : t('Pickup only')}
              </span>
            </span>
            <b>{money(offer.total)}</b>
            <Icon name="go" size={17} />
          </button>
        ))}
      </div>
    </section>
  )
}

export function Directory({ go, openStore, initial, compareItems }: Props) {
  const { t, english } = useWords()
  const [query, search] = useState<Search>(initial ?? { text: '' })
  const [rows, write] = useState<Wanted[]>(compareItems ?? [])
  const [wording, remember] = useState<Record<string, string>>()
  const [proposal, preview] = useState<{ next: Wanted[]; replacing: boolean }>()
  const [view, setView] = useState<View>(compareItems?.length ? 'compare' : 'market')
  const [shops, put] = useState<Listing[]>()
  const [error, fail] = useState('')
  const [updating, setUpdating] = useState(false)
  const [refresh, again] = useState(0)
  const [favorites, favorite] = useState<string[]>([])
  useEffect(() => {
    let live = true
    fail('')
    setUpdating(true)
    void findStores()
      .then((data) => {
        if (!live) return
        if (!shops && !compareItems?.length && data[0])
          write(readList('tk-list-' + data[0].sessionId))
        put(data)
        try {
          favorite(
            data
              .filter((s) => localStorage.getItem('tk-favorite-' + s.sessionId) === '1')
              .map((s) => s.key),
          )
        } catch {}
      })
      .catch((e) => {
        if (live) fail(message(e))
      })
      .finally(() => {
        if (live) setUpdating(false)
      })
    return () => {
      live = false
    }
  }, [refresh])
  const draftKey = shops?.[0] && 'tk-list-' + shops[0].sessionId
  useEffect(() => {
    if (!draftKey) return
    try {
      if (rows.length) sessionStorage.setItem(draftKey, JSON.stringify(rows))
      else sessionStorage.removeItem(draftKey)
    } catch {}
  }, [draftKey, rows])
  function toggle(shop: Listing) {
    const saved = favorites.includes(shop.key)
    favorite(saved ? favorites.filter((key) => key !== shop.key) : [...favorites, shop.key])
    try {
      if (saved) localStorage.removeItem('tk-favorite-' + shop.sessionId)
      else localStorage.setItem('tk-favorite-' + shop.sessionId, '1')
    } catch {}
  }
  function page(next: View) {
    setView(next)
    search({ text: '' })
    document.getElementById('root')?.scrollTo(0, 0)
  }
  function draft(next: Wanted[], proof?: Record<string, string>) {
    remember(proof)
    write(next)
    page(next.length ? 'compare' : 'items')
  }
  const q = query.text.trim()
  const nearby = isStores(q) || q === t('Nearby stores')
  const directory = shops ?? []
  const products = directory.flatMap((s) => s.products)
  const listing = comparisonText(q, products)
  const goods = shelf(directory)
  const feature = suggestion(directory)
  const baskets = directory
    .map((shop) => ({ shop, lines: restoreBasket(shop.sessionId) }))
    .filter((b) => b.lines.length)
  const active = directory.filter((shop) => shop.active > 0)
  const matched = new Set(q ? matches(products, q) : [])
  const results = directory.map((shop) => ({
    shop,
    products: shop.products.filter((p) => matched.has(p)),
    named: !!q && sameName(shop.name, q),
  }))
  const named = results.some((r) => r.named)
  const focused = results.some((r) => r.named || r.products.length)
  const visible = results
    .filter((r) =>
      named
        ? r.named && (!matched.size || r.products.length)
        : r.products.length || (!focused && nearby),
    )
    .sort(
      (a, b) =>
        Number(b.named) - Number(a.named) ||
        b.products.length - a.products.length ||
        Number(!a.products[0]?.qty) - Number(!b.products[0]?.qty) ||
        (a.products[0]?.price ?? 0) - (b.products[0]?.price ?? 0),
    )
  function select(offer: Match) {
    openStore(offer.shop.key, undefined, {
      mode: 'basket',
      offer,
      draftKey: offer.items === rows ? draftKey : undefined,
      wording: offer.items === rows ? wording?.[offer.shop.key] : undefined,
    })
  }
  function basket() {
    if (best) return select(best)
    if (baskets.length === 1) return openStore(baskets[0].shop.key, undefined, { mode: 'basket' })
    page('baskets')
  }
  function add(row: Wanted) {
    const next = combine(rows, [row])
    if (!next) return
    if (query.manual) {
      remember(undefined)
      write(next)
    } else draft(next)
  }
  const filteredGoods = q ? goods.filter(({ product }) => matched.has(product)) : goods
  const quantities = query.manual ? new Map(rows.map((r) => [identity(r), r.qty])) : undefined
  function manualGoods() {
    const matched = new Set(filteredGoods)
    return [...filteredGoods, ...goods.filter((item) => !matched.has(item))]
  }
  const grid = (all: boolean, products = filteredGoods) => (
    <div className="item-shelf">
      {products.slice(0, all ? undefined : 4).map(({ shop, product: p }) => (
        <button
          key={identity(p)}
          className="shelf-item"
          disabled={!combine(rows, [wanted(p)])}
          onClick={() => add(wanted(p))}
        >
          <span className="shelf-pic">
            <ProductPhoto sku={p.id} name={p.name} photo={p.photo} catalogue={shop.key} />
          </span>
          <strong>
            {t(p.name)}
            {quantities?.has(identity(p)) && <bdi> × {quantities.get(identity(p))}</bdi>}
          </strong>
          <small>
            {english && t('From') + ' '}
            <bdi>{money(p.price)}</bdi>
            {!english && ' ' + t('From')}
          </small>
        </button>
      ))}
    </div>
  )
  function storeCard(shop: Listing, detailed = false) {
    const stock = shop.products.filter((p) => p.qty)
    const saved = favorites.includes(shop.key)
    return (
      <article key={shop.key} className="store-card">
        <button className="shop-tile" aria-label={shop.name} onClick={() => openStore(shop.key)}>
          <StorePhoto store={shop.key} />
          <span className="shop-summary">
            <strong>
              {shop.name}
              <Icon name="go" size={15} />
            </strong>
            {detailed && (
              <span>
                {stock
                  .slice(0, 3)
                  .map((p) => t(p.name))
                  .join(' · ')}
              </span>
            )}
            <small>
              {detailed
                ? stock.length +
                  ' ' +
                  t(stock.length === 1 ? 'item' : 'items') +
                  ' · ' +
                  t('Pickup only')
                : stock
                    .slice(0, 2)
                    .map((p) => t(p.name))
                    .join(' · ') || t('Out of stock')}
            </small>
          </span>
        </button>
        {detailed && (
          <button
            className="favorite-store"
            aria-pressed={saved}
            aria-label={t(saved ? 'Remove from saved stores' : 'Save store') + ' · ' + shop.name}
            onClick={() => toggle(shop)}
          >
            <Icon name="heart" size={19} />
          </button>
        )}
      </article>
    )
  }
  const home = !q && view === 'market'
  const best = view === 'compare' && !q && !baskets.length ? compare(directory, rows)[0] : undefined
  const badge = baskets.reduce((n, b) => n + b.lines.reduce((m, l) => m + l.qty, 0), 0)
  const storeView = view === 'shops' || view === 'saved'
  return (
    <main id="market" className="directory">
      <div className="market-wrap">
        <header className="market-top">
          <Brand onHome={() => go('start')} />
          <button className="pickup-locator" onClick={() => page('shops')}>
            <Icon name="store" size={17} />
            {t('Pickup only')}
            <Icon name="down" size={15} />
          </button>
          <Preferences />
        </header>
        <ShopperVoice
          products={products}
          query={query}
          search={search}
          submit={({ text }) => {
            const target = customerView(text)
            if (target === 'basket') page('baskets')
            else if (target === 'tracking') page('orders')
            if (document.activeElement instanceof HTMLElement) document.activeElement.blur()
            document.getElementById('root')?.scrollTo(0, 0)
          }}
          onComparison={(res) => {
            const replacing = view !== 'compare' && view !== 'items'
            const next = combine(replacing ? [] : rows, res.items)
            if (!next) throw new Error(t('Check your list'))
            put(res.stores)
            if (
              rows.length &&
              (replacing || res.items.some((i) => rows.some((r) => identity(r) === identity(i))))
            ) {
              preview({ next, replacing })
            } else draft(next, rows.length ? undefined : res.wording)
          }}
          busy={!shops || updating}
          dock={{
            left: (
              <button
                type="button"
                className="dock-side"
                onClick={() => page(storeView && !q ? 'market' : 'shops')}
              >
                <Icon name={storeView && !q ? 'basket' : 'store'} size={21} />
                {t(storeView && !q ? 'Groceries' : 'Stores')}
              </button>
            ),
            right: (
              <button
                type="button"
                className="dock-side"
                onClick={basket}
                aria-label={
                  best
                    ? t('View basket') + ' · ' + best.shop.name + ' · ' + money(best.total)
                    : t('Basket')
                }
              >
                <Icon name="basket" size={22} />
                {best ? money(best.total) : t('Basket')}
                {badge > 0 && <b>{badge}</b>}
              </button>
            ),
          }}
        />
        {proposal && (
          <ListReview
            before={rows}
            after={proposal.next}
            replacing={proposal.replacing}
            cancel={() => {
              preview(undefined)
              page('compare')
            }}
            accept={() => {
              preview(undefined)
              draft(proposal.next)
            }}
          />
        )}
        {!home && (
          <button
            className="market-back"
            onClick={() => page(view === 'items' && rows.length ? 'compare' : 'market')}
          >
            <Icon name="back" size={18} />
            {t(view === 'items' && rows.length ? 'Your list' : 'Shop groceries')}
          </button>
        )}
        {error ? (
          <div className="alert" role="alert">
            {t(error)}
            <button className="link" onClick={() => again((i) => i + 1)}>
              {t('Refresh')}
            </button>
          </div>
        ) : !shops || updating ? (
          <p className="market-wait">{t('Loading…')}</p>
        ) : q ? (
          <section aria-live="polite">
            {nearby && !focused && <Nearby />}
            {listing && query.manual ? (
              <>
                <Heading
                  action={
                    rows.length ? (
                      <button onClick={() => page('compare')}>
                        {t('Your list')} · {rows.reduce((total, row) => total + row.qty, 0)}
                        <Icon name="go" size={16} />
                      </button>
                    ) : undefined
                  }
                >
                  {t('Add to list')}
                </Heading>
                {grid(true, manualGoods())}
              </>
            ) : listing ? (
              <button type="submit" form="market-query" className="list-hint">
                <Icon name="list" size={17} /> {t('Compare shops')} <Icon name="arr" size={17} />
              </button>
            ) : view === 'items' && filteredGoods.length ? (
              <>
                <Heading>{t('Add to list')}</Heading>
                {grid(true)}
              </>
            ) : (
              <>
                <Heading action={<button onClick={() => page('market')}>{t('Show all')}</button>}>
                  {t(nearby && !focused ? 'Stores for pickup' : 'Search results')}
                </Heading>
                {visible.length === 0 ? (
                  <p className="no-result">
                    {t('No matching items')} ·{' '}
                    {t('Search for groceries or ask about prices and availability.')}
                  </p>
                ) : (
                  <div className="result-rows">
                    {visible.map(({ shop, products }) => {
                      const p = products[0]
                      return (
                        <button
                          className="shop-tile result-row"
                          key={shop.key}
                          aria-label={shop.name}
                          onClick={() => openStore(shop.key, products.length ? query : undefined)}
                        >
                          {p ? (
                            <ProductPhoto
                              sku={p.id}
                              catalogue={shop.key}
                              name={p.name}
                              photo={p.photo}
                            />
                          ) : (
                            <StorePhoto store={shop.key} />
                          )}
                          <span className="shop-summary grow">
                            <strong>{shop.name}</strong>
                            {p ? (
                              products.slice(0, 4).map((i) => {
                                const count = requestedCount(q, i)
                                return (
                                  <span key={i.id}>
                                    {t(i.name)} · <b>{money(i.price)}</b> / {t(i.unit)} ·{' '}
                                    {count && i.qty > 0 && count > i.qty
                                      ? i.qty + ' ' + t('left')
                                      : t(i.qty ? 'In stock' : 'Out of stock')}
                                    {count && count <= i.qty && (
                                      <bdi>
                                        {' '}
                                        · {count} × {money(i.price)} = {money(i.price * count)}
                                      </bdi>
                                    )}
                                  </span>
                                )
                              })
                            ) : (
                              <span>
                                {shop.products
                                  .filter((i) => i.qty)
                                  .slice(0, 3)
                                  .map((i) => t(i.name))
                                  .join(' · ')}
                              </span>
                            )}
                          </span>
                          <Icon name="go" size={18} />
                        </button>
                      )
                    })}
                  </div>
                )}
              </>
            )}
          </section>
        ) : view === 'compare' ? (
          <CompareShops
            shops={shops}
            items={rows}
            update={draft}
            choose={select}
            refresh={() => again((i) => i + 1)}
            extend={() => page('items')}
          />
        ) : view === 'items' ? (
          <section>
            <Heading
              action={
                rows.length ? (
                  <button onClick={() => page('compare')}>
                    {t('Your list')}
                    <Icon name="go" size={15} />
                  </button>
                ) : undefined
              }
            >
              {t('Shop by item')}
            </Heading>
            {grid(true)}
          </section>
        ) : view === 'orders' ? (
          <section>
            <Heading>{t('My orders')}</Heading>
            {directory.map((shop) => (
              <button
                key={shop.key}
                className="result-row"
                onClick={() => openStore(shop.key, undefined, { mode: 'tracking' })}
              >
                <StorePhoto store={shop.key} />
                <strong className="grow">{shop.name}</strong>
                {shop.active > 0 && (
                  <span>
                    {t('Active')} · {shop.active}
                  </span>
                )}
                <Icon name="go" size={17} />
              </button>
            ))}
          </section>
        ) : view === 'baskets' ? (
          <section>
            <Heading>{t('Your basket')}</Heading>
            {baskets.length === 0 && !rows.length && (
              <p className="no-result">
                {t('Your basket is empty')} · {t('Add an item to start a pickup order.')}
              </p>
            )}
            {rows.length > 0 && (
              <button className="result-row" onClick={() => page('compare')}>
                <Icon name="list" />
                <span className="grow">{t('Your list')}</span>
                <Icon name="go" />
              </button>
            )}
            {baskets.map(({ shop, lines }) => (
              <button
                className="result-row"
                key={shop.key}
                onClick={() => openStore(shop.key, undefined, { mode: 'basket' })}
              >
                <StorePhoto store={shop.key} />
                <span className="shop-summary grow">
                  <strong>{shop.name}</strong>
                  <span>
                    {lines
                      .map(
                        (l) =>
                          l.qty +
                          ' × ' +
                          t(
                            shop.products.find((p) => p.id === l.item)?.name ??
                              t('Remove unavailable item'),
                          ),
                      )
                      .join(' · ')}
                  </span>
                </span>
                <Icon name="go" size={18} />
              </button>
            ))}
            {!baskets.length && !rows.length && grid(false)}
          </section>
        ) : storeView ? (
          <section className="all-shops">
            <Heading
              action={
                <button onClick={() => page(view === 'saved' ? 'shops' : 'saved')}>
                  <Icon name={view === 'shops' ? 'heart' : 'store'} size={16} />
                  {t(view === 'saved' ? 'All stores' : 'Saved stores')}
                </button>
              }
            >
              {t(view === 'saved' ? 'Saved stores' : 'Stores for pickup')}
            </Heading>
            {view === 'saved' && !favorites.length && (
              <p className="no-result">{t('No saved stores')}</p>
            )}
            <div className="store-grid">
              {directory
                .filter((s) => view !== 'saved' || favorites.includes(s.key))
                .map((s) => storeCard(s, true))}
            </div>
          </section>
        ) : (
          <>
            {active.map((shop) => (
              <button
                className="active-pickup"
                key={shop.key}
                onClick={() => openStore(shop.key, undefined, { mode: 'tracking' })}
              >
                <Icon name="receipt" size={19} />
                <span className="grow">
                  {t('My orders')} · {shop.name}
                </span>
                {shop.active}
                <Icon name="go" size={17} />
              </button>
            ))}
            {rows.length > 0 && (
              <div className="active-pickup">
                <button className="grow" onClick={() => page('compare')}>
                  <Icon name="list" size={18} /> {t('Your list')} · {rows.length}
                  <Icon name="go" size={17} />
                </button>
                <button
                  onClick={() => {
                    remember(undefined)
                    write([])
                  }}
                  aria-label={t('Clear')}
                >
                  <Icon name="x" size={18} />
                </button>
              </div>
            )}
            <div className={'market-feature' + (!feature ? ' lone-shelf' : '')}>
              {feature && <QuickBasket {...feature} select={() => select(feature.match)} />}
              {goods.length > 0 && (
                <section>
                  <Heading
                    action={
                      <button onClick={() => page('items')}>
                        {t('Show all')}
                        <Icon name="go" size={14} />
                      </button>
                    }
                  >
                    {t('Shop by item')}
                  </Heading>
                  {grid(false)}
                </section>
              )}
            </div>
            <Heading
              action={
                <button onClick={() => page('shops')}>
                  {t('All stores')}
                  <Icon name="go" size={14} />
                </button>
              }
            >
              {t('Stores for pickup')}
            </Heading>
            <div className="store-grid">{directory.map((shop) => storeCard(shop))}</div>
          </>
        )}
      </div>
    </main>
  )
}
