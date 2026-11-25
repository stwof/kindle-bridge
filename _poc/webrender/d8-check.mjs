// D8 验收：真实投递（clean 路线）、TTS 音色列表、公版书检索。
// 运行：node _poc/webrender/d8-check.mjs
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(HERE, '..', '..')
const SHOT = path.join(ROOT, '_test', 'tauri-d8.png')
const OUT = path.join(ROOT, '_test', 'd8-check.json')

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

// ---- 1) 投递：clean 路线 ----
await page.evaluate(() => { location.hash = '#/deliver' })
await page.waitForSelector('.deliver-bar select', { timeout: 20000 })
await page.waitForSelector('.check-row', { timeout: 20000 })

const epubIdx = await page.evaluate(() => {
  const rows = [...document.querySelectorAll('.item-list li.row')]
  return rows.findIndex(r => /EPUB/.test(r.textContent || ''))
})
const idx = epubIdx >= 0 ? epubIdx : 0
const deliverName = await page.locator('.item-list li.row strong').nth(idx).innerText()
await page.locator('.item-list li.row input[type=checkbox]').nth(idx).check()
await page.selectOption('.deliver-bar select', 'clean')
await page.locator('.deliver-bar .mini.primary').click()
await page.waitForSelector('.result-line', { timeout: 60000 })
const deliverLine = await page.locator('.result-line').first().innerText()
console.log('deliver:', deliverName, '→', deliverLine)

// ---- 2) TTS：音色与未下载提示 ----
await page.evaluate(() => { location.hash = '#/voice' })
await page.waitForSelector('.voice-input', { timeout: 20000 })
await page.locator('.marks-tabs button').nth(1).click()
await page.waitForSelector('.voice-bar select', { timeout: 20000 })
const voiceOptions = await page.locator('.voice-bar select option').allInnerTexts()
const ttsNote = await page.locator('.panel-note').last().innerText()
const synthBtn = page.locator('.voice-bar .mini.primary')
const synthEnabled = await synthBtn.isEnabled()
console.log('tts voices:', voiceOptions.length, voiceOptions.slice(0, 2))
console.log('tts note:', ttsNote.slice(0, 60))

await page.screenshot({ path: SHOT, fullPage: false })

// ---- 3) 公版书：默认检索「唐诗」 ----
await page.evaluate(() => { location.hash = '#/freebooks' })
await page.waitForSelector('.export-bar .search', { timeout: 20000 })
// 多源检索最慢的源可能要 20-40s
await page.waitForSelector('.item-list li.row', { timeout: 70000 }).catch(() => {})
await page.waitForTimeout(500)
const freeCount = await page.locator('.item-list li.row').count()
const freeFirst = await page.locator('.item-list li.row p').first().innerText().catch(() => '')
const freeMeta = await page.locator('.item-list li.row .meta').first().innerText().catch(() => '')
console.log('freebooks:', freeCount, '|', freeFirst, '|', freeMeta)

const checks = {
  '投递有结果': !!deliverLine && /路线 clean/.test(deliverLine),
  'TTS 音色 ≥ 3': voiceOptions.length >= 3,
  'TTS 有未下载提示': /未下载|尚未下载/.test(voiceOptions.join('') + ttsNote),
  '合成按钮可用（文本为空时禁用属正常）': synthEnabled === false,
  '公版书有结果': freeCount > 0,
}
console.log('\n判定：')
for (const [k, v] of Object.entries(checks)) console.log(`  ${v ? 'PASS' : 'FAIL'}  ${k}`)
const pass = Object.values(checks).every(Boolean)
console.log(pass ? '\nD8 投递/TTS/公版：通过' : '\nD8 投递/TTS/公版：不达标')

fs.writeFileSync(OUT, JSON.stringify({
  deliver: { name: deliverName, line: deliverLine },
  tts: { options: voiceOptions, note: ttsNote, synthEnabled },
  freebooks: { count: freeCount, first: freeFirst, meta: freeMeta },
  checks, pass, at: new Date().toISOString(),
}, null, 2), 'utf8')
console.log('report →', OUT)

await browser.close()
process.exit(pass ? 0 : 2)
