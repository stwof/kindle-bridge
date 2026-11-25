import './node_modules/foliate-js/view.js'

const view = document.getElementById('view')
const sleep = ms => new Promise(r => setTimeout(r, ms))

async function loadBook(url, name) {
  const t0 = performance.now()
  const res = await fetch(url)
  if (!res.ok) throw new Error(`fetch ${res.status}`)
  const buf = await res.arrayBuffer()
  const tFetch = performance.now()
  const file = new File([buf], name, { type: 'application/epub+zip' })
  await view.open(file)
  const tOpen = performance.now()
  await view.init({ showTextStart: true })
  const tInit = performance.now()
  return { t0, tFetch, tOpen, tInit }
}

window.poc = async ({ url, name, fontSize = 17, lineHeight = 1.35 }) => {
  const t = await loadBook(url, name)
  // 只改字号与行高；html/body 的 margin/padding 交给 paginator，
  // 它用左右 gap/2 做安全边距，覆盖掉会把列首字裁掉。
  view.renderer.setStyles([`
    html, body {
      font-size: ${fontSize}px !important; line-height: ${lineHeight} !important; }
    body { padding-left: 6px !important; padding-right: 6px !important; }
    p { margin: 0 !important; padding: 0 !important; }
  `])
  await sleep(120)

  const book = view.book
  const total = book.sections.length
  let pages = 0
  const perSection = []
  for (let i = 0; i < total; i++) {
    const start = performance.now()
    // README：goTo 接受 path / section index / CFI；传数字才是节索引
    await view.goTo(i)
    const ms = performance.now() - start   // 只计渲染，不含下面的保险等待
    await sleep(120)
    const p = view.renderer.pages
    pages += p
    const { doc } = view.renderer.getContents()[0] ?? {}
    const chars = doc?.body?.textContent?.replace(/\s+/g, '').length ?? null
    perSection.push({
      index: i, pages: p, ms: Math.round(ms),
      chars,
      charsPerPage: chars && p ? Math.round(chars / p) : null,
      bytes: book.sections[i]?.size ?? null,
      linear: book.sections[i]?.linear ?? null,
    })
  }

  // 第一个「像正文」的节：封面/目录通常只有几十字
  const textIndex = perSection.find(s => (s.chars ?? 0) > 1000)?.index
    ?? perSection.find(s => (s.chars ?? 0) > 200)?.index
    ?? 0
  window.__textIndex = textIndex
  await view.goTo(textIndex)
  await sleep(150)

  let cfi = null
  let cfiOk = false
  let cfiMs = null
  let cfiText = null
  try {
    const { doc, index } = view.renderer.getContents()[0]
    // 分页器会在正文里注入 pg-header / pg-footer，不能拿它们当锚点
    const p = [...doc.body.querySelectorAll('p, div, li')]
      .find(el => !/^pg-/.test(el.id || '')
        && !el.closest('#pg-header, #pg-footer')
        && el.textContent.trim().length > 12)
    const node = p?.firstChild
    if (node) {
      const range = doc.createRange()
      range.setStart(node, Math.min(3, node.textContent.length))
      range.setEnd(node, Math.min(8, node.textContent.length))
      cfi = view.getCFI(index, range)
      cfiText = node.textContent.slice(0, 20)
      const c0 = performance.now()
      const resolved = view.resolveCFI(cfi)
      cfiMs = Math.round(performance.now() - c0)
      cfiOk = !!resolved && typeof resolved.index === 'number'
    }
  } catch (e) {
    cfi = 'ERR:' + e.message
  }

  return {
    title: book.metadata?.title ?? null,
    sections: total,
    pages,
    perSection,
    maxSectionMs: perSection.reduce((a, b) => Math.max(a, b.ms), 0),
    time: {
      fetch: Math.round(t.tFetch - t.t0),
      open: Math.round(t.tOpen - t.tFetch),
      init: Math.round(t.tInit - t.tOpen),
      total: Math.round(performance.now() - t.t0),
    },
    cfi, cfiOk, cfiMs, cfiText, textIndex,
    viewport: { w: view.clientWidth, h: view.clientHeight },
    textLength: book.sections.reduce((a, s) => a + (s.size || 0), 0),
  }
}

window.gotoText = async () => {
  await view.goTo(window.__textIndex ?? 0)
  await sleep(150)
}

window.turn = async (n = 10) => {
  const t = performance.now()
  let done = 0
  for (let i = 0; i < n; i++) {
    try { await view.next() } catch { break }
    done++
  }
  return { avgMs: done ? Math.round((performance.now() - t) / done) : null, done }
}

window.heapMB = () => (performance.memory
  ? Math.round(performance.memory.usedJSHeapSize / 1048576 * 10) / 10
  : null)

window.ready = true
