// 全新环境安装版走查：CDP 连 WebView2，验证首启 / 本轮新功能 / 核心阅读链路。
//
// 前置：app.exe 已启动，且环境变量
//   WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=9222
// 用法：
//   node _poc/webrender/fresh-install-check.mjs <期望书本数> [--skip-migrate] [--shot <目录>]
//
// 退出码 0 = 全部断言通过；1 = 有失败。
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(HERE, '..', '..')
const EXPECT = Number(process.argv.find((a) => /^\d+$/.test(a)) ?? 0)
const SKIP = process.argv.includes('--skip-migrate')
const shotArg = process.argv.indexOf('--shot')
const SHOT_DIR = shotArg > 0 ? process.argv[shotArg + 1] : path.join(ROOT, '_test', '_fresh-shots')
fs.mkdirSync(SHOT_DIR, { recursive: true })

let pass = 0
const failures = []
function ok(name, cond, detail) {
  if (cond) { pass++; console.log('  ✓ ' + name) }
  else { failures.push(name + (detail ? ' :: ' + detail : '')); console.log('  ✗ ' + name + (detail ? '  → ' + detail : '')) }
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

async function waitPort(url, timeoutMs = 30000) {
  const t0 = Date.now()
  while (Date.now() - t0 < timeoutMs) {
    try { const r = await fetch(url); if (r.ok) return await r.json() } catch { /* not up */ }
    await sleep(400)
  }
  throw new Error(`CDP 端口未就绪：${url}`)
}

const info = await waitPort('http://127.0.0.1:9222/json/version')
console.log('CDP:', info.Browser)
const browser = await chromium.connectOverCDP('http://127.0.0.1:9222')
const ctx = browser.contexts()[0]
const page = ctx.pages()[0] || (await ctx.waitForEvent('page'))

const consoleErrors = []
page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text()) })
page.on('pageerror', (e) => consoleErrors.push('pageerror: ' + e.message))
await page.waitForLoadState('domcontentloaded')
await page.waitForSelector('.shell', { timeout: 30000 })
// 上次走查可能把 hash 留在别的路由；先回书架再断言，向导也挂在书架页
await locationHash(page, '')

// 1. 迁移向导：本机仓库根有旧书，全新用户走「先跳过」等价于无旧数据
await page.waitForTimeout(1200)
const wizard = page.locator('.migrate-card')
if (SKIP && (await wizard.count())) {
  const candidateText = await wizard.locator('.migrate-list').innerText().catch(() => '')
  console.log('  迁移向导候选：', candidateText.replace(/\s+/g, ' ').slice(0, 120))
  await page.getByText('先跳过，直接开始', { exact: true }).click()
  await wizard.waitFor({ state: 'detached', timeout: 10000 }).catch(() => {})
  ok('跳过迁移后向导消失', (await wizard.count()) === 0)
} else {
  ok('无迁移向导（无旧数据）', (await wizard.count()) === 0)
}

// 2. 书架渲染 + 数量
await page.waitForSelector('.library', { timeout: 20000 })
await locationHash(page, '')
await page.waitForSelector('.library', { timeout: 20000 })
const cards = await page.locator('.book-card').count()
ok(`书架书本数 = ${EXPECT}`, cards === EXPECT, `实际 ${cards}`)
const badge = await page.locator('.badge').first().innerText().catch(() => '')
console.log('  书架徽标：', badge)
await page.screenshot({ path: path.join(SHOT_DIR, `library-${EXPECT}.png`) })

// 3. 导航四组（P1 优化产出）
const groups = await page.locator('.nav-group').count()
ok('导航四组完整', groups === 4, `实际 ${groups}`)

// 4. 本轮新功能：指南页「检查更新」默认未启用（updater 预埋不激活）
await locationHash(page, '#/guide')
await page.waitForSelector('.update-card', { timeout: 15000 })
let guideText = await page.locator('.update-card').innerText()
ok('更新卡片标注默认不启用', guideText.includes('默认不启用'), guideText.slice(0, 160))
// 真点一次：空 endpoints 下 check() 应返回 null → none 态，不联网、不报错
const checkBtn = page.locator('.update-card button')
ok('存在「检查更新」按钮', (await checkBtn.count()) > 0)
if (await checkBtn.count()) {
  await checkBtn.first().click()
  await page.waitForSelector('.update-card .muted', { timeout: 12000 })
  await sleep(300)
  guideText = await page.locator('.update-card').innerText()
  ok('点击检查后显示未启用（check 返回 null）', guideText.includes('未启用自动更新'), guideText.slice(0, 160))
}
await page.screenshot({ path: path.join(SHOT_DIR, 'update-card.png') })

