import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { shopText, fill } from '../src/shared/shopText.ts'
import { screenText, sameAs } from '../src/shared/screenText.ts'
import { localeOptions } from '../src/shared/languages.ts'

const ts = createRequire(import.meta.url)('typescript')
const root = path.join(path.dirname(fileURLToPath(import.meta.url)), '../src')
const hi = shopText('hi')
const ml = shopText('ml')
const en = shopText('en')

function screens() {
  const files = []
  const walk = (dir) =>
    fs.readdirSync(dir, { withFileTypes: true }).forEach((entry) => {
      const file = path.join(dir, entry.name)
      if (entry.isDirectory()) {
        if (entry.name !== 'studio') walk(file)
      } else if (file.endsWith('.tsx')) files.push(file)
    })
  walk(root)
  return files.map((file) => [
    path.relative(root, file),
    ts.createSourceFile(file, fs.readFileSync(file, 'utf8'), ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX),
  ])
}

function literals(node) {
  if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) return [node.text]
  if (ts.isConditionalExpression(node)) return [...literals(node.whenTrue), ...literals(node.whenFalse)]
  if (ts.isParenthesizedExpression(node)) return literals(node.expression)
  return []
}

function walkNodes(source, visit) {
  const step = (node) => {
    visit(node)
    ts.forEachChild(node, step)
  }
  step(source)
}

test('every fixed screen phrase has its own Hindi and Malayalam words', () => {
  const missing = []
  for (const [file, source] of screens())
    walkNodes(source, (node) => {
      if (!ts.isCallExpression(node) || node.expression.getText(source) !== 't' || !node.arguments[0]) return
      for (const text of literals(node.arguments[0]))
        for (const [id, t] of [['hi', hi], ['ml', ml]])
          if (t(text) === text) missing.push(`${file} ${id}: ${text}`)
    })
  assert.deepEqual(missing, [])
})

test('screens show no English text or labels outside translation', () => {
  const labels = new Set(['placeholder', 'aria-label', 'title', 'alt', 'label'])
  const names = /^(?:Tinkili|UPI|English|Hinglish|Sarvam|· Beta)$/
  const found = []
  for (const [file, source] of screens())
    walkNodes(source, (node) => {
      const at = () => file + ':' + (source.getLineAndCharacterOfPosition(node.getStart()).line + 1)
      if (ts.isJsxText(node)) {
        const text = node.getText(source).trim()
        if (/[A-Za-z]{2}/.test(text) && !names.test(text)) found.push(at() + ' ' + text)
      } else if (ts.isJsxAttribute(node) && labels.has(node.name.getText(source))) {
        const value = node.initializer
        if (value && ts.isStringLiteral(value) && /[A-Za-z]{2}/.test(value.text) && !names.test(value.text))
          found.push(at() + ' ' + value.text)
      }
    })
  assert.deepEqual(found, [])
})

test('the English screen and the translated screen use the same phrase', () => {
  const found = []
  for (const [file, source] of screens())
    walkNodes(source, (node) => {
      if (!ts.isConditionalExpression(node) || node.condition.getText(source) !== 'english') return
      if (literals(node.whenTrue).length || literals(node.whenFalse).length)
        found.push(file + ':' + (source.getLineAndCharacterOfPosition(node.getStart()).line + 1))
    })
  assert.deepEqual(found, [])
})

test('Hindi and Malayalam say what each screen means', () => {
  assert.equal(ml('Expired'), 'സമയപരിധി കഴിഞ്ഞ് റദ്ദായി')
  assert.equal(hi('Expired'), 'समय सीमा खत्म, रद्द')
  assert.equal(ml('Confirm'), 'ഉറപ്പിക്കൂ')
  assert.equal(hi('Confirm'), 'पक्का करें')
  assert.equal(ml('Edit'), 'തിരുത്തൂ')
  assert.equal(ml('Why'), 'എന്തുകൊണ്ട്')
  assert.equal(ml('Saved'), 'സേവ് ചെയ്തു')
  assert.equal(ml('Missing items'), 'ഇല്ലാതിരുന്ന സാധനങ്ങൾ')
  assert.equal(hi('Missing items'), 'जो सामान नहीं था')
  assert.notEqual(ml('Amount paid'), ml('Paid to supplier'))
  assert.notEqual(hi('Amount paid'), hi('Paid to supplier'))
  assert.notEqual(ml('Pause tracking'), ml('Pause'))
  assert.notEqual(ml('Expired · {date}'), ml('Expired') + ' · {date}')
  assert.equal(fill(ml('{count} days'), { count: 7 }), '7 ദിവസം')
  assert.equal(fill(hi('{count} days'), { count: 30 }), '30 दिन')
})

