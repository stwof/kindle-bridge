// D10 验收：首启迁移向导（空数据目录 + 检测到旧版仓库）。
// 运行：node _poc/webrender/d10-check.mjs
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(HERE, '..', '..')
const SHOT = path.join(ROOT, '_test', 'tauri-d10.png')
const OUT = path.join(ROOT, '_test', 'd10-check.json')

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

await waitPort(`http://127.0.0.1:${port}/json/version`)
const browser = await chromium.connectOverCDP(`http://127.0.0.1:${port}`)
const ctx = browser.contexts()[0]
const page = ctx.pages()[0] ?? (await ctx.waitForEvent('page'))
await page.waitForLoadState('domcontentloaded')
page.on('pageerror', e => console.error('[webview error]', e.message))

await page.evaluate(() => { location.hash = '' })
await page.waitForSelector('.migrate-card, .book-card', { timeout: 40000 })

const wizardBefore = await page.locator('.migrate-card').count()
const candidate = await page.locator('.migrate-list li').first().innerText().catch(() => '')
console.log('wizard:', wizardBefore, '| candidate:', candidate.replace(/\s+/g, ' ').slice(0, 100))

let cards = 0
let wizardAfter = wizardBefore
if (wizardBefore) {
  await page.locator('.migrate-list .mini.primary').first().click()
  await page.waitForFunction(
    () => document.querySelectorAll('.book-card').length > 0,
    null,
    { timeout: 120000 },
  )
  await page.waitForTimeout(600)
  cards = await page.locator('.book-card').count()
  wizardAfter = await page.locator('.migrate-card').count()
}

const shelfText = await page.locator('.library-head .muted').innerText().catch(() => '')
console.log(`cards=${cards} | wizardAfter=${wizardAfter} | ${shelfText}`)
await page.screenshot({ path: SHOT, fullPage: false })

const checks = {
  '首启出现迁移向导': wizardBefore === 1,
  '检测到旧版书架': /本/.test(candidate) && !/0 本书/.test(candidate),
  '导入后书架非空': cards > 0,
  '导入后向导消失': wizardAfter === 0,
}
console.log('\n判定：')
for (const [k, v] of Object.entries(checks)) console.log(`  ${v ? 'PASS' : 'FAIL'}  ${k}`)
const pass = Object.values(checks).every(Boolean)
console.log(pass ? '\nD10 迁移向导：通过' : '\nD10 迁移向导：不达标')

fs.writeFileSync(OUT, JSON.stringify({
  candidate, cards, wizardBefore, wizardAfter, shelfText, checks, pass,
  at: new Date().toISOString(),
}, null, 2), 'utf8')
console.log('report →', OUT)

await browser.close()
process.exit(pass ? 0 : 2)
