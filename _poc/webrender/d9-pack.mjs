// D9 打包验收：release 版 + externalBin sidecar 能否启动、书架是否按数据目录显示。
// 运行：node _poc/webrender/d9-pack.mjs [--expect 0|1]
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(HERE, '..', '..')
const expectArg = process.argv.find(a => a.startsWith('--expect='))
const expect = expectArg ? Number(expectArg.split('=')[1]) : 0
const portArg = process.argv.find(a => a.startsWith('--port='))
const port = portArg ? Number(portArg.split('=')[1]) : 9223

const browser = await chromium.connectOverCDP(`http://127.0.0.1:${port}`)
const ctx = browser.contexts()[0]
const page = ctx.pages()[0] ?? (await ctx.waitForEvent('page'))
page.on('pageerror', e => console.error('[webview error]', e.message))

// 可能刚跑完 d6/d10 停在阅读页或迁移页：先回书架再断言
await page.evaluate(() => { location.hash = '' })
await page.waitForSelector('.library h1', { timeout: 30000 })
const h1 = await page.locator('.library h1').innerText()
const muted = await page.locator('.library-head .muted').innerText().catch(() => '')
const errors = await page.locator('.error-box').count()
const cards = await page.locator('.book-card').count()
const wizard = await page.locator('.migrate-card').count()
console.log(`h1=${h1} | ${muted} | cards=${cards} | wizard=${wizard} | errors=${errors}`)

await page.screenshot({ path: path.join(ROOT, '_test', 'tauri-d9-pack.png') })

const checks = {
  '页面正常渲染': h1 === '书架',
  '无错误框': errors === 0,
  '书架数量符合预期': cards === expect,
}
console.log('\n判定：')
for (const [k, v] of Object.entries(checks)) console.log(`  ${v ? 'PASS' : 'FAIL'}  ${k}`)
const pass = Object.values(checks).every(Boolean)
console.log(pass ? '\nD9 打包运行：通过' : '\nD9 打包运行：不达标')

fs.writeFileSync(path.join(ROOT, '_test', 'd9-pack.json'), JSON.stringify({
  h1, muted, cards, wizard, errors, expect, checks, pass, at: new Date().toISOString(),
}, null, 2), 'utf8')

await browser.close()
process.exit(pass ? 0 : 2)
