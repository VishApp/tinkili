import { useEffect, useRef } from 'react'
import type { Wanted } from '../shared/model'
import { useWords } from '../shared/ui'
import { identity } from './market'

export function ListReview({
  before,
  after,
  accept,
  cancel,
  replacing = false,
}: {
  before: Wanted[]
  after: Wanted[]
  accept: () => void
  cancel: () => void
  replacing?: boolean
}) {
  const { t } = useWords()
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    dialog.current?.showModal()
  }, [])
  const changes = new Map([...before, ...after].map((row) => [identity(row), row]))
  return (
    <dialog
      ref={dialog}
      className="store-menu replace-basket"
      onCancel={cancel}
      aria-label={t('Review changes')}
    >
      <h2>{t('Review changes')}</h2>
      {[...changes].map(([id, row]) => {
        const old = before.find((item) => identity(item) === id)?.qty ?? 0
        const next = after.find((item) => identity(item) === id)?.qty ?? 0
        return (
          <p key={id}>
            {t(row.name)} · {t(row.unit)} ·{' '}
            <bdi>
              {old} → {next}
            </bdi>
          </p>
        )
      })}
      <button className="alt" onClick={cancel}>
        {t('Cancel')}
      </button>
      <button className="action" onClick={accept}>
        {t(replacing ? 'Replace' : 'Add')}
      </button>
    </dialog>
  )
}
