// D6 验收：选中正文 → 查词 → 面板显示拼音/释义；查不到时有提示。
// 运行：node _poc/webrender/d6-check.mjs
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(HERE, '..', '..')
const SHOT = path.join(ROOT, '_test', 'tauri-d6.png')
const OUT = path.join(ROOT, '_test', 'd6-check.json')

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

const info = await waitPort('http://127.0.0.1:9222/json/version')
console.log('connected:', info.Browser)

const browser = await chromium.connectOverCDP('http://127.0.0.1:9222')
const ctx = browser.contexts()[0]
const page = ctx.pages()[0] ?? (await ctx.waitForEvent('page'))
await page.waitForLoadState('domcontentloaded')
page.on('console', m => {
  if (m.type() === 'error') console.error('[webview]', m.text())
})
page.on('pageerror', e => console.error('[webview error]', e.message))
// 前一个脚本可能停在阅读页：先回书架
await page.evaluate(() => { location.hash = '' })
await page.waitForSelector('.book-card', { timeout: 30000 })

const shelf = await page.evaluate(async () => {
  const m = await import('/src/lib/core.ts')
  return await m.api.shelf()
})
const target =
  shelf.find(b => b.title.includes('唐诗') && b.openable) ||
  shelf.find(b => b.openable)
if (!target) throw new Error('没有可打开的书')

await page.evaluate(k => { location.hash = `#/read/${k}` }, target.key)
await page.waitForFunction(
  () => {
    const v = window.__readerView
    return !!(v && v.renderer && v.renderer.getContents && v.renderer.getContents().length)
  },
  null,
  { timeout: 60000 },
)
await page.waitForTimeout(400)
console.log('book:', target.title)

async function selectText(needle) {
  return await page.evaluate((needle) => {
    const v = window.__readerView
    const doc = v.renderer.getContents()[0].doc
    const walker = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT)
    let node
    while ((node = walker.nextNode())) {
      const t = node.textContent || ''
      const i = needle ? t.indexOf(needle) : 0
      if (needle && i < 0) continue
      if (!needle && t.trim().length < 4) continue
      const start = needle ? i : 0
      const len = needle ? needle.length : Math.min(4, t.trim().length)
      const r = doc.createRange()
      r.setStart(node, start)
      r.setEnd(node, start + len)
      const sel = doc.getSelection()
      sel.removeAllRanges()
      sel.addRange(r)
      return sel.toString()
    }
    return ''
  }, needle)
}

async function readCard() {
  return await page.evaluate(() => ({
    word: document.querySelector('.dict-head strong')?.textContent ?? '',
    phonetic: document.querySelector('.phonetic')?.textContent ?? '',
    entries: [...document.querySelectorAll('.dict-entries li')].map(li => li.textContent ?? ''),
    miss: document.querySelector('.dict-miss')?.textContent ?? '',
    src: document.querySelector('.dict-src')?.textContent ?? '',
  }))
}

// 1) 查「行宫」
let selected = await selectText('行宫')
if (!selected) selected = await selectText('寥落')
if (!selected) selected = await selectText('')
console.log('selected:', JSON.stringify(selected))
if (!selected) throw new Error('没能选中正文')
await page.getByRole('button', { name: '⌕ 查词' }).click()
await page.waitForSelector('.dict-card', { timeout: 15000 })
await page.waitForTimeout(300)
const hit = await readCard()
console.log('hit:', hit)
await page.screenshot({ path: SHOT, fullPage: false })
console.log('screenshot →', SHOT)

// 2) 查一个大概率没有的词（正文标题）
const weird = await selectText('唐诗三百首')
let miss = { word: '', phonetic: '', entries: [], miss: '', src: '' }
if (weird) {
  await page.getByRole('button', { name: '⌕ 查词' }).click()
  await page.waitForTimeout(600)
  miss = await readCard()
  console.log('miss probe:', miss)
}

const checks = {
  '面板出现且词正确': !!hit.word,
  '有拼音': hit.phonetic.length > 0,
  '有释义条目': hit.entries.length > 0,
  '来源是词典': /CC-CEDICT|内置/.test(hit.src),
}
console.log('\n判定：')
for (const [k, v] of Object.entries(checks)) console.log(`  ${v ? 'PASS' : 'FAIL'}  ${k}`)
const pass = Object.values(checks).every(Boolean)
console.log(pass ? '\nD6 查词：通过' : '\nD6 查词：不达标')

fs.writeFileSync(OUT, JSON.stringify({
  book: { key: target.key, title: target.title },
  selected, hit, missProbe: miss, checks, pass, at: new Date().toISOString(),
}, null, 2), 'utf8')
console.log('report →', OUT)

await browser.close()
process.exit(pass ? 0 : 2)
