import { useRef, useState } from 'react'
import { QRCodeSVG } from 'qrcode.react'
import { Icon } from '../shared/Art'
import { request, savePairing, message } from '../shared/api'
import { useWords } from '../shared/ui'
import { fill } from '../shared/shopText'
import './invite.css'

export async function joinCustomer(token: string) {
  const data = await request<{ shopId: string }>('join', { token })
  savePairing(data.shopId)
}

export function Invite({ storeName }: { storeName?: string | null }) {
  const [name, editName] = useState(storeName || '')
  const dialog = useRef<HTMLDialogElement>(null)
  const [link, setLink] = useState('')
  const [notice, show] = useState('')
  const [busy, setBusy] = useState(false)
  const [connected, connect] = useState(0)
  const { t } = useWords()
  async function issue() {
    if (busy) return
    setLink('')
    show('')
    setBusy(true)
    if (!dialog.current?.open) dialog.current?.showModal()
    try {
      const data = await request<{ token: string; connected: number }>('invite', storeName === undefined ? {} : { storeName: name.trim() })
      setLink(location.origin + '/#join=' + data.token)
      connect(data.connected)
    } catch (e) {
      show(message(e))
    } finally {
      setBusy(false)
    }
  }
  async function copy() {
    try {
      await navigator.clipboard.writeText(link)
      show('Copied. Open the link in another browser.')
    } catch {
      dialog.current?.querySelector('input')?.select()
      show('Select and copy the link above.')
    }
  }
  async function revoke(all: boolean) {
    setBusy(true)
    try {
      await request(all ? 'disconnect' : 'cancel-invite', {})
      setLink('')
      if (all) connect(0)
      show(all ? 'Customer access removed.' : 'Unused link cancelled.')
    } catch (e) {
      show(message(e))
    } finally {
      setBusy(false)
    }
  }
  const local = ['localhost', '127.0.0.1'].includes(location.hostname)
  return (
    <>
      {storeName !== undefined && (
        <label className="tk-public-name">
          {t('Shop name for customers')}
          <input maxLength={60} value={name} disabled={busy} onChange={e => editName(e.target.value)} />
        </label>
      )}
      <button className="alt tk-invite" onClick={issue} disabled={busy || (storeName !== undefined && !name.trim())}>
        <Icon name="store" size={18} /> {t('Connect customer')}
      </button>
      <dialog
        className="tk-pair"
        ref={dialog}
        aria-labelledby="tk-link-title"
        onClose={() => setLink('')}
      >
        <div className="tk-invite-content">
          <div className="tk-invite-header">
            <h2 id="tk-link-title">{t('Connect a customer')}</h2>
            <button aria-label={t('Close customer link')} onClick={() => dialog.current?.close()}>
              ×
            </button>
          </div>
          {busy ? (
            <p role="status">{t('Updating access…')}</p>
          ) : (
            link && (
              <>
                <p>
                  {t(
                    local
                      ? 'Open this link in a private window on this computer.'
                      : 'Scan with another phone, or open this link in another browser.',
                  )}
                </p>
                {!local && (
                  <QRCodeSVG
                    value={link}
                    size={178}
                    marginSize={3}
                    level="M"
                    title={t('Open the customer shop')}
                    fgColor="#131533"
                  />
                )}
                <p className="small">
                  {t('One use within 10 minutes. Each customer sees only the catalogue and their own orders.')}
                </p>
                {connected > 0 && (
                  <p className="small">
                    {fill(t('{count} connected · Use this link for the next customer.'), { count: connected })}
                  </p>
                )}
                <input
                  aria-label={t('Private customer link')}
                  value={link}
                  readOnly
                  onFocus={(e) => e.target.select()}
                />
                <button className="action" onClick={copy}>
                  {t('Copy customer link')}
                </button>
              </>
            )
          )}
          {notice && (
            <p className="small" role="status">
              {t(notice)}
            </p>
          )}
          {link && !busy && (
            <button className="link" onClick={() => revoke(false)}>
              {t('Cancel unused link')}
            </button>
          )}
          {connected > 0 && !busy && (
            <button
              className="link"
              onClick={() => {
                if (
                  window.confirm(
                    t('Disconnect all customers? They will need new links to see their orders and pickup PINs.'),
                  )
                )
                  void revoke(true)
              }}
            >
              {t('Disconnect all customers')}
            </button>
          )}
          {!link && !busy && (
            <button className="alt" onClick={issue}>
              {t('Create a new link')}
            </button>
          )}
        </div>
      </dialog>
    </>
  )
}
