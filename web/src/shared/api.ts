import type { Action, Sale, Plan, Shop } from './model'
import type { FirebaseOptions } from '@firebase/app'

export class CounterError extends Error {
  status: number
  constructor(
    status: number,
    message: string,
    readonly refreshCatalogue = false,
    readonly aiLimited = false,
  ) {
    super(message)
    this.status = status
  }
}
type Config = {
  mode: 'local' | 'cloud'
  firebase?: FirebaseOptions
  appCheckKey?: string
  ownerEnabled?: boolean
}
type Identity = {
  headers: () => Promise<Record<string, string>>
  owner: () => Promise<unknown>
  logout: () => Promise<void>
}
let cloud: Identity | undefined
export const inCloud = () => Boolean(cloud)
let allowOwners = false
export const ownerEnabled = () => allowOwners
export async function account(login: boolean) {
  if (!cloud) return
  setStore('lakshmi')
  if (login) await cloud.owner()
  else await cloud.logout()
  location.reload()
}
async function identity(config: Config): Promise<Identity> {
  const [appModule, authModule, checkModule] = await Promise.all([
    import('@firebase/app'),
    import('@firebase/auth'),
    import('@firebase/app-check'),
  ])
  if (!config.firebase || !config.appCheckKey)
    throw new Error('Firebase configuration is incomplete.')
  const app = appModule.getApps()[0] || appModule.initializeApp(config.firebase)
  const check = checkModule.initializeAppCheck(app, {
    provider: new checkModule.ReCaptchaEnterpriseProvider(config.appCheckKey),
    isTokenAutoRefreshEnabled: true,
  })
  const auth = authModule.getAuth(app)
  await auth.authStateReady()
  if (!auth.currentUser) await authModule.signInAnonymously(auth)
  const session = auth.currentUser!
  allowOwners = Boolean(config.ownerEnabled)
  return {
    headers: async () => {
      if (auth.currentUser?.uid !== session.uid)
        throw new Error('This account changed. Reload to reopen the shop.')
      const [id, proof] = await Promise.all([session.getIdToken(), checkModule.getToken(check)])
      return { 'X-Tinkili-Identity': 'Bearer ' + id, 'X-Firebase-AppCheck': proof.token }
    },
    owner: () => authModule.signInWithPopup(auth, new authModule.GoogleAuthProvider()),
    logout: () => authModule.signOut(auth),
  }
}
let catalogue = 'lakshmi'
try {
  const stored = sessionStorage.getItem('tk-store')
  if (stored && ['lakshmi', 'green', 'daily', 'nila'].includes(stored)) catalogue = stored
} catch {}
export function setStore(key: string) {
  catalogue = key
  try {
    sessionStorage.setItem('tk-store', key)
  } catch {}
}
export function shopHeaders(key = catalogue): Record<string, string> {
  const shop = connectedShop()
  if (shop) return { 'X-Tinkili-Shop': shop }
  return key !== 'lakshmi' ? { 'X-Tinkili-Catalogue': key } : {}
}
export async function request<T>(path: string, body?: object, signal?: AbortSignal): Promise<T> {
  const form = body instanceof FormData
  const scope =
    path === 'join' || path === 'config'
      ? {}
      : shopHeaders(path === 'stores' || path === 'stores/list' ? 'lakshmi' : catalogue)
  const headers = path === 'config' ? {} : { ...scope, ...(await cloud?.headers()) }
  if (body && !form) Object.assign(headers, { 'Content-Type': 'application/json' })
  if (signal?.aborted) throw new DOMException('Cancelled', 'AbortError')
  const controller = new AbortController()
  const abort = () => controller.abort()
  signal?.addEventListener('abort', abort, { once: true })
  const timeout = window.setTimeout(abort, 45000)
  let response: Response
  let result
  try {
    response = await fetch('/api/' + path, {
      method: body ? 'POST' : 'GET',
      credentials: 'same-origin',
      cache: 'no-store',
      headers,
      body: form ? body : body ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    })
    result = await response.json().catch(() => null)
  } catch {
    throw new CounterError(0, 'Couldn’t reach the shop. Check the connection and try again.')
  } finally {
    window.clearTimeout(timeout)
    signal?.removeEventListener('abort', abort)
  }
  if (!response.ok || !result)
    throw new CounterError(
      response.status,
      typeof result?.detail === 'string'
        ? result.detail
        : 'The shop could not complete that request. Try again.',
      response.headers.get('X-Tinkili-Refresh') === 'catalogue',
      response.status === 429 && response.headers.has('X-Tinkili-Limit'),
    )
  return result as T
}
let identityReady: Promise<void> | undefined
export function initIdentity(): Promise<void> {
  return (identityReady ??= request<Config>('config')
    .then(async (config) => {
      if (config.mode === 'cloud' && !cloud) cloud = await identity(config)
    })
    .catch((error) => {
      identityReady = undefined
      throw error
    }))
}
export async function openShop() {
  await initIdentity()
  return refresh()
}
const pairing = 'tk-customer-shop'
function connectedShop() {
  try {
    return sessionStorage.getItem(pairing)
  } catch {
    return null
  }
}
export const paired = () => !!connectedShop()
export function savePairing(shopId: string) {
  sessionStorage.setItem(pairing, shopId)
}
export async function leaveDemo() {
  if (!paired()) return
  try {
    await request('disconnect', {})
  } catch (error) {
    if (!(error instanceof CounterError && [401, 403, 404].includes(error.status))) throw error
  }
  sessionStorage.removeItem(pairing)
}
export const listen = (speech: NonNullable<Plan['speech']>, signal: AbortSignal) =>
  request<{ audio: string }>('listen', speech, signal)
