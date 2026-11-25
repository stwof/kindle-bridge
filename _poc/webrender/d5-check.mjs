// D5 验收：书签 / 笔记的增删查与持久化。
// 前置：KB_PROGRESS_FILE / KB_BOOKMARK_FILE / KB_ANNOT_FILE 指向临时文件。
// 运行：node _poc/webrender/d5-check.mjs
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(HERE, '..', '..')
const SHOT = path.join(ROOT, '_test', 'tauri-d5.png')
const OUT = path.join(ROOT, '_test', 'd5-check.json')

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
console.log('book:', target.title, target.key)

async function openBook(key) {
  await page.evaluate(k => { location.hash = `#/read/${k}` }, key)
  await page.waitForFunction(
    () => {
      const v = window.__readerView
      return !!(v && v.renderer && v.renderer.getContents && v.renderer.getContents().length)
    },
    null,
    { timeout: 60000 },
  )
  await page.waitForTimeout(300)
}

async function counts(key) {
  return await page.evaluate(async k => {
    const m = await import('/src/lib/core.ts')
    const [b, a] = await Promise.all([m.api.bookmarks(k), m.api.annotations(k)])
    return { b: b.length, a: a.length }
  }, key)
}

await openBook(target.key)
const initial = await counts(target.key)
console.log('initial:', initial)

// 1) 加书签
await page.getByRole('button', { name: '☆ 书签' }).click()
await page.waitForTimeout(500)

// 2) 选中正文，加笔记
const selected = await page.evaluate(() => {
  const v = window.__readerView
  const contents = v.renderer.getContents()[0]
  const doc = contents.doc
  const walker = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT, {
    acceptNode(node) {
      const el = node.parentElement
      if (!el || el.closest('[id^="pg-"]')) return NodeFilter.FILTER_REJECT
      if ((node.textContent || '').trim().length < 12) return NodeFilter.FILTER_REJECT
      return NodeFilter.FILTER_ACCEPT
    },
  })
  const node = walker.nextNode()
  if (!node) return ''
  const range = doc.createRange()
  range.setStart(node, 0)
  range.setEnd(node, Math.min(16, node.textContent.length))
  const sel = doc.getSelection()
  sel.removeAllRanges()
  sel.addRange(range)
  return sel.toString()
})
console.log('selected:', JSON.stringify(selected))
if (!selected) throw new Error('没能选中正文')
await page.getByRole('button', { name: '✎ 笔记' }).click()
await page.waitForTimeout(600)

const afterAdd = await counts(target.key)
console.log('afterAdd:', afterAdd)

// 截图：切到书签 tab，能看到列表
await page.locator('.marks-tabs button').nth(0).click()
await page.waitForTimeout(200)
await page.screenshot({ path: SHOT, fullPage: false })
console.log('screenshot →', SHOT)

// 3) 重开验证持久化
await page.evaluate(() => { location.hash = '' })
await page.waitForSelector('.book-card', { timeout: 20000 })
await openBook(target.key)
const afterReopen = await counts(target.key)
console.log('afterReopen:', afterReopen)

// 4) 删除笔记 + 书签
await page.locator('.marks-tabs button').nth(1).click()
await page.locator('.marks-list .del').first().click()
await page.waitForTimeout(400)
await page.locator('.marks-tabs button').nth(0).click()
await page.locator('.marks-list .del').first().click()
await page.waitForTimeout(400)
const afterDelete = await counts(target.key)
console.log('afterDelete:', afterDelete)

const checks = {
  '初始为空': initial.b === 0 && initial.a === 0,
  '书签 +1': afterAdd.b === initial.b + 1,
  '笔记 +1': afterAdd.a === initial.a + 1,
  '重开后书签仍在': afterReopen.b === afterAdd.b,
  '重开后笔记仍在': afterReopen.a === afterAdd.a,
  '删除后归零': afterDelete.b === 0 && afterDelete.a === 0,
}
console.log('\n判定：')
for (const [k, v] of Object.entries(checks)) console.log(`  ${v ? 'PASS' : 'FAIL'}  ${k}`)
const pass = Object.values(checks).every(Boolean)
console.log(pass ? '\nD5 书签/笔记：通过' : '\nD5 书签/笔记：不达标')

fs.writeFileSync(OUT, JSON.stringify({
  book: { key: target.key, title: target.title },
  selected, initial, afterAdd, afterReopen, afterDelete, checks, pass,
  at: new Date().toISOString(),
}, null, 2), 'utf8')
console.log('report →', OUT)

await browser.close()
process.exit(pass ? 0 : 2)
