// D7 验收：9 个导航页都能打开、无错误框；转换页能触发一次转换。
// 运行：node _poc/webrender/d7-check.mjs
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(HERE, '..', '..')
const OUT = path.join(ROOT, '_test', 'd7-check.json')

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
await page.waitForSelector('.book-card', { timeout: 30000 })

const pages = [
  ['dashboard', '概览'],
  ['notes', '笔记与摘录'],
  ['vocab', '生词本'],
  ['deliver', '投递'],
  ['convert', '转换'],
  ['export', '导出'],
  ['freebooks', '公版书'],
  ['voice', '朗读'],
  ['guide', '使用指南'],
]

const results = []
for (const [name, title] of pages) {
  await page.evaluate(n => { location.hash = `#/${n}` }, name)
  let ok = false
  try {
    await page.waitForFunction(
      t => document.querySelector('.panel h1')?.textContent === t,
      title,
      { timeout: 20000 },
    )
    ok = true
  } catch { /* 超时 */ }
  const errors = await page.locator('.error-box').count()
  const heading = await page.locator('.panel h1').first().innerText().catch(() => '')
  results.push({ name, ok, errors, heading })
  console.log(`  ${ok && errors === 0 ? 'PASS' : 'FAIL'}  ${name} → ${heading}`)
  await sleep(200)
}

// 转换页：对第一个文件触发一次简繁转换
await page.evaluate(() => { location.hash = '#/convert' })
await page.waitForSelector('.item-list .mini', { timeout: 20000 })
// 找第一个 TXT/EPUB 的行，避免拿 MOBI 去测简繁转换
const targetIdx = await page.evaluate(() => {
  const lis = [...document.querySelectorAll('.item-list li')]
  return lis.findIndex(li => /EPUB|TXT/.test(li.textContent || ''))
})
const idx = targetIdx >= 0 ? targetIdx : 0
const firstName = await page.locator('.item-list li p').nth(idx).innerText()
await page.locator('.item-list .mini').nth(idx).click()
await page.waitForSelector('.result-line', { timeout: 30000 })
const convertResult = await page.locator('.result-line').first().innerText()
console.log('convert:', firstName, '→', convertResult)

// 导出页：确认书列表有内容、按钮可用
await page.evaluate(() => { location.hash = '#/export' })
await page.waitForSelector('.check-row', { timeout: 20000 })
const exportCount = await page.locator('.check-row').count()
const exportBtnDisabled = await page.locator('.export-bar .mini.primary').isDisabled()
console.log('export books:', exportCount, 'button disabled:', exportBtnDisabled)

// 朗读页：确认输入区与语音下拉存在
await page.evaluate(() => { location.hash = '#/voice' })
await page.waitForSelector('.voice-input', { timeout: 20000 })
const voiceSelectCount = await page.locator('.voice-bar select option').count()
console.log('voice options:', voiceSelectCount)

await page.evaluate(() => { location.hash = '#/dashboard' })
await page.waitForSelector('.stat-grid', { timeout: 20000 })
await page.screenshot({ path: path.join(ROOT, '_test', 'tauri-d7.png') })

const checks = {
  '9 个页面均能打开': results.every(r => r.ok),
  '无错误框': results.every(r => r.errors === 0),
  '转换链路有结果': !!convertResult,
  '导出页有书可选': exportCount > 0,
  '未选书时导出禁用': exportBtnDisabled === true,
  '朗读页有语音选项或提示': voiceSelectCount >= 1,
}
console.log('\n判定：')
for (const [k, v] of Object.entries(checks)) console.log(`  ${v ? 'PASS' : 'FAIL'}  ${k}`)
const pass = Object.values(checks).every(Boolean)
console.log(pass ? '\nD7 页面：通过' : '\nD7 页面：不达标')

fs.writeFileSync(OUT, JSON.stringify({
  pages: results, firstName, convertResult, exportCount, exportBtnDisabled,
  voiceSelectCount, checks, pass, at: new Date().toISOString(),
}, null, 2), 'utf8')
console.log('report →', OUT)

await browser.close()
process.exit(pass ? 0 : 2)
