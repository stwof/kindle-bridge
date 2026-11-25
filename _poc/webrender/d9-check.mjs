// D9 验收：双击正文直接查词。
// 运行：node _poc/webrender/d9-check.mjs
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(HERE, '..', '..')
const SHOT = path.join(ROOT, '_test', 'tauri-d9.png')
const OUT = path.join(ROOT, '_test', 'd9-check.json')

const sleep = ms => new Promise(r => setTimeout(r, ms))

async function waitPort(url, timeoutMs = 90000) {
  const t0 = Date.now()
  while (Date.now() - t0 < timeoutMs) {
    try {
      const r = await fetch(url)
      if (r.ok) return await r.json()
    } catch { /* not up */ }
    await sleep(500)
  }
  throw new Error(`CDP 未就绪：${url}`)
}

const portArg = process.argv.find(a => a.startsWith('--port='))
const port = portArg ? Number(portArg.split('=')[1]) : 9222

const info = await waitPort(`http://127.0.0.1:${port}/json/version`)
console.log('connected:', info.Browser)
const browser = await chromium.connectOverCDP(`http://127.0.0.1:${port}`)
const ctx = browser.contexts()[0]
const page = ctx.pages()[0] ?? (await ctx.waitForEvent('page'))
await page.waitForLoadState('domcontentloaded')
page.on('pageerror', e => console.error('[webview error]', e.message))
// 可能停在上次的阅读页 hash，先回书架
await page.evaluate(() => { location.hash = '' })
await page.waitForSelector('.book-card', { timeout: 40000 })

// 从 DOM 取书，生产包没有 /src/lib/core.ts 可动态 import
const targetKey = await page.evaluate(() => {
  const cards = [...document.querySelectorAll('.book-card')]
  const t = cards.find(c => (c.textContent || '').includes('唐诗')) || cards[0]
  return t?.getAttribute('data-key') || ''
})
if (!targetKey) throw new Error('没有可打开的书')

await page.evaluate(k => { location.hash = `#/read/${k}` }, targetKey)
await page.waitForFunction(
  () => {
    const v = window.__readerView
    return !!(v && v.renderer && v.renderer.getContents && v.renderer.getContents().length)
  },
  null,
  { timeout: 60000 },
)
await page.waitForTimeout(500)

// 首屏可能是封面/空白页，先翻到有正文的 section
const jumped = await page.evaluate(async () => {
  const v = window.__readerView
  const total = Math.min(12, v.book.sections.length)
  for (let i = 0; i < total; i++) {
    await v.goTo(i)
    await new Promise(r => setTimeout(r, 250))
    const c = v.renderer.getContents()[0]
    if ((c?.doc?.body?.textContent || '').trim().length > 40) return i
  }
  return -1
})
console.log('section with text:', jumped)

const diag = await page.evaluate(() => {
  const v = window.__readerView
  const c = v?.renderer?.getContents?.() || []
  const text = c[0]?.doc?.body?.textContent || ''
  return { contents: c.length, index: c[0]?.index, textLen: text.length, sample: text.slice(0, 60) }
})
console.log('diag:', diag)

// 选中当前页第一个 2-4 字中文词，再派发 dblclick（绑定在 doc 上）。
// 不写死「行宫」：安装版首启从头开始，首屏不一定是那一章。
const picked = await page.evaluate(() => {
  const v = window.__readerView
  const doc = v.renderer.getContents()[0].doc
  const walker = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT)
  let node
  while ((node = walker.nextNode())) {
    const t = node.textContent || ''
    const m = t.match(/[\u4e00-\u9fa5]{2}/)
    if (!m) continue
    const r = doc.createRange()
    r.setStart(node, m.index)
    r.setEnd(node, m.index + m[0].length)
    const sel = doc.getSelection()
    sel.removeAllRanges()
    sel.addRange(r)
    doc.dispatchEvent(new MouseEvent('dblclick', { bubbles: true }))
    return sel.toString()
  }
  return ''
})
console.log('selected:', JSON.stringify(picked))
await page.waitForSelector('.dict-card', { timeout: 15000 })
await page.waitForTimeout(400)
const card = await page.evaluate(() => ({
  word: document.querySelector('.dict-head strong')?.textContent ?? '',
  phonetic: document.querySelector('.phonetic')?.textContent ?? '',
  entries: [...document.querySelectorAll('.dict-entries li')].map(li => li.textContent ?? ''),
}))
console.log('card:', card)
await page.screenshot({ path: SHOT, fullPage: false })

const checks = {
  '双击选中了词': picked.length >= 2,
  '双击弹出词典卡片': !!card.word,
  '释义非空': card.entries.length > 0,
}
console.log('\n判定：')
for (const [k, v] of Object.entries(checks)) console.log(`  ${v ? 'PASS' : 'FAIL'}  ${k}`)
const pass = Object.values(checks).every(Boolean)
console.log(pass ? '\nD9 双击查词：通过' : '\nD9 双击查词：不达标')

fs.writeFileSync(OUT, JSON.stringify({ picked, card, checks, pass, at: new Date().toISOString() }, null, 2), 'utf8')
console.log('report →', OUT)
await browser.close()
process.exit(pass ? 0 : 2)
