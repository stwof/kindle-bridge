/* F-02 视觉高亮的浏览器实测（Node + Edge + CDP + 真实 EPUB）。
 *
 * 与 F-01 的验证脚本相互独立：自己的 CDP 客户端、自己的断言器，
 * 但复用 _test/f01-harness-lib.mjs 的浏览器编排（与 v01 同源，避开
 * 「递归删目录触发批量删除守卫」那个坑）。
 *
 * 覆盖验收：
 *   1. 划词 → 正文立即出现背景色高亮；重开书高亮仍在（落库 + 重放）
 *   2. 跨页划词 → 两页都有高亮，且只产生一条标注
 *   3. 换 6 色 / 5 样式 → 新划的用新样式；旧高亮不被批量改
 *   4. 夜间主题下高亮与正文对比度 ≥ 3:1
 *   5. 改字号（触发重排）→ 高亮不丢、不错位、不重复叠加
 *   6. 旧格式标注（无 color/style）加载后按默认样式渲染，不报错
 *   7. 删除标注 → 列表消失且正文高亮同步消失
 *   附：100 条标注重放 < 200ms
 *
 * 用法：node _test/f02-verify.mjs [端口]
 *       node _test/f02-verify.mjs --quick   # 跳过（需要真实 Edge + CDP）
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawnSync } from "node:child_process";
import {
  ROOT, MIME, buildHarness, launchBrowser, serveStatic, makeAssert,
} from "./f01-harness-lib.mjs";

// --quick：跳过浏览器端到端（要起真实 Edge + CDP，冷启动慢）
if (process.argv.includes("--quick")) {
  console.log("--quick：跳过高亮的浏览器端到端（需要真实 Edge + CDP）");
  console.log("\n通过 0 / 失败 0");
  process.exit(0);
}

const PORT = Number(process.argv[2]) || 8802;
const CDP_PORT = 9330;
const FIX = path.join(ROOT, "_test", "f02", "fixtures");

/**
 * 样本不存在就现生成。
 * fixtures 是生成物（不进版本库），所以干净检出后第一次跑必须自己造 ——
 * 否则回归在别人的机器上会因「找不到样本」直接失败。
 */
function ensureFixtures() {
  const need = ["hl-book.epub", "hl-long.epub"];
  if (need.every((f) => fs.existsSync(path.join(FIX, f)))) return true;
  const py = process.env.KB_PYTHON || (process.platform === "win32" ? "python" : "python3");
  const r = spawnSync(py, [path.join(ROOT, "_test", "f02", "gen_fixtures.py")], {
    cwd: ROOT, stdio: "pipe", encoding: "utf-8",
  });
  if (r.status !== 0) {
    console.error("生成 F-02 样本失败:\n" + (r.stdout || "") + (r.stderr || ""));
    return false;
  }
  return need.every((f) => fs.existsSync(path.join(FIX, f)));
}

const t = makeAssert();
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "f02v-"));
const profile = path.join(os.tmpdir(), `f02-profile-${process.pid}`);

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/** WCAG 相对亮度 */
function luminance(hex) {
  const m = /^#?([0-9a-f]{6})$/i.exec((hex || "").trim());
  if (!m) return null;
  const n = parseInt(m[1], 16);
  const ch = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => {
    const s = v / 255;
    return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
  });
  return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2];
}

/** WCAG 对比度 */
function contrast(a, b) {
  const la = luminance(a);
  const lb = luminance(b);
  if (la === null || lb === null) return null;
  const hi = Math.max(la, lb);
  const lo = Math.min(la, lb);
  return (hi + 0.05) / (lo + 0.05);
}

/**
 * "#rrggbb" | "#rgb" | "rgb(r,g,b)" | "rgba(r,g,b,a)" → "#rrggbb"
 *
 * overlayInfo 读的是 computed style，浏览器给的是 "rgb(161, 98, 7)"；
 * 色板里存的是 "#a16207"。比对前必须统一格式，否则永远不相等。
 */
function toHex(s) {
  const t = (s || "").trim();
  if (!t) return "";
  if (t.startsWith("#")) {
    if (t.length === 4) {
      return ("#" + t.slice(1).split("").map((c) => c + c).join("")).toLowerCase();
    }
    return t.toLowerCase();
  }
  const m = /rgba?\(([^)]+)\)/.exec(t);
  if (!m) return "";
  const [r, g, b] = m[1].split(",").map((x) => parseInt(x.trim(), 10));
  if ([r, g, b].some((v) => Number.isNaN(v))) return "";
  return "#" + [r, g, b].map((v) => (v & 255).toString(16).padStart(2, "0")).join("");
}