test('Hindi and Malayalam keep every placeholder', () => {
  for (const id of ['hi', 'ml'])
    for (const [english, text] of Object.entries(screenText[id])) {
      const slots = (value) => (value.match(/\{\w+\}/g) ?? []).sort().join()
      assert.equal(slots(text), slots(english), id + ': ' + english)
    }
})

test('English shows the phrase itself and other languages keep their earlier words', () => {
  for (const phrase of Object.keys(sameAs)) assert.equal(en(phrase), phrase)
  assert.equal(fill(en('{count} days'), { count: 7 }), '7 days')
  assert.equal(fill(en('Add {count} once'), { count: 3 }), 'Add 3 once')
  for (const { id } of localeOptions) {
    if (['en', 'hi', 'ml'].includes(id)) continue
    const t = shopText(id)
    assert.equal(t('Confirm'), t('Save'), id)
    assert.equal(t('Open bills'), t('Bill'), id)
    assert.equal(t('Order groceries.'), t('Shop groceries'), id)
    assert.equal(t('{count} days'), '{count} × ' + t('Day'), id)
    assert.equal(t('Add {count} once'), '+{count} · ' + t('Once'), id)
  }
})

test('shop insights read in Hindi and Malayalam and stay unchanged elsewhere', async () => {
  const { insightText, productReason } = await import('../src/counter/insightText.ts')
  const restock = {
    id: 'milk',
    kind: 'restock',
    title: 'Milk may run out soon',
    reason: '84 sold in 7 full days · 12/day. Two days need 24. 9 available.',
    facts: { item: 'Milk', sold: 84, days: 7, rate: '12', need: 24, have: 9 },
    qty: 15,
  }
  const expiry = {
    id: 'bread',
    kind: 'expiry',
    title: 'Bread has expired',
    reason: '6 × Bread · 2026-12-30 · B1 · excluded from sales',
    facts: { item: 'Bread', qty: 6, date: '2026-12-30', shelf: 'B1', expired: true },
    qty: 6,
  }
  assert.deepEqual(insightText(ml, restock), {
    title: 'പാൽ ഉടൻ തീർന്നേക്കാം',
    reason: '7 മുഴുവൻ ദിവസത്തിൽ 84 വിറ്റു · ദിവസം 12. രണ്ട് ദിവസത്തിന് 24 വേണം. 9 ഉണ്ട്.',
  })
  assert.equal(insightText(hi, restock).title, 'दूध जल्दी ख़त्म हो सकता है')
  assert.equal(insightText(ml, expiry).title, 'ബ്രെഡ് കാലാവധി കഴിഞ്ഞു')
  assert.match(insightText(hi, expiry).reason, /^6 × ब्रेड · .+ · B1 · बिक्री में नहीं गिना$/)
  for (const t of [en, shopText('ta')]) {
    assert.deepEqual(insightText(t, restock), { title: restock.title, reason: restock.reason })
    assert.equal(productReason(t, restock.reason, restock.facts), restock.reason)
  }
  assert.deepEqual(insightText(en, expiry), { title: 'Bread has expired', reason: '6 × Bread · 30 Dec 2026 · B1 · excluded from sales' })
  const unpaid = {
    id: 'asha',
    kind: 'unpaid',
    title: 'Asha · ₹120 due',
    reason: 'Customer · 2026-12-28',
    facts: { name: 'Asha', amount: '₹120', kind: 'customer', date: '2026-12-28' },
    qty: 0,
  }
  assert.equal(insightText(en, unpaid).reason, 'Customer · 28 Dec 2026')
  assert.equal(productReason(ml, 'Wait', {}), ml('Wait for a full day of in-stock sales before estimating demand.'))
})
