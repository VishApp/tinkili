import { request, CounterError } from '../shared/api'

type PayOrder = { id: string; keyId: string; amount: number; currency: 'INR' }
type Receipt = {
  razorpay_order_id: string
  razorpay_payment_id: string
  razorpay_signature: string
}
type RazorpaySDK = new (options: Record<string, unknown>) => { open: () => void; close: () => void }
declare global {
  interface Window {
    Razorpay?: RazorpaySDK
  }
}
let loading: Promise<RazorpaySDK> | undefined
function sdk() {
  if (window.Razorpay) return Promise.resolve(window.Razorpay)
  return (loading ??= new Promise<RazorpaySDK>((resolve, reject) => {
    const script = document.createElement('script')
    const timeout = window.setTimeout(() => fail(), 15000)
    const fail = () => {
      window.clearTimeout(timeout)
      script.onerror = script.onload = null
      loading = undefined
      script.remove()
      reject(new Error('Razorpay could not load. Check your internet connection.'))
    }
    script.src = 'https://checkout.razorpay.com/v1/checkout.js'
    script.onload = () => {
      window.clearTimeout(timeout)
      if (window.Razorpay) resolve(window.Razorpay)
      else fail()
    }
    script.onerror = fail
    document.head.appendChild(script)
  }))
}

async function pay(order: PayOrder, origin: string) {
  if (!order.keyId.startsWith('rzp_test_')) throw new Error('Only Razorpay Test is supported.')
  const Gateway = await sdk()
  if (location.href !== origin) throw new Error('Checkout closed. Return to your order to pay.')
  return new Promise<Receipt>((resolve, reject) => {
    const guard = crypto.randomUUID()
    let closed = false
    function finish(receipt?: Receipt) {
      if (closed) return
      closed = true
      window.removeEventListener('popstate', onBack, true)
      if (history.state?.tinkiliCheckout === guard) history.back()
      if (receipt) resolve(receipt)
      else reject(new Error('Checkout closed. Check payment or cancel your order.'))
    }
    function onBack() {
      finish()
      popup.close()
    }
    const popup = new Gateway({
      key: order.keyId,
      order_id: order.id,
      amount: order.amount,
      currency: 'INR',
      name: 'Tinkili',
      description: 'Grocery pickup · Test payment',
      theme: { color: '#443fc8' },
      remember_customer: false,
      timeout: 300,
      modal: {
        handleback: false,
        ondismiss: () => finish(),
      },
      handler: (value: Receipt) =>
        finish({
          razorpay_order_id: value.razorpay_order_id,
          razorpay_payment_id: value.razorpay_payment_id,
          razorpay_signature: value.razorpay_signature,
        }),
    })
    history.pushState({ tinkiliCheckout: guard }, '', location.href)
    window.addEventListener('popstate', onBack, true)
    try {
      popup.open()
    } catch {
      finish()
    }
  })
}
export async function payTest(orderId: string, revision: number, requestId: string) {
  const url = 'orders/' + encodeURIComponent(orderId) + '/'
  const key = 'tinkili-verify-' + orderId
  let saved: { data: Receipt; id: string } | undefined
  try {
    saved = JSON.parse(sessionStorage.getItem(key) || 'null')
  } catch {}
  if (!saved) {
    const origin = location.href
    const checkout = await request<PayOrder>(url + 'checkout', { requestId, revision })
    const data = await pay(checkout, origin)
    saved = { data, id: crypto.randomUUID() }
    try {
      sessionStorage.setItem(key, JSON.stringify(saved))
    } catch {}
  }
  for (let i = 0; i < 3; i++) {
    try {
      await request(url + 'verify', { ...saved.data, requestId: saved.id, revision })
      try {
        sessionStorage.removeItem(key)
      } catch {}
      return
    } catch (error) {
      if (!(error instanceof CounterError) || error.status !== 409 || i === 2) throw error
      await new Promise((resolve) => setTimeout(resolve, 900 * (i + 1)))
      const board = await request<{
        revision: number
        orders: { id: string; paymentId?: string }[]
      }>('orders?view=shopper')
      const order = board.orders.find((o) => o.id === orderId)
      if (order?.paymentId === saved.data.razorpay_payment_id) {
        try {
          sessionStorage.removeItem(key)
        } catch {}
        return
      }
      revision = board.revision
    }
  }
}