(async () => {
  // 自保超时：回归里 run-regression.py 也会兜一层，但脚本自己先断，
  // 才能走到 finally 里把 Edge 与静态服务器收干净（否则残留进程占端口）。
  const selfGuard = setTimeout(() => {
    console.error("验证脚本自身超时（240s），强制退出");
    process.exit(99);
  }, 240000);
  selfGuard.unref?.();

  if (!ensureFixtures()) {
    console.error("F-02 样本不可用，验证无法进行");
    process.exit(2);
  }

  const outDir = await buildHarness("highlight");
  const server = await serveStatic(PORT, outDir, {
    "/fixtures/hl-book.epub": { file: path.join(FIX, "hl-book.epub"), type: MIME[".epub"] },
    "/fixtures/hl-long.epub": { file: path.join(FIX, "hl-long.epub"), type: MIME[".epub"] },
  });
  const { cdp, proc } = await launchBrowser(CDP_PORT, profile);
  try {
    const pageErrors = [];
    const consoleWarns = [];
    cdp.on((m) => {
      if (m.method === "Runtime.exceptionThrown") {
        const d = m.exceptionDetails || {};
        pageErrors.push(d.exception?.description || d.text || "unknown");
      }
      if (m.method === "Runtime.consoleAPICalled") {
        const type = m.params.type;
        const text = (m.params.args || [])
          .map((a) => a.value ?? a.description ?? "").join(" ");
        if (type === "error" || type === "warning") {
          consoleWarns.push(`[${type}] ${text}`);
        }
      }
    });
    const hl = () => cdp.eval("return window.__hl || null");
    const waitHl = async (pred, ms = 30000) => {
      const t0 = Date.now();
      while (Date.now() - t0 < ms) {
        const h = await hl();
        if (h && pred(h)) return h;
        await sleep(150);
      }
      return await hl();
    };

    console.log("\n【0】打开书");
    await cdp.send("Page.navigate", { url: `http://127.0.0.1:${PORT}/?book=/fixtures/hl-book.epub` });
    let h = await waitHl((x) => x.ready || x.viewErr, 60000);
    t.ok("书打开成功", !!h.ready, JSON.stringify(h && h.viewErr));
    // 注意：CDP 的 returnByValue 只带得出可序列化的数据，
    // __hl 上的方法必须在 eval 里直接调，不能取出来再调。
    const sectionCount = await cdp.eval("return window.__hl.sectionCount()");
    t.ok("书有 3 节", sectionCount === 3, "sections=" + sectionCount);
    // 色板只取一次，后面换色/对比度/自定义底色多节共用（每节都含 light/dark 两档）。
    const palette = await cdp.eval("return window.__hl.palette");

    // ---------------------------------------------------------------- 验收 1
    console.log("\n【1】划词即显色（不点任何按钮）");
    // 找到「章节标记 ALPHA1」所在文本节点并划它
    const sel = await cdp.eval(`
      const v = window.__hl.view();
      const doc = v.renderer.getContents()[0].doc;
      const walker = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT);
      let n, idx = -1, off = 0;
      while ((n = walker.nextNode())) {
        const i = n.nodeValue.indexOf('ALPHA1');
        if (i >= 0) { idx = walkerNodeIndex(doc, n); off = i; break; }
      }
      function walkerNodeIndex(doc, target) {
        const w = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT);
        let m, i = 0;
        while ((m = w.nextNode())) { if (m === target) return i; i++; }
        return -1;
      }
      return { idx, off };
    `);
    const selRes = await cdp.eval(`
      const v = window.__hl.view();
      const doc = v.renderer.getContents()[0].doc;
      const texts = [];
      const w = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT);
      let n; while ((n = w.nextNode())) texts.push(n);
      const node = texts[${sel.idx}];
      const range = doc.createRange();
      // "ALPHA1" 是 6 个字符 —— 取 5 个只会选到 "ALPHA"
      range.setStart(node, ${sel.off});
      range.setEnd(node, ${sel.off} + 6);
      const s = doc.getSelection();
      s.removeAllRanges(); s.addRange(range);
      node.parentElement.dispatchEvent(new MouseEvent('mouseup', { bubbles: true }));
      return s.toString();
    `);
    t.ok("正文里能划出 ALPHA1", selRes === "ALPHA1", JSON.stringify(selRes));
    await sleep(700);
    h = await hl();
    t.ok("划词后生成了 1 条标注记录", h.records.length === 1, "n=" + h.records.length);
    t.ok("记录里有 cfi 与文本", !!(h.records[0]?.cfi && h.records[0]?.text),
      JSON.stringify(h.records[0] || null));
    const ov1 = await cdp.eval("return window.__hl.overlayInfo()");
    t.ok("正文里画出了高亮图元", ov1.count >= 1, "overlay=" + JSON.stringify(ov1));
    t.ok("高亮是填充样式（有 fill 且非 none）",
      ov1.groups.length > 0 && !!ov1.groups[0].fill && ov1.groups[0].fill !== "none",
      JSON.stringify(ov1.groups[0] || null));

    // 落库检查：内存 store 里应该有 color/style
    const stored = await cdp.eval("return window.__getAnnots()");
    t.ok("落库记录含 color 字段", stored[0] && stored[0].color !== undefined,
      JSON.stringify(stored[0] || null));
    t.ok("落库记录含 style 字段", stored[0] && stored[0].style !== undefined,
      JSON.stringify(stored[0] || null));

    // 重开书 → 重放
    console.log("\n【1b】重开书后高亮仍在（落库 + 重放）");
    await cdp.send("Page.navigate", { url: `http://127.0.0.1:${PORT}/?book=/fixtures/hl-book.epub` });
    h = await waitHl((x) => x.ready || x.viewErr, 60000);
    await sleep(900);
    h = await hl();
    t.ok("重开书后记录仍在", h.records.length === 1, "n=" + h.records.length);
    const ov2 = await cdp.eval("return window.__hl.overlayInfo()");
    t.ok("重开书后正文高亮重放出来了", ov2.count >= 1, "overlay=" + JSON.stringify(ov2));

    // ---------------------------------------------------------------- 验收 2
    console.log("\n【2】跨页划词 → 两页都有高亮，且只产生一条标注");
    const cross = await cdp.eval(`
      const v = window.__hl.view();
      const doc = v.renderer.getContents()[0].doc;
      // 找最长的一段（那段长文本），在它中间划一个跨列的选区
      const paras = [...doc.body.querySelectorAll('p')];
      let target = null, best = 0;
      for (const p of paras) { if (p.textContent.length > best) { best = p.textContent.length; target = p; } }
      const range = doc.createRange();
      // 从段首往后取一大段，跨越列边界
      const tn = target.firstChild;
      range.setStart(tn, 0);
      range.setEnd(tn, Math.min(tn.nodeValue.length, 120));
      const s = doc.getSelection();
      s.removeAllRanges(); s.addRange(range);
      const rects = range.getClientRects().length;
      target.parentElement.dispatchEvent(new MouseEvent('mouseup', { bubbles: true }));
      return { rects, len: range.toString().length };
    `);
    t.ok("选区本身跨了多个矩形（=跨列/跨页）", cross.rects > 1, "rects=" + cross.rects);
    await sleep(800);
    h = await hl();
    t.ok("跨页划词只新增 1 条标注（不是每页一条）", h.records.length === 2,
      "n=" + h.records.length);
    const ovCross = await cdp.eval("return window.__hl.overlayInfo()");
    t.ok("高亮图元覆盖多列（形状数 ≥ 选区矩形数）",
      ovCross.groups.some((g) => g.shapes.length > 1),
      JSON.stringify(ovCross.groups.map((g) => g.shapes.length)));

    // ---------------------------------------------------------------- 验收 3
    console.log("\n【3】换色/换样式：只影响新划的，旧高亮不被批量改");
    const beforeGroups = (await cdp.eval("return window.__hl.overlayInfo()")).groups
      .map((g) => g.fill);
    await cdp.eval("window.__hl.setColor('blue'); window.__hl.setStylePref('underline'); return 1");
    await sleep(200);
    const sel2 = await cdp.eval(`
      const v = window.__hl.view();
      const doc = v.renderer.getContents()[0].doc;
      const texts = [];
      const w = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT);
      let n; while ((n = w.nextNode())) texts.push(n);
      const node = texts.find(x => x.nodeValue.includes('OMEGA1'));
      const off = node.nodeValue.indexOf('OMEGA1');
      const range = doc.createRange();
      range.setStart(node, off); range.setEnd(node, off + 6);
      const s = doc.getSelection(); s.removeAllRanges(); s.addRange(range);
      node.parentElement.dispatchEvent(new MouseEvent('mouseup', { bubbles: true }));
      return s.toString();
    `);
    t.ok("能划出第二处 OMEGA1", sel2 === "OMEGA1", JSON.stringify(sel2));
    await sleep(800);
    h = await hl();
    t.ok("换色后多了一条记录", h.records.length === 3, "n=" + h.records.length);
    const newest = h.records[0];
    t.ok("新记录用的是新样式 underline", newest.style === "underline",
      "style=" + newest.style);
    t.ok("新记录用的是新颜色 blue", newest.color === "blue", "color=" + newest.color);
    const ov3 = await cdp.eval("return window.__hl.overlayInfo()");
    // 落库存的是色板 id（"yellow"/"blue"），画到 overlay 上才是十六进制色值。
    // 断言要点：两种颜色同时存在（旧的是黄、新的是蓝）→ 旧高亮没被批量改。
    // ⚠️ overlayInfo 读的是 computed style（"rgb(...)"），比色前统一成十六进制。
    const fills = ov3.groups.map((g) => toHex(g.fill || ""));
    // 色值从色板里取，不写死 —— 色板调过好几轮，写死会误报。
    // 浅底用 light 档（深色调），深底用 dark 档（亮色调），两档都算。
    const yellows = palette.filter((c) => c.id === "yellow")
      .flatMap((c) => [c.light, c.dark]).map((x) => x.toLowerCase());
    const blues = palette.filter((c) => c.id === "blue")
      .flatMap((c) => [c.light, c.dark]).map((x) => x.toLowerCase());
    t.ok("旧高亮没有被批量改成新颜色（黄与蓝并存）",
      fills.some((f) => yellows.some((y) => f.includes(y)))
      && fills.some((f) => blues.some((b) => f.includes(b))),
      JSON.stringify(fills));
    // 样式区分：underline 与 highlight 都是 fill + rect，靠几何区分 ——
    // underline 的 rect 高是线宽（2px），highlight 的 rect 高是行高（十几 px）。
    // （squiggly/outline 才用 stroke。）
    const maxRectH = (g) => Math.max(0, ...g.shapes.map((s) => s.h));
    const thinGroups = ov3.groups.filter((g) => maxRectH(g) > 0 && maxRectH(g) <= 4).length;
    const blockGroups = ov3.groups.filter((g) => maxRectH(g) > 4).length;
    t.ok("旧高亮样式没被批量改（下划线组与填充组并存）",
      thinGroups >= 1 && blockGroups >= 1,
      `细线组=${thinGroups} 色块组=${blockGroups} ` +
      JSON.stringify(ov3.groups.map((g) => ({ fill: g.fill, maxH: maxRectH(g) }))));

    // 6 色都试一遍（每色划一次，确认色值确实落库）
    console.log("\n【3b】6 种颜色都能落库并渲染");
    t.ok("色板有 6 种颜色", palette.length === 6, "n=" + palette.length);
    for (const [ci, c] of palette.entries()) {
      // 先设默认色，再划词 —— 划词用的是「划词当下的默认色」，
      // 顺序反了就测不到这一色（之前就踩过）。
      await cdp.eval(`window.__hl.setColor(${JSON.stringify(c.id)}); return 1`);
      await sleep(200);
      // 每轮划不同的文字：划同一段会被「同一条高亮不重复记」的去重逻辑拦掉。
      // 样本里的标记是 MARK1..MARK6（按色板顺序编号）。
      const marker = `MARK${ci + 1}`;
      const picked = await cdp.eval(`
        const v = window.__hl.view();
        const doc = v.renderer.getContents()[0].doc;
        const texts = [];
        const w = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT);
        let n; while ((n = w.nextNode())) texts.push(n);
        const marker = ${JSON.stringify(marker)};
        const node = texts.find(x => x.nodeValue.includes(marker));
        if (!node) return 'no-node:' + marker;
        const off = node.nodeValue.indexOf(marker);
        const range = doc.createRange();
        range.setStart(node, off); range.setEnd(node, off + marker.length);
        const s = doc.getSelection(); s.removeAllRanges(); s.addRange(range);
        node.parentElement.dispatchEvent(new MouseEvent('mouseup', { bubbles: true }));
        return s.toString();
      `);
      await sleep(400);
      const st = await cdp.eval("return window.__getAnnots()");
      const withColor = st.filter((r) => r.color === c.id);
      t.ok(`颜色 ${c.id} 能落库`, withColor.length >= 1,
        `选中=${picked} 存了${withColor.length}条`);
      const ovC = await cdp.eval("return window.__hl.overlayInfo()");
      // 断言「这一色被用上了」，而不是钉死某一档 —— 用 light 还是 dark
      // 档取决于当前底色深浅（浅底用深色调才看得见），
      // 断言该跟着实现走，但不能写死某一档，否则换个档位就误报。
      //
      // ⚠️ 比对前要统一成十六进制：overlayInfo 读的是 computed style，
      // 浏览器给的是 "rgb(161, 98, 7)"，不是 "#a16207"。
      const shades = [c.light, c.dark].map((x) => toHex(x.toLowerCase()));
      const drawn = ovC.groups.map((g) => toHex(g.fill || ""));
      t.ok(`颜色 ${c.id} 真的画到了正文上`,
        drawn.some((d) => d && shades.includes(d)),
        JSON.stringify(ovC.groups.map((g) => g.fill)));
    }

    // ---------------------------------------------------------------- 验收 4
    console.log("\n【4】高亮与正文的对比度（两个判据）");
    // 两个判据，别混成一条：
    //   ① 正文可读性（硬门槛 ≥3:1）—— 正文文字压在高亮块上还读不读得清；
    //   ② 高亮可辨识度（参考 ≥1.5）—— 高亮块本身与背景分不分得开。
    //      半透明填充天然达不到 3:1，这是填充样式的固有特性。
    //
    // **这里量的是浏览器里实际渲染出来的颜色**，不是拿源码里的常量算：
    //   - 不透明度：从 overlay 的 `<g>` 上读 computed opacity。
    //     foliate 把不透明度写成 `var(--overlayer-highlight-opacity, .3)`，
    //     变量没生效时会静默回退到 .3 —— 那时"测出来的对比度"全是假的。
    //   - 底色/文字色：从 iframe 的 body 上读 computed background-color / color。
    //   - 合成模型：色块压在文字**之上**，所以看到的文字 = mix(色块, 文字, α)，
    //     看到的背景 = mix(色块, 底色, α)。只拿「文字色 vs 色块」比是错的。
    const PAPER_BG = "#fbfaf7";
    const PAPER_TEXT = "#1f2430";
    const NIGHT_BG = "#151821";
    const NIGHT_TEXT = "#d6d9e0";

    /** sRGB 混色：色块以 α 压在 base 之上 */
    const mixHex = (fg, base, a) => {
      const p = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
      const f = p(fg), b = p(base);
      const out = f.map((v, i) => Math.round(v * a + b[i] * (1 - a)));
      return "#" + out.map((v) => v.toString(16).padStart(2, "0")).join("");
    };

    // 取真实渲染出来的高亮样式
    const readRendered = async () => JSON.parse(await cdp.eval(
      "return JSON.stringify(window.__hl.renderedStyle())"));

    let rd = await readRendered();
    const alphaLight = Number(rd.opacity);
    t.ok("overlay 上真实生效的不透明度不是 foliate 默认的 .3",
      rd.opacity !== null && Math.abs(alphaLight - 0.3) > 0.01,
      `opacity=${rd.opacity} (hostVar=${rd.hostVar})`);
    t.ok("宿主页上确实写了 --overlayer-highlight-opacity",
      rd.hostVar !== "", `hostVar=${JSON.stringify(rd.hostVar)}`);
    t.ok("iframe 底色是当前主题的纸白（说明样式真的套上了）",
      toHex(rd.bg) === PAPER_BG, `bg=${rd.bg}`);

    // 浅色主题实测：逐色算「文字被色块染色后 vs 底被染色后」
    for (const c of palette) {
      const shade = c.light.toLowerCase();  // 浅底用深色调（亮色在白纸上不可辨）
      const bgEff = mixHex(shade, PAPER_BG, alphaLight);
      const textEff = mixHex(shade, PAPER_TEXT, alphaLight);
      const pVsBg = contrast(bgEff, PAPER_BG);
      const pTextR = contrast(textEff, bgEff);
      t.ok(`浅色正文文字压在 ${c.id} 高亮上可读（≥3:1）`,
        pTextR !== null && pTextR >= 3,
        `${c.id} shade=${shade} a=${alphaLight} 文字=${pTextR && pTextR.toFixed(2)}`);
      t.ok(`浅色高亮 ${c.id} 本身可辨识（≥1.5）`,
        pVsBg !== null && pVsBg >= 1.5,
        `${c.id} mix=${bgEff} vsBg=${pVsBg && pVsBg.toFixed(2)}`);
    }

    // 夜间主题：切过去再量一次（不透明度与色档都应变化）
    await cdp.eval("window.__hl.setTheme('night'); return 1");
    await sleep(1500);
    rd = await readRendered();
    const alphaNightReal = Number(rd.opacity);
    t.ok("夜间主题下不透明度切到 0.46",
      Math.abs(alphaNightReal - 0.46) < 0.02, `opacity=${alphaNightReal}`);
    t.ok("夜间主题下 iframe 底色真的变深了（样式套上了）",
      toHex(rd.bg) === NIGHT_BG, `bg=${rd.bg}`);
    for (const c of palette) {
      const shade = c.dark.toLowerCase();  // 深底用亮色调
      const bgEff = mixHex(shade, NIGHT_BG, alphaNightReal);
      const textEff = mixHex(shade, NIGHT_TEXT, alphaNightReal);
      const vsBg = contrast(bgEff, NIGHT_BG);
      const textR = contrast(textEff, bgEff);
      t.ok(`夜间高亮 ${c.id} 与底色可辨识（≥1.5）`,
        vsBg !== null && vsBg >= 1.5,
        `${c.id} mix=${bgEff} vsBg=${vsBg && vsBg.toFixed(2)}`);
      t.ok(`夜间正文文字压在 ${c.id} 高亮上仍可读（≥3:1）`,
        textR !== null && textR >= 3,
        `${c.id} 文字=${textR && textR.toFixed(2)}`);
      // 线型样式不透明，判据不同：线 vs 底 ≥ 3:1
      const lineVsBg = contrast(shade, NIGHT_BG);
      t.ok(`夜间线型 ${c.id} 的线与底色可辨（≥3:1）`,
        lineVsBg !== null && lineVsBg >= 3,
        `${c.id} shade=${shade} vsBg=${lineVsBg && lineVsBg.toFixed(2)}`);
    }
    // 切回浅色
    await cdp.eval("window.__hl.setTheme('paper'); return 1");
    await sleep(1200);

    // ---------------------------------------- custom 主题 + 用户自选深色底
    console.log("\n【4b】custom 主题 + 用户自选深色底 → 按底色亮度选色档");
    await cdp.eval("window.__hl.setCustomBg('#101418'); return 1");
    await sleep(1500);
    rd = await readRendered();
    t.ok("custom 深色底下不透明度切到深底档 0.46",
      Math.abs(Number(rd.opacity) - 0.46) < 0.02, `opacity=${rd.opacity}`);
    t.ok("custom 深色底下 iframe 底色真的变了",
      toHex(rd.bg) === "#101418", `bg=${rd.bg}`);
    // 深底必须用亮色调 —— 深色调在深底上糊成一片
    const ovCustom = await cdp.eval("return window.__hl.overlayInfo()");
    const brightTier = palette.map((c) => toHex(c.dark.toLowerCase()));
    const deepTier = palette.map((c) => toHex(c.light.toLowerCase()));
    const drawnCustom = ovCustom.groups.map((g) => toHex(g.fill || ""));
    t.ok("custom 深色底下高亮用的是亮色调（深色调会糊成一片）",
      drawnCustom.some((d) => d && brightTier.includes(d)),
      JSON.stringify(ovCustom.groups.map((g) => g.fill)));
    t.ok("custom 深色底下不再用深色调（旧图元应已按新档位重画）",
      !drawnCustom.some((d) => d && deepTier.includes(d)),
      JSON.stringify(ovCustom.groups.map((g) => g.fill)));
    // 亮色调在深底上的可辨识度
    for (const c of palette) {
      const shade = c.dark.toLowerCase();
      const vsBg = contrast(shade, "#101418");
      t.ok(`custom 深色底上 ${c.id} 高亮可辨（≥1.5）`,
        vsBg !== null && vsBg >= 1.5,
        `${c.id} vsBg=${vsBg && vsBg.toFixed(2)}`);
    }
    // 切回纸白
    await cdp.eval("window.__hl.setTheme('paper'); return 1");
    await sleep(1200);

    // ---------------------------------------------------------------- 验收 5
    console.log("\n【5】改字号（触发重排）→ 高亮不丢、不错位、不重复叠加");
    const ovBefore = await cdp.eval("return window.__hl.overlayInfo()");
    const shapesBefore = ovBefore.groups.flatMap((g) => g.shapes);
    await cdp.eval("await window.__hl.setFontSize(30); return 1");
    await sleep(1200);
    const ovAfter = await cdp.eval("return window.__hl.overlayInfo()");
    t.ok("改字号后高亮没丢", ovAfter.count >= 1,
      `before=${ovBefore.count} after=${ovAfter.count}`);
    // 「不重复叠加」看的是**图元组数**（一条标注 = 一个 g），
    // 不是矩形个数 —— 字号变大后同一段文字会占更多列，
    // 矩形数变多是对的（跨页高亮本就多矩形），组数变多才是重复画。
    t.ok("改字号后没有重复叠加（标注组数不变）",
      ovAfter.count <= ovBefore.count,
      `before=${ovBefore.count} after=${ovAfter.count}`);
    const shapesAfter = ovAfter.groups.flatMap((g) => g.shapes);
    t.ok("改字号后每条标注都有图形（没有画空）",
      ovAfter.groups.every((g) => g.shapes.length >= 1),
      JSON.stringify(ovAfter.groups.map((g) => g.shapes.length)));
    // 位置应该变了（字号变大 → 文本重排 → 矩形坐标变化）
    const moved = shapesBefore.length > 0 && shapesAfter.length > 0 &&
      JSON.stringify(shapesBefore) !== JSON.stringify(shapesAfter);
    t.ok("改字号后图形位置随之更新（重绘生效）", moved,
      `before=${JSON.stringify(shapesBefore[0])} after=${JSON.stringify(shapesAfter[0])}`);

    // 「连拖 3 次字号滑块」—— 高频操作最容易暴露重复叠加的问题
    console.log("\n【5b】连改 3 次字号（模拟拖滑块）→ 不重复叠加");
    const ovB2 = await cdp.eval("return window.__hl.overlayInfo()");
    for (const px of [22, 26, 19]) {
      await cdp.eval(`await window.__hl.setFontSize(${px}); return 1`);
      await sleep(400);
    }
    await sleep(1200);
    const ovA2 = await cdp.eval("return window.__hl.overlayInfo()");
    t.ok("连改 3 次字号后标注组数不翻倍",
      ovA2.count <= ovB2.count,
      `before=${ovB2.count} after=${ovA2.count}`);
    t.ok("连改 3 次字号后高亮没丢",
      ovA2.count >= 1, `after=${ovA2.count}`);
    t.ok("连改 3 次字号后没有画空的标注",
      ovA2.groups.every((g) => g.shapes.length >= 1),
      JSON.stringify(ovA2.groups.map((g) => g.shapes.length)));

    // ---------------------------------------------------------------- 验收 6
    console.log("\n【6】旧格式标注（无 color/style）能加载且按默认样式渲染");
    // 先从活页面取一个**真实可解析**的 CFI：手写的 CFI（/6/2!/4/2/1:0）
    // 在这份样本上解不出 Range —— 那样测的是「CFI 失效」，
    // 不是「旧格式记录能不能正常渲染」。删掉它也要能真的删掉。
    const realCfi = await cdp.eval(`
      const v = window.__hl.view();
      const c = v.renderer.getContents()[0];
      const doc = c.doc;
      const texts = [];
      const w = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT);
      let n; while ((n = w.nextNode())) texts.push(n);
      const node = texts.find(x => x.nodeValue.includes('OMEGA1'));
      if (!node) return '';
      const off = node.nodeValue.indexOf('OMEGA1');
      const range = doc.createRange();
      range.setStart(node, off); range.setEnd(node, off + 6);
      return v.getCFI(c.index, range);
    `);
    t.ok("能取到真实可解析的 CFI", !!realCfi && realCfi.includes("epubcfi("),
      "cfi=" + realCfi);
    const oldAnnots = [{
      id: "old000000001",
      text: "旧格式标注",
      cfi: realCfi,
      note: "",
      chapter: "第 1 节",
      at: 1700000000,
      // 故意不带 color / style —— 老版本格式
    }];
    await cdp.eval(`window.__seedAnnots(${JSON.stringify(oldAnnots)}); return 1`);
    await cdp.eval("await window.__hl.reload(); return 1");
    await sleep(900);
    h = await hl();
    t.ok("旧格式标注加载不报错", h.records.length === 1,
      "n=" + h.records.length + " broken=" + JSON.stringify(h.broken));
    t.ok("旧记录按默认样式渲染（style=highlight）",
      h.records[0]?.style === "highlight", "style=" + h.records[0]?.style);
    t.ok("旧记录没有 color 时用默认色（空串=跟随主题）",
      h.records[0]?.color === "", "color=" + JSON.stringify(h.records[0]?.color));
    t.ok("旧记录不算失效", (h.broken || []).length === 0,
      "broken=" + JSON.stringify(h.broken));
    const ovOld = await cdp.eval("return window.__hl.overlayInfo()");
    t.ok("旧记录也能画出高亮", ovOld.count >= 1,
        "overlay=" + JSON.stringify(ovOld));
    // 「不重写历史文件」在 Python 侧用**逐字节比对**断言
    // （见 _test/test-reader.py 的「读取旧记录不会改写历史文件（逐字节相同）」）。
    // 这里只能验证前端没有把旧记录改写成新格式再回写。
    const storeAfterLoad = await cdp.eval("return window.__getAnnots()");
    t.ok("加载旧记录后存储里仍是旧格式（没有被补写成新格式）",
      storeAfterLoad.length === 1
      && storeAfterLoad[0].color === undefined
      && storeAfterLoad[0].style === undefined,
      JSON.stringify(storeAfterLoad[0] || null));

    // ------------------------------------------------- 坏数据：单条失败不影响整批
    console.log("\n【6b】坏数据（CFI 失效）与正常标注混在一起 → 整批不失败");
    await cdp.send("Page.navigate", { url: `http://127.0.0.1:${PORT}/?book=/fixtures/hl-book.epub` });
    h = await waitHl((x) => x.ready || x.viewErr, 60000);
    await sleep(900);
    const goodCfi = await cdp.eval(`
      const v = window.__hl.view();
      const c = v.renderer.getContents()[0];
      const doc = c.doc;
      const texts = [];
      const w = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT);
      let n; while ((n = w.nextNode())) texts.push(n);
      const node = texts.find(x => x.nodeValue.includes('OMEGA1'));
      const off = node.nodeValue.indexOf('OMEGA1');
      const range = doc.createRange();
      range.setStart(node, off); range.setEnd(node, off + 6);
      return v.getCFI(c.index, range);
    `);
    const mixed = [
      // 坏数据：CFI 格式损坏
      { id: "brk000000001", text: "CFI 格式损坏", cfi: "这不是一个合法的 CFI",
        note: "", chapter: "第 1 节", at: 1700000001, color: "yellow", style: "highlight" },
      // 坏数据：指向不存在的节
      { id: "brk000000002", text: "指向不存在的节", cfi: "epubcfi(/6/999!/4/2/1:0)",
        note: "", chapter: "第 99 节", at: 1700000002, color: "yellow", style: "highlight" },
      // 正常数据
      { id: "ok0000000001", text: "正常标注甲", cfi: goodCfi,
        note: "", chapter: "第 1 节", at: 1700000003, color: "yellow", style: "highlight" },
    ];
    await cdp.eval(`window.__seedAnnots(${JSON.stringify(mixed)}); return 1`);
    await cdp.eval("await window.__hl.reload(); return 1");
    await sleep(1000);
    h = await hl();
    t.ok("混合加载整批没失败（3 条都读进来了）", h.records.length === 3,
      "n=" + h.records.length);
    t.ok("坏数据被标记为失效", (h.broken || []).length >= 1,
      "broken=" + JSON.stringify((h.broken || []).map((b) => b.text)));
    const ovMixed = await cdp.eval("return window.__hl.overlayInfo()");
    t.ok("正常的那条照样画出来了（坏数据没拖垮整批）",
      ovMixed.count >= 1, "overlay=" + ovMixed.count);
    t.ok("坏数据没被画出来（只画正常的）", ovMixed.count < 3,
      "overlay 组数=" + ovMixed.count);

    // ---------------------------------------------------------------- 验收 7
    console.log("\n【7】删除标注 → 列表消失且正文高亮同步消失");
    // 先重新加载到干净状态：前面几轮划的词都还在 overlay 上，
    // 混在一起数不清「删掉一条后少了几组」。
    // 同时把存储清空 —— 否则「删掉后再划」那几轮留下的记录会混进来。
    await cdp.eval("window.__seedAnnots([]); return 1");
    await cdp.send("Page.navigate", { url: `http://127.0.0.1:${PORT}/?book=/fixtures/hl-book.epub` });
    h = await waitHl((x) => x.ready || x.viewErr, 60000);
    await sleep(900);
    // 存一条可定位的标注
    await cdp.eval(`
      const v = window.__hl.view();
      const c = v.renderer.getContents()[0];
      const doc = c.doc;
      const texts = [];
      const w = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT);
      let n; while ((n = w.nextNode())) texts.push(n);
      const node = texts.find(x => x.nodeValue.includes('OMEGA1'));
      const off = node.nodeValue.indexOf('OMEGA1');
      const range = doc.createRange();
      range.setStart(node, off); range.setEnd(node, off + 6);
      const s = doc.getSelection(); s.removeAllRanges(); s.addRange(range);
      node.parentElement.dispatchEvent(new MouseEvent('mouseup', { bubbles: true }));
      return 1;
    `);
    await sleep(700);
    h = await hl();
    t.ok("删除前有 1 条标注", h.records.length === 1, "n=" + h.records.length);
    const beforeDel = await cdp.eval("return window.__hl.overlayInfo()");
    t.ok("删除前正文有高亮", beforeDel.count >= 1, "overlay=" + beforeDel.count);
    const targetId = h.records[0]?.id;
    await cdp.eval(`await window.__hl.remove(${JSON.stringify(targetId)}); return 1`);
    await sleep(700);
    h = await hl();
    t.ok("删除后列表里没有了", h.records.length === 0, "n=" + h.records.length);
    const afterDel = await cdp.eval("return window.__hl.overlayInfo()");
    t.ok("删除后正文高亮同步消失",
      afterDel.count < beforeDel.count,
      `before=${beforeDel.count} after=${afterDel.count}`);
    const store2 = await cdp.eval("return window.__getAnnots()");
    t.ok("删除后存储里也没有了", store2.length === 0, "n=" + store2.length);

    // ---------------------------------------- 删除后再划同一段，必须能重新划上
    console.log("\n【7b】删掉后再划同一段 → 能重新划上（去重标记不能比高亮活得更久）");
    await cdp.eval("window.__seedAnnots([]); return 1");
    await cdp.send("Page.navigate", { url: `http://127.0.0.1:${PORT}/?book=/fixtures/hl-book.epub` });
    h = await waitHl((x) => x.ready || x.viewErr, 60000);
    await sleep(900);
    const pickOmega = `
      const v = window.__hl.view();
      const c = v.renderer.getContents()[0];
      const doc = c.doc;
      const texts = [];
      const w = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT);
      let n; while ((n = w.nextNode())) texts.push(n);
      const node = texts.find(x => x.nodeValue.includes('OMEGA1'));
      const off = node.nodeValue.indexOf('OMEGA1');
      const range = doc.createRange();
      range.setStart(node, off); range.setEnd(node, off + 6);
      const s = doc.getSelection(); s.removeAllRanges(); s.addRange(range);
      node.parentElement.dispatchEvent(new MouseEvent('mouseup', { bubbles: true }));
      return 1;
    `;
    await cdp.eval(pickOmega);
    await sleep(700);
    h = await hl();
    t.ok("第一次划上了", h.records.length === 1, "n=" + h.records.length);
    await cdp.eval(`await window.__hl.remove(${JSON.stringify(h.records[0]?.id)}); return 1`);
    await sleep(600);
    // 再划同一段
    await cdp.eval(pickOmega);
    await sleep(800);
    h = await hl();
    t.ok("删掉后能重新划上同一段", h.records.length === 1,
      `n=${h.records.length}（0=去重标记没清，划了没反应）`);

    // ---------------------------------------- 笔记按钮复用高亮链
    console.log("\n【7c】「✎ 笔记」复用高亮链 → 正文里也有高亮、颜色不被改掉");
    // 模拟 Reader.tsx 的接线：useMarks 收到 onAnnotate 回调 → highlights.highlight
    const noteReuse = await cdp.eval(`
      const v = window.__hl.view();
      const c = v.renderer.getContents()[0];
      const doc = c.doc;
      const texts = [];
      const w = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT);
      let n; while ((n = w.nextNode())) texts.push(n);
      const node = texts.find(x => x.nodeValue.includes('MARK1'));
      const off = node.nodeValue.indexOf('MARK1');
      const range = doc.createRange();
      range.setStart(node, off); range.setEnd(node, off + 5);
      const s = doc.getSelection(); s.removeAllRanges(); s.addRange(range);
      // 走「笔记」那条链（等价于 useMarks 注入 onAnnotate → highlights.highlight）
      const rec = await window.__hl.highlight(
        s.toString(), v.getCFI(c.index, range), '第 1 节', 'yellow', 'highlight');
      return JSON.stringify({ ok: !!rec, color: rec && rec.color, style: rec && rec.style });
    `);
    await sleep(700);
    const noteState = JSON.parse(noteReuse);
    t.ok("笔记走的是高亮链（拿到带样式的记录）",
      noteState.ok && noteState.color === "yellow" && noteState.style === "highlight",
      noteReuse);
    const ovNote = await cdp.eval("return window.__hl.overlayInfo()");
    t.ok("笔记后正文里有高亮（不再是「只存不画」）", ovNote.count >= 1,
      "overlay=" + ovNote.count);

    // ---------------------------------------- 高亮盖在正确的文字上
    console.log("\n【7d】高亮落在正确的文字上（不是只数图元个数）");
    await cdp.eval("window.__seedAnnots([]); return 1");
    await cdp.send("Page.navigate", { url: `http://127.0.0.1:${PORT}/?book=/fixtures/hl-book.epub` });
    h = await waitHl((x) => x.ready || x.viewErr, 60000);
    await sleep(900);
    // 划一段特定文字
    await cdp.eval(`
      const v = window.__hl.view();
      const c = v.renderer.getContents()[0];
      const doc = c.doc;
      const texts = [];
      const w = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT);
      let n; while ((n = w.nextNode())) texts.push(n);
      const node = texts.find(x => x.nodeValue.includes('MARK2'));
      const off = node.nodeValue.indexOf('MARK2');
      const range = doc.createRange();
      range.setStart(node, off); range.setEnd(node, off + 5);
      const s = doc.getSelection(); s.removeAllRanges(); s.addRange(range);
      node.parentElement.dispatchEvent(new MouseEvent('mouseup', { bubbles: true }));
      return 1;
    `);
    await sleep(800);
    const cover = JSON.parse(await cdp.eval(
      "return JSON.stringify(window.__hl.checkCover('MARK2'))"));
    t.ok("高亮正好盖在 MARK2 这几个字上",
      cover.ok, JSON.stringify(cover));
    // 反证：MARK1 没被划，不该有高亮盖在上面
    const coverOther = JSON.parse(await cdp.eval(
      "return JSON.stringify(window.__hl.checkCover('MARK5'))"));
    t.ok("没划过的 MARK5 上没有高亮",
      !coverOther.ok, JSON.stringify(coverOther));

    // ---------------------------------------------------------------- 临时高亮通道
    console.log("\n【8】临时高亮通道：不落库、与用户高亮共存、只清临时那批");
    await cdp.eval("window.__seedAnnots([]); return 1");
    await cdp.send("Page.navigate", { url: `http://127.0.0.1:${PORT}/?book=/fixtures/hl-book.epub` });
    h = await waitHl((x) => x.ready || x.viewErr, 60000);
    await sleep(900);
    const ovCount = async () => (await cdp.eval("return window.__hl.overlayInfo()")).groups.length;
    const cfiOf = async (marker) => cdp.eval(`
      const v = window.__hl.view();
      const c = v.renderer.getContents()[0];
      const doc = c.doc;
      const texts = []; const w = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT);
      let n; while ((n = w.nextNode())) texts.push(n);
      const marker = ${JSON.stringify(marker)};
      const node = texts.find(x => x.nodeValue.includes(marker));
      if (!node) return '';
      const off = node.nodeValue.indexOf(marker);
      const range = doc.createRange();
      range.setStart(node, off); range.setEnd(node, off + marker.length);
      return v.getCFI(c.index, range);
    `);
    const blueFill = toHex((palette.find((c) => c.id === "blue") || palette[2]).light.toLowerCase());
    const yellowFill = toHex((palette.find((c) => c.id === "yellow") || palette[0]).light.toLowerCase());
    const pinkFill = toHex((palette.find((c) => c.id === "pink") || palette[3]).light.toLowerCase());

    // 先在 MARK2 上落一条用户黄高亮
    const cfi2 = await cfiOf("MARK2");
    t.ok("能取到 MARK2 的 CFI（临时通道用）", !!cfi2 && cfi2.includes("epubcfi("), "cfi=" + cfi2);
    const userRec = await cdp.eval(`return await window.__hl.highlight(
      'MARK2', ${JSON.stringify(cfi2)}, '第 1 节', 'yellow', 'highlight')`);
    t.ok("用户黄高亮已落库", !!userRec && !!userRec.id, JSON.stringify(userRec));
    // 落库成功 ≠ 前端 records 已回填：highlight() 乐观更新后 reload 是异步的。
    // 必须等到 records 里确实出现这条，否则下面「记录数不变」的基线会取到 0，
    // 在机器较慢/时序不同时误报（回归里就踩过：单跑 126/0，串跑 122/4）。
    let recCount = (await hl()).records.length;
    for (let i = 0; i < 40 && recCount < 1; i++) {
      await sleep(100);
      recCount = (await hl()).records.length;
    }
    t.ok("用户黄高亮回填到 records（测量基线就位）", recCount === 1, "records=" + recCount);
    const groupsUser = await ovCount();
    t.ok("用户高亮已在正文画出图元", groupsUser >= 1, "groups=" + groupsUser);

    // 同一段画蓝色临时高亮
    await cdp.eval(`await window.__hl.drawTransient(
      ${JSON.stringify(cfi2)}, 'highlight', 'blue'); return 1`);
    await sleep(300);
    const groupsBoth = await ovCount();
    t.ok("临时高亮在正文画出新图元", groupsBoth === groupsUser + 1,
      `before=${groupsUser} after=${groupsBoth}`);
    t.ok("画临时高亮不落库（记录数不变）", (await hl()).records.length === recCount,
      "records=" + (await hl()).records.length);
    const fillsBoth = (await cdp.eval("return window.__hl.overlayInfo()")).groups
      .map((g) => toHex(g.fill || ""));
    t.ok("临时高亮用的是调用方给的蓝色", fillsBoth.includes(blueFill),
      JSON.stringify(fillsBoth));
    t.ok("用户黄高亮仍与蓝色临时高亮共存", fillsBoth.includes(yellowFill),
      JSON.stringify(fillsBoth));

    // 清临时：只删临时那批，用户高亮与落库记录都不动
    await cdp.eval("await window.__hl.clearTransient(); return 1");
    await sleep(300);
    const groupsAfterClear = await ovCount();
    t.ok("clearTransient 后临时图元消失", groupsAfterClear === groupsUser,
      `expect=${groupsUser} got=${groupsAfterClear}`);
    const fillsAfterClear = (await cdp.eval("return window.__hl.overlayInfo()")).groups
      .map((g) => toHex(g.fill || ""));
    t.ok("clearTransient 没擦掉用户黄高亮", fillsAfterClear.includes(yellowFill),
      JSON.stringify(fillsAfterClear));
    t.ok("clearTransient 没动落库记录数", (await hl()).records.length === recCount,
      "records=" + (await hl()).records.length);

    // 没有用户高亮的另一段：单独画临时高亮也能画、能清
    const cfi5 = await cfiOf("MARK5");
    t.ok("能取到 MARK5 的 CFI（无用户高亮）", !!cfi5 && cfi5.includes("epubcfi("), "cfi=" + cfi5);
    await cdp.eval(`await window.__hl.drawTransient(
      ${JSON.stringify(cfi5)}, 'highlight', 'pink'); return 1`);
    await sleep(300);
    const groupsTmpOnly = await ovCount();
    t.ok("无用户高亮处也能单独画临时高亮", groupsTmpOnly === groupsUser + 1,
      `expect=${groupsUser + 1} got=${groupsTmpOnly}`);
    t.ok("单独临时高亮也不落库", (await hl()).records.length === recCount,
      "records=" + (await hl()).records.length);
    const fillsTmpOnly = (await cdp.eval("return window.__hl.overlayInfo()")).groups
      .map((g) => toHex(g.fill || ""));
    t.ok("单独临时高亮用的是粉色", fillsTmpOnly.includes(pinkFill),
      JSON.stringify(fillsTmpOnly));
    // 同一句连画两次不应叠加（Overlayer.add 先 remove 同 key）
    await cdp.eval(`await window.__hl.drawTransient(
      ${JSON.stringify(cfi5)}, 'highlight', 'pink'); return 1`);
    await sleep(300);
    t.ok("同一 cfi 重画临时高亮不叠加", (await ovCount()) === groupsTmpOnly,
      `groups=${await ovCount()}`);
    await cdp.eval("await window.__hl.clearTransient(); return 1");
    await sleep(300);
    t.ok("清掉单独临时高亮后只剩用户高亮", (await ovCount()) === groupsUser,
      `expect=${groupsUser} got=${await ovCount()}`);
    t.ok("整轮临时通道后落库记录数始终不变", (await hl()).records.length === recCount,
      "records=" + (await hl()).records.length);

    // ---------------------------------------------------- F-03 划词前后文
    // 这条链路以前从没被端到端验证过：
    //   浏览器划词 → selectionContext() 取上下文 → addAnnotation → 落库
    // Python 侧测的是 add_annot 直调（绕过前端取上下文的逻辑），
    // 浏览器侧又因为 harness 的 mock 吞字段而测不到。
    // mock 修好（e33a220）之后，这条链才有条件被真正守住。
    console.log("\n【9】F-03 前后文：长段落划词 → 上下文逐字落库");
    await cdp.eval("window.__seedAnnots([]); return 1");
    await cdp.send("Page.navigate", { url: `http://127.0.0.1:${PORT}/?book=/fixtures/hl-book.epub` });
    h = await waitHl((x) => x.ready || x.viewErr, 60000);
    await sleep(900);
    // 找正文里最长的文本节点（样章末尾那段 ~800 字的长文），在中部选 6 个字，
    // 这样前后各有 30 字可用（短段落测不出东西）。
    const longSel = await cdp.eval(`
      const v = window.__hl.view();
      const doc = v.renderer.getContents()[0].doc;
      const w = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT);
      let n, best = null, bestLen = 0;
      while ((n = w.nextNode())) {
        const len = n.nodeValue.length;
        if (len > bestLen) { bestLen = len; best = n; }
      }
      if (!best) return { err: 'no-text-node' };
      const node = best;
      const mid = Math.floor(node.nodeValue.length / 2);
      const range = doc.createRange();
      range.setStart(node, mid);
      range.setEnd(node, mid + 6);
      const s = doc.getSelection();
      s.removeAllRanges(); s.addRange(range);
      node.parentElement.dispatchEvent(new MouseEvent('mouseup', { bubbles: true }));
      return { text: node.nodeValue, mid, len: bestLen, selected: s.toString() };
    `);
    t.ok("能取到正文里最长的文本节点（>300 字）",
      !!longSel.text && longSel.len > 300, JSON.stringify({ len: longSel.len }));
    const expPre = longSel.text.slice(Math.max(0, longSel.mid - 30), longSel.mid).trim();
    const expPost = longSel.text.slice(longSel.mid + 6, longSel.mid + 36).trim();
    await sleep(900);
    h = await hl();
    t.ok("长段落划词后落了一条记录", h.records.length === 1, "n=" + h.records.length);
    const rec = h.records[0] || {};
    t.ok("记录里 pre 非空", !!rec.pre, JSON.stringify(rec.pre));
    t.ok("记录里 post 非空", !!rec.post, JSON.stringify(rec.post));
    t.ok("pre 与选区上下文逐字相等", rec.pre === expPre,
      `got=${JSON.stringify(rec.pre)} want=${JSON.stringify(expPre)}`);
    t.ok("post 与选区上下文逐字相等", rec.post === expPost,
      `got=${JSON.stringify(rec.post)} want=${JSON.stringify(expPost)}`);
    t.ok("pre 长度 ≤ 30", (rec.pre || "").length <= 30, "len=" + (rec.pre || "").length);
    t.ok("post 长度 ≤ 30", (rec.post || "").length <= 30, "len=" + (rec.post || "").length);
    // 落库断言按 text 匹配，不靠 [0] 索引 —— store 里若还有别的记录，
    // 取下标会拿到不相干的一条，断言就变成假失败。
    const storedCtx = await cdp.eval(`return (window.__getAnnots() || [])
      .find(r => r.text === ${JSON.stringify(longSel.selected)}) || null`);
    t.ok("落库记录里也带着 pre（mock 没吞字段）", !!storedCtx && storedCtx.pre === expPre,
      JSON.stringify(storedCtx));
    t.ok("落库记录里也带着 post（mock 没吞字段）", !!storedCtx && storedCtx.post === expPost,
      JSON.stringify(storedCtx));

    console.log("\n【9b】短段落降级：pre/post 是空串，不是 undefined，记录照常落库");
    await cdp.eval("window.__seedAnnots([]); return 1");
    await cdp.send("Page.navigate", { url: `http://127.0.0.1:${PORT}/?book=/fixtures/hl-book.epub` });
    h = await waitHl((x) => x.ready || x.viewErr, 60000);
    await sleep(900);
    // 整段划完（段落只有 9 个字：前后都没有可用上下文）
    const shortSel = await cdp.eval(`
      const v = window.__hl.view();
      const doc = v.renderer.getContents()[0].doc;
      const texts = []; const w = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT);
      let n; while ((n = w.nextNode())) texts.push(n);
      const node = texts.find(x => x.nodeValue.includes('色标 MARK1'));
      if (!node) return { err: 'no-node' };
      const range = doc.createRange();
      range.setStart(node, 0);
      range.setEnd(node, node.nodeValue.length);
      const s = doc.getSelection(); s.removeAllRanges(); s.addRange(range);
      node.parentElement.dispatchEvent(new MouseEvent('mouseup', { bubbles: true }));
      return { text: node.nodeValue, selected: s.toString() };
    `);
    await sleep(900);
    h = await hl();
    const shortRec = h.records[0] || {};
    t.ok("短段落划词也落了记录", h.records.length === 1, "n=" + h.records.length);
    t.ok("短段落 pre 是空串（不是 undefined）", shortRec.pre === "",
      JSON.stringify(shortRec.pre));
    t.ok("短段落 post 是空串（不是 undefined）", shortRec.post === "",
      JSON.stringify(shortRec.post));
    t.ok("短段落记录内容没丢", shortRec.text === shortSel.selected,
      JSON.stringify({ got: shortRec.text, want: shortSel.selected }));

    console.log("\n【9c】跨节点选区：走 commonAncestorContainer 兜底分支");
    await cdp.eval("window.__seedAnnots([]); return 1");
    await cdp.send("Page.navigate", { url: `http://127.0.0.1:${PORT}/?book=/fixtures/hl-book.epub` });
    h = await waitHl((x) => x.ready || x.viewErr, 60000);
    await sleep(900);
    // 选区跨两个 <p>：MARK2 的尾部 → MARK3 的开头（start/end 是不同文本节点）
    const crossSel = await cdp.eval(`
      const v = window.__hl.view();
      const doc = v.renderer.getContents()[0].doc;
      const texts = []; const w = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT);
      let n; while ((n = w.nextNode())) texts.push(n);
      const a = texts.find(x => x.nodeValue.includes('色标 MARK2'));
      const b = texts.find(x => x.nodeValue.includes('色标 MARK3'));
      if (!a || !b) return { err: 'nodes-not-found' };
      const offA = a.nodeValue.length - 2;
      const offB = 2;
      const range = doc.createRange();
      range.setStart(a, offA);
      range.setEnd(b, offB);
      const s = doc.getSelection(); s.removeAllRanges(); s.addRange(range);
      a.parentElement.dispatchEvent(new MouseEvent('mouseup', { bubbles: true }));
      return { aText: a.nodeValue, bText: b.nodeValue, offA, offB, selected: s.toString() };
    `);
    await sleep(900);
    h = await hl();
    const crossRec = h.records[0] || {};
    if (h.records.length !== 1) {
      // 跨节点选区没落成记录（如 getCFI 失败）——如实说明，不假装覆盖
      t.ok("跨节点选区能落成记录（当前未覆盖到该分支）", false,
        `n=${h.records.length} selected=${JSON.stringify(crossSel.selected)}`);
    } else {
      t.ok("跨节点选区落成了一条记录", true, JSON.stringify(crossSel.selected));
      // 同一节点分支只会取到节点内的文字；commonAncestor 分支会跨到相邻段落。
      // 断言「pre 结尾是节点内选区前的文字，且比它更长」→ 证明走的是兜底分支。
      const preTail = crossSel.aText.slice(0, crossSel.offA).trim();
      const postHead = crossSel.bText.slice(crossSel.offB).trim();
      t.ok("跨节点 pre 以节点内选区前的文字结尾", !!preTail && crossRec.pre.endsWith(preTail),
        `pre=${JSON.stringify(crossRec.pre)} tail=${JSON.stringify(preTail)}`);
      t.ok("跨节点 pre 比节点内文字更长（取到了相邻段落 → 走了兜底分支）",
        (crossRec.pre || "").length > preTail.length,
        `pre=${JSON.stringify(crossRec.pre)} tail=${JSON.stringify(preTail)}`);
      t.ok("跨节点 post 以节点内选区后的文字开头", !!postHead && crossRec.post.startsWith(postHead),
        `post=${JSON.stringify(crossRec.post)} head=${JSON.stringify(postHead)}`);
      t.ok("跨节点 post 比节点内文字更长（取到了相邻段落 → 走了兜底分支）",
        (crossRec.post || "").length > postHead.length,
        `post=${JSON.stringify(crossRec.post)} head=${JSON.stringify(postHead)}`);
      t.ok("跨节点 pre/post 长度仍 ≤ 30",
        (crossRec.pre || "").length <= 30 && (crossRec.post || "").length <= 30,
        `pre=${(crossRec.pre || "").length} post=${(crossRec.post || "").length}`);
    }

    // ---------------------------------------------------------------- 压测
    console.log("\n【附】100 条标注重放耗时 < 200ms");
    await cdp.send("Page.navigate", { url: `http://127.0.0.1:${PORT}/?book=/fixtures/hl-long.epub` });
    h = await waitHl((x) => x.ready || x.viewErr, 60000);
    await sleep(500);
    const bench = await cdp.eval("return await window.__hl.benchReplay(100)");
    t.ok("100 条标注在 200ms 内重放完",
      bench.ms < 200, `ms=${bench.ms} n=${bench.n} res=${JSON.stringify(bench.res)}`);

    // ---------------------------------------------------------------- 收尾
    t.ok("全程无未捕获异常", pageErrors.length === 0, pageErrors.slice(0, 3).join(" | "));
    if (consoleWarns.length) {
      console.log("  [页面告警] " + consoleWarns.slice(0, 6).join(" ; "));
    }
  } catch (e) {
    console.error("验证中断:", e.message);
    t.fail++;
    t.failures.push("中断: " + e.message);
  } finally {
    clearTimeout(selfGuard);
    cdp.close();
    try { proc.kill(); } catch {}
    server.close();
    try { fs.rmSync(tmp, { recursive: true, force: true }); } catch {}
  }
  t.summary();
  // 汇总行：run-regression.py 的计数解析优先找「合计：」
  // （直接注册进 NODE_TESTS 的脚本要有这行，否则回归里只显示「通过 ✓」，
  //  断言数会被当成布尔丢掉）。格式与 search-all.mjs 保持一致。
  console.log(`合计：通过 ${t.pass} / 失败 ${t.fail}`);
})();
