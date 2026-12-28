import { useState } from 'react'
import { lastSession } from '../shared/counterSession'
import { useWords } from '../shared/ui'

const key = (id: string) => 'tk-local-notes/' + id
type Note = { id: string; text: string }
const limit = 20

function read(shop: string): Note[] {
  try {
    const rows = JSON.parse(sessionStorage.getItem(key(shop)) || '[]')
    if (Array.isArray(rows)) return rows.filter(n =>
      typeof n?.id === 'string' && typeof n?.text === 'string' && n.text.length <= 480)
  } catch {}
  return []
}

export function OfflineNotes({shop, onUse}: {shop?: string; onUse?: (text:string) => boolean}) {
  const id = shop || lastSession()
  const [notes, set] = useState(() => id ? read(id) : [])
  const [error, warn] = useState(false)
  const { t } = useWords()
  const text = notes.find(n => n.id === 'editing')?.text || ''
  const saved = notes.filter(n => n.id !== 'editing')
  function save(next: Note[]) {
    if (!id) return
    set(next)
    try {
      sessionStorage.setItem(key(id), JSON.stringify(next))
      warn(false)
    } catch { warn(true) }
  }
  function remove(note: Note) {
    save(notes.filter(x => x.id !== note.id))
  }
  if (onUse && !notes.length) return null
  return <section className="stack offline-notes">
    <h2>{t(onUse ? 'Offline drafts' : 'Offline')}</h2>
    <p className="small">{t(id ? 'Drafts stay in this tab. Review each one online before saving a sale.' : 'Connect once to open your counter.')}</p>
    {!onUse && id && <>
      <textarea className="input" placeholder={t('Write a bill or stock note')} aria-label={t('Offline draft')}
        maxLength={480} value={text} onChange={e => save(e.target.value
          ? [...saved, { id: 'editing', text: e.target.value }] : saved)} />
      {saved.length >= limit && <p role="status">{t('Remove a draft to make room for another.')}</p>}
      <button className="action" disabled={!text.trim() || saved.length >= limit}
        onClick={() => save([...saved, {id: crypto.randomUUID(), text: text.trim()}])}>{t('Keep draft')}</button>
    </>}
    {error && <p role="alert">{t('Browser storage unavailable. Keep this tab open.')}</p>}
    {(onUse ? notes : saved).map(n => <div key={n.id} className="row">
      <span className="grow" dir="auto">{n.text}</span>
      {onUse && <button className="alt" onClick={() => { if (onUse(n.text)) remove(n) }}>{t('Review draft')}</button>}
      <button className="link" onClick={() => remove(n)}>{t('Remove')}</button>
    </div>)}
    {!onUse && !shop && <button className="alt" onClick={() => location.reload()}>{t('Reconnect')}</button>}
  </section>
}