export const refresh = () => request<Shop>('shop')
export const propose = (
  input: string | Action,
  lang: string,
  revision: number,
  draft?: Sale,
  inputLang?: string | null,
  prior?: Plan['insight'] | Plan['context'],
  reconsider = false,
  guide?: Plan['guide'],
  replyLang?: string,
  receipt?: string,
  signal?: AbortSignal,
  history?: object[],
  answerField?: Plan['field'],
) =>
  request<Plan>('plan', {
    lang: lang + '-IN',
    replyLang: replyLang && replyLang !== 'auto' ? replyLang + '-IN' : undefined,
    revision,
    ...(typeof input === 'string'
      ? {
          text: input,
          reconsider,
          guide,
          answerField,
          receipt,
          draft,
          inputLang,
          history: history?.length ? history : undefined,
          context: prior && 'period' in prior
            ? {
                kind: prior.kind,
                period: prior.period,
                horizon: 'horizon' in prior ? prior.horizon : undefined,
                ...(prior.kind === 'credit' && {
                  scope: prior.scope, account: prior.account, revision: prior.revision,
                }),
                item: 'item' in prior ? prior.item : undefined,
                view: 'view' in prior ? prior.view : undefined,
                metric: prior.kind === 'sales' ? prior.metric : undefined,
              }
            : undefined,
        }
      : { action: input }),
  }, signal)
export const pickupPreview = (revision: number, item: string, lang: string) =>
  request<{ text: string }>('pickup-preview', { revision, item, lang })
export const confirmPlan = (token: string) => request<Shop>('confirm', { token })
export const discardPlan = (token: string) => request('discard', { token })
export async function hear(blob: Blob, lang: string, signal?: AbortSignal) {
  const form = new FormData()
  form.append('lang', lang === 'auto' ? 'auto' : lang + '-IN')
  form.append('audio', blob, 'order.wav')
  return request<{ text: string; lang: string | null }>('voice', form, signal)
}
export function message(error: unknown) {
  if (error instanceof DOMException && error.name === 'NotAllowedError')
    return 'Microphone access is off. Type your request below.'
  if (error instanceof DOMException && error.name === 'NotFoundError')
    return 'No microphone found. Type your request below.'
  if (error instanceof Error) return error.message
  return 'Please try again.'
}

export async function readProductPhoto(
  id: string,
  signal: AbortSignal,
  catalogue?: string,
): Promise<Blob> {
  const headers = { ...shopHeaders(catalogue), ...(await cloud?.headers()) }
  const response = await fetch('/api/photos/' + encodeURIComponent(id), {
    credentials: 'same-origin',
    cache: 'no-store',
    headers,
    signal,
  })
  if (!response.ok || !response.headers.get('content-type')?.startsWith('image/jpeg'))
    throw new Error('Product photo unavailable.')
  return response.blob()
}
