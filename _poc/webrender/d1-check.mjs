// D1 验收：连接 Tauri 的 WebView2（CDP 9222），点开样本，等统计落盘，截图。
//
// 前置：用 WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=9222
// 启动 `npm run tauri dev`，窗口出现后再跑本脚本。
// 运行：node _poc/webrender/d1-check.mjs
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(HERE, '..', '..')
const REPORT = path.join(ROOT, '_test', 'tauri-d1.json')
const SHOT = path.join(ROOT, '_test', 'tauri-d1.png')

const sleep = ms => new Promise(r => setTimeout(r, ms))

async function waitPort(url, timeoutMs = 90000) {
  const t0 = Date.now()
  while (Date.now() - t0 < timeoutMs) {
    try {
      const r = await fetch(url)
      if (r.ok) return await r.json()
    } catch { /* not up yet */ }
    await sleep(500)
  }
  throw new Error(`CDP 端口未就绪：${url}`)
}

const info = await waitPort('http://127.0.0.1:9222/json/version')
console.log('connected:', info.Browser, info.webSocketDebuggerUrl)

const browser = await chromium.connectOverCDP('http://127.0.0.1:9222')
const ctx = browser.contexts()[0]
let page = ctx.pages()[0]
if (!page) {
  page = await ctx.waitForEvent('page')
}
await page.waitForLoadState('domcontentloaded')
page.on('console', m => {
  if (m.type() === 'error') console.error('[webview]', m.text())
})
page.on('pageerror', e => console.error('[webview error]', e.message))

// HMR 可能把页面留在阅读页，先退回书架
if (await page.locator('.reader-page').count()) {
  await page.getByText('← 书架').click()
}
await page.waitForSelector('.library', { timeout: 20000 })
console.log('书架已渲染')

async function measure(tag) {
  // 回书架
  if (await page.locator('.reader-page').count()) {
    await page.getByText('← 书架').click()
  }
  await page.waitForSelector('.library', { timeout: 20000 })
  if (fs.existsSync(REPORT)) fs.unlinkSync(REPORT)

  await page.getByText('唐诗三百首', { exact: true }).first().click()
  console.log(`[${tag}] 已点击《唐诗三百首》，等待统计落盘…`)

  const t0 = Date.now()
  while (Date.now() - t0 < 120000) {
    if (fs.existsSync(REPORT)) break
    await sleep(300)
  }
  if (!fs.existsSync(REPORT)) throw new Error(`[${tag}] 统计未落盘`)
  return JSON.parse(fs.readFileSync(REPORT, 'utf8'))
}

const cold = await measure('cold')
console.log('cold:', {
  pages: cold.pages,
  maxSectionMs: cold.maxSectionMs,
  medianSectionMs: cold.medianSectionMs,
  openMs: cold.openMs,
})

await page.waitForTimeout(600)
const warm = await measure('warm')
console.log('warm:', {
  pages: warm.pages,
  maxSectionMs: warm.maxSectionMs,
  medianSectionMs: warm.medianSectionMs,
  openMs: warm.openMs,
})

const report = warm

await page.waitForTimeout(800)
await page.screenshot({ path: SHOT, fullPage: false })
console.log('screenshot →', SHOT)

// 与 Edge PoC 比对（同一本书：50 页 / 最慢节 254 ms）
const pocPath = path.join(ROOT, '_test', 'poc-foliate.json')
if (fs.existsSync(pocPath)) {
  const poc = JSON.parse(fs.readFileSync(pocPath, 'utf8'))
  const base = poc.cases.find(c => c.label.includes('唐诗'))
  if (base) {
    const dp = (report.pages - base.pages) / Math.max(1, base.pages)
    const dm = (report.maxSectionMs - base.maxSectionMs) / Math.max(1, base.maxSectionMs)
    console.log(`pages ${report.pages} vs ${base.pages} → ${(dp * 100).toFixed(1)}%`)
    console.log(`maxSection ${report.maxSectionMs}ms vs ${base.maxSectionMs}ms → ${(dm * 100).toFixed(1)}%`)
    console.log(`稳定态中位节 ${report.medianSectionMs}ms / 首次节 ${report.firstSectionMs}ms`)
    // 只判「更慢」：更快不是问题
    console.log(Math.abs(dp) <= 0.1 && dm <= 0.1 ? 'D1 判定：通过' : 'D1 判定：不达标')
  }
}

await browser.close()
