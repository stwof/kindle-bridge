// D3 验收：旧 kb: 进度 → CFI 的端到端迁移。
// 前置：KB_PROGRESS_FILE 指向真实进度的副本（验收不写真实文件）。
// 运行：node _poc/webrender/d3-check.mjs
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(HERE, '..', '..')
const REPORT = path.join(ROOT, '_test', 'tauri-d3.json')
const SHOT = path.join(ROOT, '_test', 'tauri-d3.png')
const OUT = path.join(ROOT, '_test', 'd3-check.json')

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

async function waitReport(timeoutMs = 60000) {
  const t0 = Date.now()
  while (Date.now() - t0 < timeoutMs) {
    if (fs.existsSync(REPORT)) {
      try {
        return JSON.parse(fs.readFileSync(REPORT, 'utf8'))
      } catch { /* writing */ }
    }
    await sleep(200)
  }
  throw new Error('tauri-d3.json 未生成')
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

// 直接复用前端模块拿旧进度清单，避免脚本自己读文件
const shelfProbe = await page.evaluate(async () => {
  const mod = await import('/src/lib/core.ts')
  const books = await mod.api.shelf()
  return { count: books.length, first: books[0]?.title ?? '' }
})
console.log('shelf probe:', shelfProbe)

const kb = await page.evaluate(async () => {
  const mod = await import('/src/lib/core.ts')
  return await mod.api.kbList()
})
console.log(`旧进度 ${kb.length} 条：`, kb.map(x => `${x.ext}:${x.title}`).join(' | '))

const epubs = kb.filter(x => x.ext === '.epub')
const txts = kb.filter(x => x.ext === '.txt')
const results = []

for (const b of epubs) {
  if (fs.existsSync(REPORT)) fs.unlinkSync(REPORT)
  await page.evaluate(k => { location.hash = `#/read/${k}` }, b.key)
  const rep = await waitReport()
  results.push({
    key: b.key,
    title: rep.title || b.title,
    oldLoc: b.loc,
    migrated: !!rep.migrated,
    kind: rep.migrateKind,
    snippet: rep.migrateSnippet,
    cfi: rep.startCfi,
    ms: rep.migrateMs,
    resumed: rep.resumed,
  })
  console.log(`  ${rep.title}: migrated=${rep.migrated} kind=${rep.migrateKind} ` +
    `snippet=${JSON.stringify((rep.migrateSnippet || '').slice(0, 12))} ${rep.migrateMs}ms`)
}

// TXT 应被 sidecar 明确判为 unsupported（不是崩掉）
const txtCheck = []
for (const b of txts) {
  const r = await page.evaluate(
    async ({ key, loc }) => {
      const mod = await import('/src/lib/core.ts')
      return await mod.api.resolve(key, loc)
    },
    { key: b.key, loc: b.loc },
  )
  txtCheck.push({ title: b.title, ok: r.ok, reason: r.reason || '' })
}

await page.screenshot({ path: SHOT, fullPage: false })
console.log('screenshot →', SHOT)

const exact = results.filter(r => r.kind === 'exact').length
const fraction = results.filter(r => r.kind === 'fraction').length
const failed = results.filter(r => !r.migrated).length
const checks = {
  '所有 EPUB 都完成迁移（精确或降级）': failed === 0,
  '精确迁移 ≥ 3/4': exact >= 3,
  '每条迁移都产出 CFI': results.every(r => !!r.cfi),
  'TXT 全部降级为 unsupported': txtCheck.every(x => !x.ok && x.reason === 'unsupported'),
  '迁移耗时 < 1500ms/本': results.every(r => r.ms < 1500),
}
console.log('\n判定：')
for (const [k, v] of Object.entries(checks)) console.log(`  ${v ? 'PASS' : 'FAIL'}  ${k}`)
const pass = Object.values(checks).every(Boolean)
console.log(pass ? '\nD3 旧进度映射：通过' : '\nD3 旧进度映射：不达标')

fs.writeFileSync(OUT, JSON.stringify({
  kb, results, txtCheck, summary: { exact, fraction, failed }, checks, pass,
  at: new Date().toISOString(),
}, null, 2), 'utf8')
console.log('report →', OUT)

await browser.close()
process.exit(pass ? 0 : 2)
