// D2 验收：真实书架 → 打开书 → 保存进度 → 返回再开 → 进度恢复。
// 前置：KB_PROGRESS_FILE 指向临时文件，避免改真实阅读进度。
// 运行：node _poc/webrender/d2-check.mjs
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(HERE, '..', '..')
const REPORT = path.join(ROOT, '_test', 'tauri-d2.json')
const SHOT = path.join(ROOT, '_test', 'tauri-d2.png')
const OUT = path.join(ROOT, '_test', 'd2-check.json')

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
  throw new Error(`CDP 端口未就绪：${url}`)
}

async function waitReport(timeoutMs = 60000) {
  const t0 = Date.now()
  while (Date.now() - t0 < timeoutMs) {
    if (fs.existsSync(REPORT)) {
      try {
        return JSON.parse(fs.readFileSync(REPORT, 'utf8'))
      } catch { /* still writing */ }
    }
    await sleep(200)
  }
  throw new Error('统计未落盘：_test/tauri-d2.json')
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

// 回到书架
if (await page.locator('.reader-page').count()) {
  await page.getByText('← 书架').click()
}
await page.waitForSelector('.book-card', { timeout: 30000 })

const shelf = await page.evaluate(() => window.__shelf ?? null)
console.log('shelf:', shelf)
await page.screenshot({ path: path.join(ROOT, '_test', 'tauri-d2-library.png') })
const firstKey = await page
  .locator('.book-card[data-openable="1"]')
  .first()
  .getAttribute('data-key')
const firstTitle = await page
  .locator(`.book-card[data-key="${firstKey}"] strong`)
  .first()
  .innerText()
console.log('open:', firstTitle, firstKey)

// 第一次打开
if (fs.existsSync(REPORT)) fs.unlinkSync(REPORT)
await page.locator(`.book-card[data-key="${firstKey}"]`).click()
const first = await waitReport()
console.log('first:', first)

// 等自动保存（relocate 去抖 1s）
await page.waitForFunction(() => window.__savedCfi, null, { timeout: 30000 })
const savedCfi = await page.evaluate(() => window.__savedCfi)
console.log('savedCfi:', savedCfi)

// 返回书架，再开同一本
await page.getByText('← 书架').click()
await page.waitForSelector('.book-card', { timeout: 20000 })
if (fs.existsSync(REPORT)) fs.unlinkSync(REPORT)
await page.locator(`.book-card[data-key="${firstKey}"]`).click()
const second = await waitReport()
console.log('second:', second)
console.log('second meta.last:', await page.evaluate(() => window.__lastMeta?.last ?? null))

await page.screenshot({ path: SHOT, fullPage: false })
console.log('screenshot →', SHOT)

const checks = {
  '书架数量 ≥ 50': (shelf?.count ?? 0) >= 50,
  '书架加载 < 1000ms': (shelf?.ms ?? 99999) < 1000,
  '首次打开 < 1000ms': (first.openMs + first.initMs) < 1000,
  '首次未恢复旧进度（旧格式 kb:）': first.resumed === false,
  '第二次恢复进度': second.resumed === true,
  '恢复位置一致': second.startCfi === savedCfi,
  '第二次仍能渲染': second.pages > 0 && second.sections > 0,
}
console.log('\n判定：')
for (const [k, v] of Object.entries(checks)) console.log(`  ${v ? 'PASS' : 'FAIL'}  ${k}`)
const pass = Object.values(checks).every(Boolean)
console.log(pass ? '\nD2 判定：通过' : '\nD2 判定：不达标')

fs.writeFileSync(OUT, JSON.stringify({
  shelf, first, second, savedCfi, checks, pass,
  at: new Date().toISOString(),
}, null, 2), 'utf8')
console.log('report →', OUT)

await browser.close()
process.exit(pass ? 0 : 2)
