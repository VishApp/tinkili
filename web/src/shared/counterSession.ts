const binding = 'tk-counter-session'

export function identifyCounter(shop: string) {
  try {
    sessionStorage.setItem(binding, JSON.stringify({shop, until: Date.now() + 8 * 3600000}))
  } catch {}
}

export function forgetCounter() {
  try {
    sessionStorage.removeItem(binding)
  } catch {}
}

export function lastSession(): string | undefined {
  try {
    const previous = JSON.parse(sessionStorage.getItem(binding) || 'null')
    if (previous?.until > Date.now() && typeof previous.shop === 'string') return previous.shop
  } catch {}
}
