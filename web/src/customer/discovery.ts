import { localeOptions } from '../shared/languages.ts'
import { groceries } from '../shared/groceries.ts'
import { shopText } from '../shared/shopText.ts'
import type { Goods } from '../shared/model'

const normalize = (q: string) =>
  q
    .normalize('NFC')
    .toLowerCase()
    .replace(/(\d)\s*(?:litres?|liters?|ltrs?)\b/gu, '$1l')
    .replace(/(\d)\s*(?:millilitres?|milliliters?)\b/gu, '$1ml')
    .replace(/(\d)\s*(?:kilograms?|kilos?|kgs)\b/gu, '$1kg')
    .replace(/(\d)\s*(?:grams?|gms?)\b/gu, '$1g')
    .replace(/(\d)\s+(ml|kg|g|l)\b/gu, '$1$2')
    .replace(/[^\p{L}\p{M}\p{N}]+/gu, ' ')
    .trim()
const terms: Record<string, string[]> = {
  milk: ['doodh', 'paal', 'dudh', 'പാലും', 'പാലിന്റെ', 'പാലിന്'],
  bread: ['ബ്രഡ്', 'ബ്രെഡും', 'ബ്രഡും', 'ബ്രെഡിന്റെ'],
  eggs: ['egg', 'anda', 'ande', 'മുട്ടയും', 'മുട്ടയുടെ'],
  rice: ['ചോറ്', 'അരി', 'അരിയുടെ', 'चावल', 'chawal'],
  tea: ['ചായ', 'ചായപ്പൊടി', 'चाय', 'chai'],
  oil: ['വെളിച്ചെണ്ണ', 'नारियल तेल', 'coconut oil', 'oil'],
  biscuits: ['ബിസ്കറ്റ്', 'बिस्कुट', 'biscuit'],
  tomato: ['tomato', 'തക്കാളി', 'टमाटर'],
  banana: ['banana', 'പഴം', 'केला'],
  potato: ['potato', 'ഉരുളക്കിഴങ്ങ്', 'आलू'],
  onion: ['onion', 'സവാള', 'प्याज'],
  salt: ['ഉപ്പ്', 'नमक'],
  sugar: ['പഞ്ചസാര', 'चीनी'],
  bun: ['bun', 'buns', 'milk bun'],
  cake: ['cake'],
}
const nearbyLabels = new Set<string>()
const naturalNames = new Set<string>()
const originalNames = new Map(groceries.map(([id, name]) => [id, normalize(name)]))
for (const l of localeOptions) {
  const t = shopText(l.id)
  nearbyLabels.add(normalize(t('Nearby stores')))
  for (const [id, name] of groceries) {
    const term = normalize(t(name))
    const aliases = (terms[id] ??= [])
    if (term && !aliases.includes(term)) aliases.push(term)
    naturalNames.add(term)
  }
}
export function isStores(query: string) {
  return (
    nearbyLabels.has(normalize(query)) ||
    /\b(?:stores?|shops?|kirana|grocers?|supermarkets?|nearby|near me|paas|dukaane?|dukaans?|green basket|nila bakery|daily mart)\b|കടകൾ|കടകള|കടയുണ്ടോ|സ്റ്റോർ|അടുത്തുള്ള|ദുകാൻ|दुकान|स्टोर|आसपास|नज़दीक|கடைகள்|அருகில்|দোকান|ಅಂಗಡಿ|దుకాణ|દુકાન|دکان/iu.test(
      normalize(query),
    )
  )
}
export function customerView(query: string) {
  const q = normalize(query)
  if (
    /\b(?:my orders?|order status|track (?:my )?orders?|past orders?|order history)\b|എന്റെ ഓർഡ|मेरा ऑर्डर|मेरे ऑर्डर/iu.test(
      q,
    )
  )
    return 'tracking'
  if (
    /^(?:(?:open|show|view|edit|check) (?:me )?)?(?:my |the )?(?:cart|basket)$|^(?:what s|what is|what do i have) in (?:my |the )?(?:cart|basket)$|^എന്റെ കൂട$|^मेरी टोकरी$/iu.test(
      q,
    )
  )
    return 'basket'
  if (
    /^(?:please )?(?:remove|change|delete|replace|empty|edit)\b.*\b(?:my |the )?(?:cart|basket)$/iu.test(
      q,
    )
  )
    return 'basket'
}

