import type { Action, Sale, Plan, Shop } from './model'
import type { FirebaseOptions } from '@firebase/app'

export class CounterError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}
type Config = { mode: 'local' | 'cloud'; firebase?: FirebaseOptions; appCheckKey?: string }
type Identity = {
  headers: () => Promise<Record<string, string>>
  owner: () => Promise<unknown>
  logout: () => Promise<void>
}
let cloud: Identity | undefined
export const inCloud = () => Boolean(cloud)
export async function account(login: boolean) {
  if (!cloud) return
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
  if (!config.firebase || !config.appCheckKey) throw new Error('Firebase configuration is incomplete.')
  const app = appModule.getApps()[0] || appModule.initializeApp(config.firebase)
  const check = checkModule.initializeAppCheck(app, {
    provider: new checkModule.ReCaptchaEnterpriseProvider(config.appCheckKey),
    isTokenAutoRefreshEnabled: true,
  })
  const auth = authModule.getAuth(app)
  await auth.authStateReady()
  if (!auth.currentUser) await authModule.signInAnonymously(auth)
  const session = auth.currentUser!
  return {
    headers: async () => {
      if (auth.currentUser?.uid !== session.uid)
        throw new Error('This account changed. Reload to reopen the shop.')
      const [id, proof] = await Promise.all([session.getIdToken(), checkModule.getToken(check)])
      return { Authorization: 'Bearer ' + id, 'X-Firebase-AppCheck': proof.token }
    },
    owner: () => authModule.signInWithPopup(auth, new authModule.GoogleAuthProvider()),
    logout: () => authModule.signOut(auth),
  }
}
async function request<T>(path: string, body?: object): Promise<T> {
  const form = body instanceof FormData
  const headers = path === 'config' ? {} : ((await cloud?.headers()) ?? {})
  if (body && !form) Object.assign(headers, { 'Content-Type': 'application/json' })
  let response: Response
  try {
    response = await fetch('/api/' + path, {
      method: body ? 'POST' : 'GET',
      credentials: 'same-origin',
      cache: 'no-store',
      headers,
      body: form ? body : body ? JSON.stringify(body) : undefined,
      signal: AbortSignal.timeout(45000),
    })
  } catch {
    throw new CounterError(0, 'Couldn’t reach the shop. Check the connection and try again.')
  }
  const result = await response.json().catch(() => null)
  if (!response.ok || !result)
    throw new CounterError(
      response.status,
      typeof result?.detail === 'string'
        ? result.detail
        : 'The shop could not complete that request. Try again.',
    )
  return result as T
}
export async function openShop() {
  const config = await request<Config>('config')
  if (config.mode === 'cloud' && !cloud) cloud = await identity(config)
  return refresh()
}
export const refresh = () => request<Shop>('shop')
export const propose = (input: string | Action, lang: string, revision: number, draft?: Sale) =>
  request<Plan>('plan', {
    lang: lang + '-IN',
    revision,
    ...(typeof input === 'string' ? { text: input, draft } : { action: input }),
  })
export const confirmPlan = (token: string) => request<Shop>('confirm', { token })
export async function hear(blob: Blob, lang: string) {
  const form = new FormData()
  form.append('lang', lang + '-IN')
  form.append('audio', blob, 'order.wav')
  const result = await request<{ text: string }>('voice', form)
  return result.text
}
export function message(error: unknown) {
  if (error instanceof DOMException && error.name === 'NotAllowedError')
    return 'Microphone access is off. Type your request below.'
  if (error instanceof DOMException && error.name === 'NotFoundError')
    return 'No microphone found. Type your request below.'
  if (error instanceof Error) return error.message
  return 'Please try again.'
}
