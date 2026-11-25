// D4 验收：TXT → EPUB 转换后能否打开，第二次是否命中缓存。
// 运行：node _poc/webrender/d4-check.mjs
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(HERE, '..', '..')
const REPORT = path.join(ROOT, '_test', 'tauri-d4.json')
const SHOT = path.join(ROOT, '_test', 'tauri-d4.png')
const OUT = path.join(ROOT, '_test', 'd4-check.json')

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

async function waitReport(timeoutMs = 90000) {
  const t0 = Date.now()
  while (Date.now() - t0 < timeoutMs) {
    if (fs.existsSync(REPORT)) {
      try {
        return JSON.parse(fs.readFileSync(REPORT, 'utf8'))
      } catch { /* writing */ }
    }
    await sleep(200)
  }
  throw new Error('tauri-d4.json 未生成')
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
await page.waitForSelector('.book-card', { timeout: 30000 })

const shelf = await page.evaluate(async () => {
  const mod = await import('/src/lib/core.ts')
  return await mod.api.shelf()
})
const txts = shelf.filter(b => b.ext === '.txt').sort((a, b) => b.size - a.size)
console.log(`TXT ${txts.length} 本，选最大的一本：`, txts[0]?.title, txts[0]?.size, 'B')
if (!txts.length) throw new Error('书架里没有 TXT')
const target = txts[0]

async function openOnce(back = true) {
  await page.evaluate(k => { location.hash = `#/read/${k}` }, target.key)
  const rep = await waitReport()
  if (back && await page.locator('.reader-page').count()) {
    await page.getByText('← 书架').click()
    await page.waitForSelector('.book-card', { timeout: 20000 })
  }
  return rep
}

if (fs.existsSync(REPORT)) fs.unlinkSync(REPORT)
const first = await openOnce()
console.log('first:', {
  converted: first.converted, cached: first.cached, ensureMs: first.ensureMs,
  pages: first.pages, sections: first.sections, openMs: first.openMs,
})

if (fs.existsSync(REPORT)) fs.unlinkSync(REPORT)
const second = await openOnce(false)
console.log('second:', {
  converted: second.converted, cached: second.cached, ensureMs: second.ensureMs,
  pages: second.pages, sections: second.sections, openMs: second.openMs,
})

await page.screenshot({ path: SHOT, fullPage: false })
console.log('screenshot →', SHOT)

const checks = {
  '首次完成转换': first.converted === true && first.cached === false,
  '转换后能渲染': first.pages > 0 && first.sections > 0,
  '首次转换 < 3000ms': first.ensureMs < 3000,
  '第二次命中缓存': second.cached === true,
  '第二次转换 < 300ms': second.ensureMs < 300,
  '第二次仍能渲染': second.pages > 0,
}
console.log('\n判定：')
for (const [k, v] of Object.entries(checks)) console.log(`  ${v ? 'PASS' : 'FAIL'}  ${k}`)
const pass = Object.values(checks).every(Boolean)
console.log(pass ? '\nD4 TXT 转换：通过' : '\nD4 TXT 转换：不达标')

fs.writeFileSync(OUT, JSON.stringify({
  target: { key: target.key, title: target.title, size: target.size },
  first, second, checks, pass, at: new Date().toISOString(),
}, null, 2), 'utf8')
console.log('report →', OUT)

await browser.close()
process.exit(pass ? 0 : 2)
