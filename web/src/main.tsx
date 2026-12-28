import { useState, useEffect } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource/noto-sans-meetei-mayek/meetei-mayek-400.css'
import '@fontsource/noto-sans-ol-chiki/ol-chiki-400.css'
import './shared/design.css'
import './counter/counter.css'
import './customer/market.css'
import './counter/assistant-home.css'
import { Landing, type View } from './Storefront'
import { Customer } from './customer/Customer'
import { OfflineNotes } from './counter/Offline'
import { identifyCounter } from './shared/counterSession'
import { Counter } from './counter/Counter'
import { joinCustomer } from './orders/Invite'
import { locales } from './shared/languages'
import { LanguageSettings } from './shared/Preferences'
import { account, initIdentity, prepareIdentity, paired, leaveDemo, message, refresh, inCloud } from './shared/api'
import { Bird } from './shared/Art'
import type { Shop } from './shared/model'
import { Language, useWords } from './shared/ui'

function readLanguage() {
  try {
    const saved = localStorage.getItem('tinkili-display') || 'en'
    return Object.hasOwn(locales, saved) ? locales[saved] : locales.en
  } catch {
    return locales.en
  }
}
function destination(): View | 'join' {
  const hash = location.hash.slice(1)
  if (hash.startsWith('join=')) return 'join'
  if (paired() || hash.startsWith('customer/')) return 'customer'
  if (hash === 'shopkeeper' || hash === 'customer' || hash === 'orders') return hash
  return 'start'
}
function App() {
  const [language, switchLanguage] = useState(readLanguage)
  return (
    <Language.Provider value={language}>
      <LanguageSettings language={language} switchLanguage={switchLanguage}>
        <Routes switchLanguage={switchLanguage} />
      </LanguageSettings>
    </Language.Provider>
  )
}
function Routes({ switchLanguage }: { switchLanguage: (language: typeof locales.en) => void }) {
  const [view, setView] = useState(destination)
  const [shop, set] = useState<Shop>()
  const [ready, setReady] = useState(false)
  const [error, failed] = useState('')
  const { t } = useWords()
  function go(next: View) {
    const role = paired() ? 'customer' : next
    history.pushState(null, '', role === 'start' ? '/' : '/#' + role)
    setView(role)
  }
  function change() {
    setView(destination())
  }
  useEffect(() => {
    window.addEventListener('hashchange', change)
    window.addEventListener('popstate', change)
    return () => {
      window.removeEventListener('hashchange', change)
      window.removeEventListener('popstate', change)
    }
  }, [])
  useEffect(() => {
    let live = true
    set(undefined)
    setReady(false)
    failed('')
    document.title =
      view === 'customer'
        ? 'Tinkili · Shop groceries'
        : view === 'start'
          ? 'Tinkili'
          : 'Tinkili · Counter'
    if (view === 'start') {
      void prepareIdentity().catch(() => {})
      return
    }
    async function load() {
      if (view === 'join') {
        const token = location.hash.slice('#join='.length)
        history.replaceState(null, '', '/#customer')
        await initIdentity()
        if (!live) return
        await joinCustomer(token)
        if (live) setView('customer')
        return
      }
      await initIdentity()
      if (!live) return
      if (view === 'customer') setReady(true)
      else if (paired()) setView('customer')
      else {
        const next = await refresh()
        if (live) { identifyCounter(next.shopId); set(next) }
      }
    }
    load().catch((e) => {
      if (live) failed(message(e))
    })
    return () => {
      live = false
    }
  }, [view])
  if (view === 'start') return <Landing go={go} />
  if ((view === 'shopkeeper' || view === 'orders') && !shop && !navigator.onLine && !paired())
    return <main className="startup"><Bird /><OfflineNotes /></main>
  if (view === 'customer' && ready) return <Customer go={go} linked={paired()} />
  if (view !== 'join' && view !== 'customer' && shop)
    return (
      <Counter initial={shop} switchLanguage={switchLanguage} go={go} inbox={view === 'orders'} />
    )
  return (
    <main className="startup">
      <Bird />
      <h2>Tinkili</h2>
      {error ? (
        <>
          <p className="small">{t(error)}</p>
          {view !== 'join' && (
            <button className="action" onClick={() => location.reload()}>
              {t('Try again')}
            </button>
          )}
          {paired() ? (
            <button
              className="link"
              onClick={() =>
                leaveDemo()
                  .then(() => location.replace('/'))
                  .catch((e) => failed(message(e)))
              }
            >
              {t('Leave store')}
            </button>
          ) : (
            <button className="link" onClick={() => go('start')}>
              {t('Back to home')}
            </button>
          )}
          {inCloud() && !paired() && view !== 'join' && (
            <button className="link" onClick={() => account(false)}>
              {t('Sign out')}
            </button>
          )}
        </>
      ) : (
        <p className="small">{t(view === 'join' ? 'Connecting to the store…' : 'Opening Tinkili…')}</p>
      )}
    </main>
  )
}
createRoot(document.getElementById('root')!).render(<App />)
if (import.meta.env.PROD && 'serviceWorker' in navigator)
  void navigator.serviceWorker.register('/sw.js').catch(() => {})
