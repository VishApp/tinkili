import { localeOptions } from '../shared/languages.ts'
import { groceries } from '../shared/groceries.ts'
import { shopText } from '../shared/shopText.ts'
import type { Goods } from '../shared/model'

const normalize = (q: string) =>
  q
    .normalize('NFC')
    .toLowerCase()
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
    /\b(?:stores?|shops?|kirana|grocers?|supermarkets?|nearby|near me|paas|dukaane?|dukaans?)\b|കടകൾ|കടകള|കടയുണ്ടോ|സ്റ്റോർ|അടുത്തുള്ള|ദുകാൻ|दुकान|स्टोर|आसपास|नज़दीक|கடைகள்|அருகில்|দোকান|ಅಂಗಡಿ|దుకాణ|દુકાન|دکان/iu.test(
      normalize(query),
    )
  )
}
export function listRequest(query: string) {
  if (naturalNames.has(normalize(query))) return false
  if (
    /\b(?:how|what|when|know|price|find|stock|cost|how much|how many|available|sell|have|where|show|check|compare|in stock)\b|വില|ഉണ്ടോ|ലഭ്യമാണോ|कीमत|दाम|कितना|मिलेगा|कितने|है क्या|कितनी|விலை|கிடைக்குமா|உள்ளதா|ಇದೆಯಾ|ಬೆಲೆ|আছে কি|দাম|ధర|ఉందా|મળશે|ભાવ|हवा आहे का|आहे का|قیمت/iu.test(
      query,
    ) ||
    isStores(query)
  )
    return false
  if (/[?？]/.test(query) && !/^\s*(?:can i get|can you add|could you add)|തരാമോ/iu.test(query))
    return false
  const request = query.replace(/\p{N}+(?:[.,]\p{N}+)?\s*(?:ml|g|litres?|grams?)\b/giu, '')
  return /(?:^|\s)\p{N}+(?:(?:kg|l)\b|(?![\p{N}\p{L}]))|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|add|give|send|need|want|ek|do|teen)\b|ഒരു|ഒന്ന്|രണ്ട്|രണ്ടു|മൂന്ന്|നാല്|അഞ്ച്|വേണം|തരൂ|एक|दो|तीन|चार|पांच|चाहिए|दीजिए|दे दो/iu.test(
    request,
  )
}
export function matches(products: Goods[], input: string) {
  const q = normalize(input)
  if (!q) return products
  const text = ' ' + q + ' '
  const exact = naturalNames.has(q) || Object.values(terms).some((aliases) => aliases.includes(q))
  return products.filter((p) => {
    const name = normalize(p.name)
    const labels = originalNames.get(p.id) === name ? terms[p.id] : [name]
    if (exact) return labels.includes(q)
    return labels.some((label) => label.includes(q) || text.includes(' ' + label + ' '))
  })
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
