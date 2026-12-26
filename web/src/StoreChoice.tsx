import { useRef, useState } from 'react'
import { Icon } from './Art'
import { useWords } from './ui'
import { message, request, setStore } from './api'
import type { Listing } from './market'
export const findStores = () => request<Listing[]>('stores')

export function StoreChoice({ name, disabled }: { name: string; disabled: boolean }) {
  const { t } = useWords()
  const dialog = useRef<HTMLDialogElement>(null)
  const [stores, set] = useState<Listing[]>([])
  const [error, fail] = useState('')
  function open() {
    dialog.current?.showModal()
    fail('')
    if (!stores.length)
      void findStores()
        .then(set)
        .catch((e) => fail(message(e)))
  }
  return (
    <>
      <button className="store-choice" onClick={open} disabled={disabled}>
        <Icon name="store" size={15} />
        {name}
        <Icon name="down" size={14} />
      </button>
      <dialog
        onKeyDown={(e) => e.stopPropagation()}
        ref={dialog}
        className="store-menu"
        aria-label={t('Choose a store')}
      >
        <div className="market-heading">
          <h2>{t('Choose a store')}</h2>
          <button
            className="round"
            aria-label={t('Cancel')}
            onClick={() => dialog.current?.close()}
          >
            <Icon name="x" />
          </button>
        </div>
        {error && <p role="alert">{error}</p>}
        {!error && !stores.length && <p>{t('Loading…')}</p>}
        {stores.map((s) => (
          <button
            className="store-pick"
            key={s.key}
            aria-pressed={name === s.name}
            onClick={() => {
              dialog.current?.close()
              if (name === s.name) return
              setStore(s.key)
              history.replaceState(null, '', '/#shopkeeper')
              location.reload()
            }}
          >
            {s.name}
            <Icon name={name === s.name ? 'tick' : 'go'} />
          </button>
        ))}
      </dialog>
    </>
  )
}