// Quantity words occur in questions, order IDs, dates and instructions to remove items.
const readOnly = [
  /\b(?:how|what|when|who|where|which|why|know|prices?|find|stock|costs?|available|availability|is|are|was|were|did|does|have|show|check|compare|tell|do (?:you|we|i|they)|kya|kitn[aei]|ethra)\b/iu,
  /\b(?:no|not|never|without|except|don['’]?t|instead|maybe|either|or|nahi|mat|cancel|remove|delete|change|replace|edit|undo|set|confirm)\b/iu,
  /\b(?:sold|sell|sales?|bought|bill|profit|revenue|received|restock|checkout|place|orders?|ordered|deliver\w*|pickup|pay|paid|credit|cash|upi|refund)\b/iu,
  /\b(?:today|yesterday|tomorrow|last|days?|weeks?|months?|aaj|kal)\b|[₹؟]|(?:^|[\s,])[-−]\s*\p{N}|\p{N}[/:\-]\p{N}/iu,
  /വില|എത്ര|ഉണ്ടോ|ലഭ്യമാണോ|വേണ്ട|അല്ല|ഒഴിവാ|ഇല്ല|നാളെ|ഇന്നലെ|कीमत|दाम|कितन|मिलेगा|क्या|नहीं|नही|हटाओ|मत |वापस|விலை|கிடைக்குமா|உள்ளதா|வேண்டாம்|ಇದೆಯಾ|ಬೆಲೆ|ಬೇಡ|আছে কি|দাম|ధర|ఉందా|મળશે|ભાવ|हवा आहे का|आहे का|قیمت/u,
]
const positiveRequest =
  /^(?:please )?(?:(?:can|could) i (?:get|have|order)|(?:can|could|would) you (?:please )?add|(?:buy|order)(?= (?:\p{N}|one |two |three |four |five |six |seven |eight |nine |ten )))\s+/iu

export function listRequest(query: string) {
  const q = query.normalize('NFC').trim().replace(/\s+/g, ' ')
  if (naturalNames.has(normalize(q)) || isStores(q) || customerView(q)) return false
  const direct = q.replace(positiveRequest, '')
  if (readOnly.some((pattern) => pattern.test(direct))) return false
  if (/[?？]/.test(q) && direct === q && !/തരാമോ[?？]$/u.test(q)) return false
  const request = direct.replace(/\p{N}+(?:[.,]\p{N}+)?\s*(?:ml|g|litres?|grams?)\b/giu, '')
  return /(?:^|\s)\p{N}+(?:(?:kg|l|x)\b|(?![\p{N}\p{L}]))|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|ek|do|teen|chaar|paanch)\b|^(?:(?:please )?(?:add|give me|i need|i want) )?an? |ഒരു|ഒന്ന്|രണ്ട്|രണ്ടു|മൂന്ന്|നാല്|അഞ്ച്|ആറ്|ഏഴ്|എട്ട്|ഒമ്പത്|പത്ത്|एक|दो|तीन|चार|पांच|पाँच|छह|सात|आठ|नौ|दस/iu.test(
    request,
  )
}
function productLabels(p: Goods) {
  const name = normalize(p.name)
  if (originalNames.get(p.id) === name) return terms[p.id]
  const base = name.replace(/ \d+(?:ml|kg|g|l)$/u, '')
  return base === name ? [name] : [name, base, name.slice(base.length + 1) + ' ' + base]
}

export function matches(products: Goods[], input: string) {
  const q = normalize(input.replace(/[,;&+]/gu, ' and '))
  if (!q) return products
  const labels = products.map(productLabels)
  // Consume specific product names first. A search for milk buns must not suggest plain milk.
  const candidates = new Set([...Object.values(terms).flat(), ...labels.flat()])
  const found = new Map<string, Set<string>>()
  let text = ' ' + q + ' '
  for (const label of [...candidates]
    .filter((l) => l && q.includes(l))
    .sort((a, b) => b.length - a.length)) {
    const phrase = ' ' + label + ' '
    let start = text.indexOf(phrase)
    while (start >= 0) {
      const sizes = found.get(label) ?? new Set<string>()
      const before = q.slice(0, start)
      const after = q.slice(start + label.length)
      const prefix = before.match(
        /(?:^| )(\d+(?:ml|kg|g|l))(?: (?:bottles?|packets?|packs?))?(?: of)? $/u,
      )?.[1]
      const suffix = after.match(/^ (\d+(?:ml|kg|g|l))(?: |$)/u)?.[1]
      sizes.add(prefix ?? suffix ?? '')
      found.set(label, sizes)
      // Keep offsets stable, including when another product contains the same word.
      text = text.replace(phrase, ' ' + '#'.repeat(label.length) + ' ')
      start = text.indexOf(phrase)
    }
  }
  return products.filter((product, i) => {
    if (!found.size) return labels[i].some((label) => label.includes(q))
    return labels[i].some((label) => {
      const sizes = found.get(label)
      if (!sizes) return false
      return [...sizes].some(
        (size) =>
          !size ||
          normalize(product.name).split(' ').includes(size) ||
          product.unit === size.replace(/^\d+/, ''),
      )
    })
  })
}

const unitWords: Record<string, string[]> = {
  pack: ['pack', 'packs', 'packet', 'packets', 'പാക്കറ്റ്', 'पैकेट'],
  piece: ['piece', 'pieces'],
  loaf: ['loaf', 'loaves'],
  box: ['box', 'boxes'],
  bottle: ['bottle', 'bottles'],
}
const countWords = new Map<string, number>()
for (const words of [
  'two three four five six seven eight nine ten eleven twelve',
  'രണ്ട് മൂന്ന് നാല് അഞ്ച് ആറ് ഏഴ് എട്ട് ഒമ്പത് പത്ത്',
  'दो तीन चार पाँच छह सात आठ नौ दस',
])
  words.split(' ').forEach((word, index) => countWords.set(word, index + 2))

export function requestedCount(query: string, product: Goods) {
  if (!query || /[₹/]|[-−]\s*\p{N}|\p{N}[.,]\p{N}/u.test(query)) return
  const q = normalize(query)
  const quantities: number[] = []
  for (const label of productLabels(product)) {
    const start = (' ' + q + ' ').indexOf(' ' + label + ' ')
    if (start < 1) continue
    const prefix = q.slice(0, start).trim().split(' ')
    if (prefix.at(-1) === 'of') prefix.pop()
    if (unitWords[product.unit]?.includes(prefix.at(-1) ?? '')) prefix.pop()
    const last = prefix.at(-1) ?? ''
    const digits = last.replace(/[०-९൦-൯]/gu, (c) =>
      String(c.charCodeAt(0) - (c >= '൦' ? 0x0d66 : 0x0966)),
    )
    const count =
      countWords.get(last) ?? Number(product.unit === 'kg' ? digits.replace(/kg$/, '') : digits)
    if (Number.isSafeInteger(count) && count > 1 && count <= 1000000) quantities.push(count)
  }
  if (quantities.length === 1) return quantities[0]
}
export function sameName(name: string, query: string) {
  const q = normalize(query),
    shop = normalize(name)
  return q.length > 0 && (q.includes(shop) || (!isStores(q) && shop.includes(q)))
}

export function comparisonText(query: string) {
  const direct = query
    .trim()
    .replace(
      /^(?:please )?(?:compare(?: (?:shop|store))?(?: prices?)?(?: (?:for|of))?|which (?:shop|store) (?:has|sells|stocks)|(?:what is the )?(?:cheapest|lowest) (?:total|price)(?: for)?)\s+/iu,
      '',
    )
  const text = direct === query.trim() ? direct : direct.replace(/[?？]$/, '')
  return listRequest(text) ? text : ''
}
