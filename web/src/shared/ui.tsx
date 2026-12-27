import { createContext, useContext, type ReactNode, type InputHTMLAttributes } from 'react'
import { Icon, type SymbolName } from './Art'
import type { Shop, Action, Draft, Sale, Tab, Period, Plan } from './model'
import { locales } from './languages'
import { shopText } from './shopText'

export type Screen =
  | 'home'
  | 'stockCheck'
  | 'orders'
  | Tab
  | 'waiting'
  | 'item'
  | 'receive'
  | 'edit'
  | 'buy'
  | 'activity'
  | 'request'
  | 'creditRequest'
  | 'expiry'
  | 'requests'
  | 'outreach'
  | 'insights'
  | 'suppliers'
  | 'pay'
  | 'promise'
  | 'add'
  | 'why'
  | 'new'
  | 'discard'
export type Route = { page: Screen; id?: string; period?: Period; product?: Plan['guide'] }
type Context = {
  shop: Shop
  draft: Draft
  open: (page: Screen, id?: string, period?: Period) => void
  review: (action: Action) => void
  edit: (sale: Sale) => void
  waiting: Draft[]
  choose: (id?: number) => void
  nextCustomer: (remove?: boolean) => void
  hide: boolean
  privacy: () => void
  busy: boolean
  account: (login: boolean) => void
}
export const CounterContext = createContext<Context>(null!)
export const useCounter = () => useContext(CounterContext)
export const Language = createContext(locales.en)
export function useWords() {
  const language = useContext(Language)
  const t = shopText(language.id)
  return { t, english: language.id === 'en', locale: language }
}
export function Title({
  children,
  back = 'home',
  id,
  action,
}: {
  children: ReactNode
  back?: Screen
  id?: string
  action?: ReactNode
}) {
  const { open } = useCounter(),
    { t } = useWords()
  return (
    <div className="row title">
      <h2>{children}</h2>
      {action ?? (
        <button type="button" className="link" onClick={() => open(back, id)}>
          <Icon name="back" size={16} />
          {t('Back')}
        </button>
      )}
    </div>
  )
}
export function Options<T extends string>({
  choices,
  value,
  onChange,
}: {
  choices: Array<[T, string]>
  value: T
  onChange: (choice: T) => void
}) {
  return (
    <div className="mode">
      {choices.map(([id, label]) => (
        <button key={id} type="button" aria-pressed={id === value} onClick={() => onChange(id)}>
          {label}
        </button>
      ))}
    </div>
  )
}
export function Field({
  label,
  ...props
}: InputHTMLAttributes<HTMLInputElement> & { label: ReactNode }) {
  return (
    <label>
      {label}
      <input
        className="input"
        maxLength={100}
        {...(props.type === 'number' ? { min: 0, step: 0.01, inputMode: 'decimal' } : {})}
        {...props}
      />
    </label>
  )
}
export function Entry({
  title,
  description,
  icon,
  onClick,
  end,
}: {
  title: ReactNode
  description?: ReactNode
  icon?: SymbolName | ReactNode
  onClick?: () => void
  end?: ReactNode
}) {
  const body = (
    <>
      {typeof icon === 'string' ? (
        <span className="symbol">
          <Icon name={icon as SymbolName} size={20} />
        </span>
      ) : (
        icon
      )}
      <span className="grow">
        {title}
        {description && <small>{description}</small>}
      </span>
      {end}
    </>
  )
  return onClick ? (
    <button type="button" className="line" onClick={onClick}>
      {body}
      <Icon name="go" size={16} />
    </button>
  ) : (
    <div className="line">{body}</div>
  )
}
export function ReviewButton({
  children,
  disabled = false,
}: {
  children?: ReactNode
  disabled?: boolean
}) {
  const { busy } = useCounter(),
    { t, english } = useWords()
  return (
    <button className="action" type="submit" disabled={busy || disabled}>
      {children ?? (english ? 'Review changes' : t('Done'))}
      <Icon name="arr" size={18} />
    </button>
  )
}
export function DataRow({ label, children }: { label: ReactNode; children: ReactNode }) {
  return (
    <div className="row data">
      <span className="small">{label}</span>
      <b dir="auto">{children}</b>
    </div>
  )
}
export function datalist(kind: 'supplier' | 'customer', shop: Shop) {
  return (
    <datalist id={kind}>
      {shop.accounts
        .filter((a) => a.kind === kind)
        .map((a) => (
          <option key={a.id} value={a.name} />
        ))}
    </datalist>
  )
}
export const fieldData = (form: HTMLFormElement) => {
  const data = new FormData(form)
  const value = (key: string) => String(data.get(key) ?? '').trim()
  const number = (key: string) => (value(key) ? Number(value(key)) : undefined)
  return { value, number }
}