// 5. 本轮新功能：投递页「邮件投递」面板（SMTP）
await locationHash(page, '#/deliver')
await page.waitForSelector('h2:has-text("投递")', { timeout: 15000 }).catch(() => {})
const smtpToggle = page.getByText('邮件投递', { exact: true })
ok('投递页存在邮件投递入口', (await smtpToggle.count()) > 0)
if (await smtpToggle.count()) {
  await smtpToggle.first().click()
  await page.waitForSelector('.smtp-panel', { timeout: 10000 })
  const fields = await page.locator('.smtp-grid input').count()
  ok('SMTP 面板字段齐全（≥6）', fields >= 6, `实际 ${fields}`)
  await page.screenshot({ path: path.join(SHOT_DIR, 'smtp-panel.png') })
}

// 6. 放书后：打开阅读 + 正文可读（全新环境核心使用链路）
if (EXPECT > 0) {
  await locationHash(page, '')
  await page.waitForSelector('.library', { timeout: 15000 })
  await page.locator('.book-card').first().click()
  await page.waitForSelector('.reader-page', { timeout: 20000 })
  ok('书籍可打开进入阅读页', true)

  // 正文在 foliate 的 blob iframe 里；首屏常是纯 SVG 封面，主文档 innerText
  // 只含工具栏，不能当正文断言。键盘翻页尚未接入，直接调 window.__readerView.next()。
  let bodyText = ''
  const readBody = async () => {
    for (const f of page.frames()) {
      if (f === page.mainFrame()) continue
      const t = await f.evaluate(() => (document.body?.textContent || '')).catch(() => '')
      if (t.length > bodyText.length) bodyText = t
    }
    return /[\u4e00-\u9fa5]{10,}/.test(bodyText)
  }
  for (let i = 0; i < 8; i++) {
    await page.waitForTimeout(400)
    if (await readBody()) break
    await page.evaluate(() => window.__readerView?.next?.())
  }
  ok('正文可读（iframe 内中文正文，非封面）', /[\u4e00-\u9fa5]{10,}/.test(bodyText), `正文长度 ${bodyText.length}，片段：${bodyText.replace(/\s+/g, ' ').slice(0, 60)}`)
  await page.screenshot({ path: path.join(SHOT_DIR, 'reader.png') })

  // 查词：foliate 正文在 iframe 的 document 里，需穿透 frame 选词并派发 dblclick
  let picked = ''
  for (const f of page.frames()) {
    if (f === page.mainFrame()) continue
    picked = await f.evaluate(() => {
      const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
      let node
      while ((node = walker.nextNode())) {
        const m = (node.textContent || '').match(/[\u4e00-\u9fa5]{2}/)
        if (m) {
          const i = node.textContent.indexOf(m[0])
          const range = document.createRange()
          range.setStart(node, i)
          range.setEnd(node, i + 2)
          const sel = window.getSelection()
          sel.removeAllRanges()
          sel.addRange(range)
          node.parentElement.dispatchEvent(new MouseEvent('dblclick', { bubbles: true }))
          return m[0]
        }
      }
      return ''
    }).catch(() => '')
    if (picked) break
  }
  if (picked) {
    await page.waitForTimeout(1500)
    const dict = await page.locator('.dict-card').count()
    ok('双击中文词出现查词卡片', dict > 0, `选中「${picked}」，卡片 ${dict}`)
    if (dict) await page.screenshot({ path: path.join(SHOT_DIR, 'dict.png') })
    // 关掉卡片，避免影响后续控制台断言
    await page.locator('.dict-close').first().click().catch(() => {})
  } else {
    ok('找到可查词的中文文本', false, 'iframe 正文无中文词')
  }
}

// 7. 控制台错误
await sleep(400)
ok('页面无控制台错误', consoleErrors.length === 0, consoleErrors.slice(0, 3).join(' | '))

const report = { pass, fail: failures.length, failures, expectBooks: EXPECT, shotDir: SHOT_DIR }
fs.writeFileSync(path.join(SHOT_DIR, `check-${EXPECT}.json`), JSON.stringify(report, null, 2))
console.log(`\n结果：${pass} 通过 / ${failures.length} 失败`)
if (failures.length) { failures.forEach((f) => console.log('  - ' + f)); process.exit(1) }
process.exit(0)

async function locationHash(p, hash) {
  await p.evaluate((h) => { location.hash = h }, hash)
  await p.waitForTimeout(500)
}
