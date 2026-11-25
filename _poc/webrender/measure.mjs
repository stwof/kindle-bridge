// foliate-js 中文排版 PoC：起本地静态服务 → Edge headless 打开 → 量指标 + 截图
// 运行：node measure.mjs
import http from 'node:http'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(HERE, '..', '..')
const OUT = path.resolve(ROOT, '_test')

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.epub': 'application/epub+zip',
  '.png': 'image/png',
  '.woff2': 'font/woff2',
  '.ttf': 'font/ttf',
}

const server = http.createServer((req, res) => {
  let pathname
  try {
    pathname = decodeURIComponent(new URL(req.url, 'http://x').pathname)
  } catch {
    res.writeHead(400); return res.end('bad url')
  }
  if (pathname === '/') pathname = '/_poc/webrender/poc.html'
  const fp = path.resolve(ROOT, '.' + pathname)
  if (!fp.startsWith(ROOT)) { res.writeHead(403); return res.end('forbidden') }
  fs.readFile(fp, (err, data) => {
    if (err) { res.writeHead(404); return res.end('not found') }
    res.writeHead(200, {
      'content-type': MIME[path.extname(fp).toLowerCase()] || 'application/octet-stream',
      'cache-control': 'no-store',
    })
    res.end(data)
  })
})

const listen = () => new Promise(r => server.listen(0, '127.0.0.1', () => r(server.address().port)))

const CASES = [
  {
    key: 'tangshi',
    label: '唐诗三百首（短章多）',
    file: 'inbox/唐诗三百首.epub',
    shot: 'poc-foliate-tangshi.png',
  },
  {
    key: 'honglou',
    label: '红楼梦（48k 字单段极端章）',
    file: 'inbox/紅樓夢 - Xueqin Cao.epub',
    shot: 'poc-foliate-honglou.png',
  },
]

const port = await listen()
const browser = await chromium.launch({ channel: 'msedge', headless: true })
const page = await browser.newPage({
  viewport: { width: 1200, height: 900 },
  deviceScaleFactor: 1,
})
page.on('console', m => {
  if (m.type() === 'error') console.error('[console]', m.text())
})
page.on('pageerror', e => console.error('[pageerror]', e.message))

const report = { engine: 'foliate-js@1.0.1', browser: 'Edge (Chromium)', cases: [] }
for (const c of CASES) {
  // 每本书重新加载页面：复用同一个 foliate-view 时 iframe 不保证重绘，
  // 截图会拿到上一本的画面。
  const bootStart = Date.now()
  await page.goto(`http://127.0.0.1:${port}/_poc/webrender/poc.html`)
  await page.waitForFunction(() => window.ready === true)
  const bootMs = Date.now() - bootStart
  console.log(`页面就绪（冷启动 ${bootMs}ms），viewport 640x820 / 17px / line-height 1.35`)
  const url = '/' + c.file.split('/').map(encodeURIComponent).join('/')
  process.stdout.write(`\n[${c.label}] ... `)
  const t = Date.now()
  const r = await page.evaluate(
    ({ url, name }) => window.poc({ url, name }),
    { url, name: path.basename(c.file) },
  )
  r.label = c.label
  r.file = c.file
  r.bootMs = bootMs
  r.wallMs = Date.now() - t
  report.cases.push(r)
  console.log(`pages=${r.pages} sections=${r.sections} maxSection=${r.maxSectionMs}ms total=${r.time.total}ms cfi=${r.cfiOk}`)
  // 截图固定在正文节，而不是封面或最后一节
  await page.evaluate(() => window.gotoText())
  const turn = await page.evaluate(() => window.turn(10))
  const heapMB = await page.evaluate(() => window.heapMB())
  r.turn = turn
  r.heapMB = heapMB
  await page.locator('#stage').screenshot({ path: path.join(OUT, c.shot) })
}

await browser.close()
server.close()

const outFile = path.join(OUT, 'poc-foliate.json')
fs.writeFileSync(outFile, JSON.stringify(report, null, 2), 'utf8')
console.log(`\n报告 → ${outFile}`)
for (const c of report.cases) {
  console.log(`- ${c.label}: ${c.pages} 页 / ${c.sections} 节 / 最慢节 ${c.maxSectionMs}ms / CFI ${c.cfiOk ? 'ok' : 'fail'} (${c.cfi})`)
}
