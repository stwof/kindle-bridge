// F-02 视觉高亮的验证 harness：真实 useHighlights hook + 真实 foliate-view。
//
// 目的：验证「我写的代码」而不是 foliate 的行为 ——
//   - 划词即显色：正文里选中文字 → 立刻出现背景色高亮
//   - 跨页划词：两页都有高亮，且只产生一条标注
//   - 换色/换样式：只影响新划的，旧高亮不被批量改
//   - 改字号触发重排：高亮不丢、不错位、不重复叠加
//   - 删除标注：列表与正文同步消失
//   - 旧格式标注（无 color/style）能正常加载
//   - 100 条标注重放 < 200ms
//
// Tauri IPC 用内存 store 顶掉：annotation.list/add/style/remove 都落到
// 一个数组里，因此「重开书」（重新 list）能验证落库与重放。
import { useCallback, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import "foliate-js/view.js";
import { useHighlights } from "../src/pages/reader/useHighlights";
// 用真实的 readerPrefs —— harness 必须和线上走同一套配色与样式生成逻辑，
// 否则测出来的对比度是假的（比如切了夜间主题但 iframe 底色还是白的）。
import {
  DEFAULT_PREFS,
  buildStyle,
  resolvedColors,
  type ReaderPrefs,
  type ReaderThemeId,
} from "../src/pages/reader/readerPrefs";

// --- 内存标注 store（顶掉 Tauri IPC）---
// 存在 sessionStorage 里：Page.navigate 会重载页面，模块级变量会被清空，
// 而「重开书高亮仍在」这条验收恰恰要求数据活过重载。
// 真实应用里标注落在 bookshelf/annotations.json，跨进程存活 —— 这里用
// sessionStorage 等价模拟「落库后重新读回来」。
type Row = {
  id: string; text: string; cfi: string; note: string;
  chapter: string; at: number; color?: string; style?: string;
  /** F-03：划词前后文。mock 必须原样带回，否则前后文链路永远测不到。 */
  pre?: string; post?: string;
};
const STORE_KEY = "f02-annot-store";
const loadStore = (): Row[] => {
  try {
    const raw = sessionStorage.getItem(STORE_KEY);
    return raw ? JSON.parse(raw) : [];
  } catch {
    return [];
  }
};
const saveStore = (rows: Row[]) => {
  try {
    sessionStorage.setItem(STORE_KEY, JSON.stringify(rows));
  } catch {
    /* 存不进去也不影响本轮断言 */
  }
};
let seq = 0;
// 允许测试预置旧格式记录（无 color/style）
(window as any).__seedAnnots = (rows: Row[]) => {
  saveStore(rows.map((r) => ({ ...r })));
};
(window as any).__getAnnots = () => loadStore().map((r) => ({ ...r }));

const realFetch = window.fetch.bind(window);
(window as any).__TAURI_INTERNALS__ = {
  invoke: async (cmd: string, args: any) => {
    if (cmd === "core_call") {
      const m = args?.method;
      const p = args?.params || {};
      if (m === "annotation.list") return loadStore().map((r) => ({ ...r }));
      if (m === "annotation.add") {
        const row: Row = {
          // id 必须全局唯一：用时间戳+自增。
          // 早期写成 `a${++seq}` —— 页面重载后 seq 归零，新记录与
          // sessionStorage 里的旧记录撞 id，前端的「按 id 去重」就把旧记录
          // 顶掉了（表现：划一次词，列表条数不增反减）。
          id: `a${Date.now().toString(36)}-${++seq}`,
          text: String(p.text || ""),
          cfi: String(p.cfi || ""),
          note: "",
          chapter: String(p.chapter || ""),
          at: Date.now(),
          color: String(p.color || ""),
          style: String(p.style || "highlight"),
          // F-03：前后文必须原样带回。漏掉这两行的话，
          // 「划词 → 落库 → 读回」链路上的 pre/post 会被静默吞掉，
          // 前后文功能看着"实现了"却永远取不到值（浏览器实测踩过）。
          pre: String(p.pre || ""),
          post: String(p.post || ""),
        };
        saveStore([row, ...loadStore()]);
        return { ok: true, item: row };
      }
      if (m === "annotation.style") {
        const rows = loadStore();
        const row = rows.find((r) => r.id === p.id);
        if (!row) return { ok: false, error: "标注不存在" };
        row.color = String(p.color || "");
        row.style = String(p.style || "highlight");
        saveStore(rows);
        return { ok: true, item: { ...row } };
      }
      if (m === "annotation.remove") {
        const rows = loadStore().filter((r) => r.id !== p.id);
        saveStore(rows);
        return { ok: true };
      }
      return {};
    }
    return {};
  },
  transformCallback: (cb: any) => cb,
  unregisterCallback: () => {},
  convertFileSrc: (p: string) => p,
};

function App({ bookUrl }: { bookUrl: string }) {
  const hostRef = useRef<HTMLDivElement>(null);
  const viewRef = useRef<any>(null);
  const [ready, setReady] = useState(false);
  const [viewErr, setViewErr] = useState("");
  const [theme, setTheme] = useState<ReaderThemeId>("paper");
  const [color, setColor] = useState("yellow");
  const [style, setStyle] = useState<any>("highlight");
  /** custom 主题的自定义底色（测试「用户自选深色底」这条路径） */
  const [customBg, setCustomBg] = useState("#fbfaf7");
  const notices = useRef<string[]>([]);
  // mouseup 触发计数：诊断「划词监听到底绑没绑上」
  const captureCountRef = useRef(0);

  // 当前生效的阅读配置（harness 简化版：只保留高亮需要的字段）
  const prefs: ReaderPrefs = {
    ...DEFAULT_PREFS,
    theme,
    bgColor: customBg,
    highlightColor: color,
    highlightStyle: style,
  };
  // 当前生效的背景色（决定高亮取色板的哪一档）
  const prefsBg = resolvedColors(prefs).bg;

  // onNotice 必须稳定：用内联箭头的话每次渲染都是新函数 ->
  // useHighlights 里的 highlight/captureSelection/onDocReady 跟着变 ->
  // view 创建的 effect 依赖 onDocReady -> view 被反复重建，
  // 正文 iframe 一换，划词绑定的 doc 就对不上（表现为切主题后正文读不到）。
  const onNotice = useCallback((m: string) => {
    notices.current.push(m);
    (window as any).__notices = notices.current;
  }, []);

  const highlights = useHighlights(
    "f02-key",
    viewRef,
    theme,
    color,
    style,
    onNotice,
    prefsBg,
  );

  // onDocReady 的稳定引用：放进 ref，view 创建的 effect 才能只依赖 bookUrl。
  // 直接把它放进依赖里会让 effect 每次渲染都重跑 → view 被反复重建，
  // 正文 iframe 一换，划词绑定的 doc 就对不上了。
  const onDocReadyRef = useRef(highlights.onDocReady);
  onDocReadyRef.current = highlights.onDocReady;

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const el = document.createElement("foliate-view");
        el.style.width = "760px";
        el.style.height = "520px";
        hostRef.current!.appendChild(el);
        viewRef.current = el;
        // 换节后要把新的 doc 绑上（划词要绑 mouseup）。
        // 必须在这里绑 —— 另一个 useEffect 跑的时候 viewRef.current 还是 null，
        // 「v 为空就 return」会让监听永远绑不上（划词没反应）。
        el.addEventListener("load", (e: any) => {
          onDocReadyRef.current(e?.detail?.doc);
        });
        await el.open(bookUrl);
        await el.init({ showTextStart: true });
        if (cancelled) return;
        setReady(true);
      } catch (e: any) {
        setViewErr(String(e && e.message));
      }
    })();
    return () => { cancelled = true; };
  }, [bookUrl]);

  /**
   * 把当前主题的样式真正套到正文 iframe 上。
   *
   * ⚠️ 这一步不是装饰，是**测对比度的前提**：
   * 如果不套，iframe 底色一直是默认白，而高亮层却按「夜间主题」取色，
   * 测出来的对比度就是拿白底配夜间色 —— 数字好看但毫无意义。
   * 走真实的 buildStyle()，和线上 Reader.tsx 用的是同一份逻辑。
   */
  useEffect(() => {
    const v = viewRef.current;
    if (!v?.renderer) return;
    const doc = v.renderer.getContents?.()?.[0]?.doc;
    if (!doc?.body) return;
    try {
      v.renderer.setStyles(["", buildStyle(prefs)]);
    } catch (e) {
      console.warn("apply theme styles failed", e);
    }
  }, [theme, customBg, color, style]);

  /**
   * 高亮是否**盖在正确的文字上**。
   *
   * 只数图元个数是不够的 —— 图元可能在，但位置/范围不对（盖到别的字上）。
   * 做法：拿目标文字节点的实际 client rect，与 overlay 里对应图元的
   * rect 比对；命中才算「高亮落在了这段文字上」。
   */
  const checkCover = useCallback((needle: string) => {
    const v = viewRef.current;
    const contents = v?.renderer?.getContents?.()[0];
    const doc = contents?.doc;
    const overlayer = contents?.overlayer;
    if (!doc || !overlayer) return { ok: false, reason: "no-doc" };
    // 找到目标文字节点
    const texts: any[] = [];
    const w = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT);
    let n: any;
    while ((n = w.nextNode())) texts.push(n);
    const node = texts.find((x) => x.nodeValue.includes(needle));
    if (!node) return { ok: false, reason: "no-node" };
    const idx = node.nodeValue.indexOf(needle);
    const range = doc.createRange();
    range.setStart(node, idx);
    range.setEnd(node, idx + needle.length);
    const rect = range.getBoundingClientRect();
    const point = { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 };
    // foliate 的 Overlayer 直接用 iframe 内 range.getClientRects() 的坐标画 SVG rect，
    // hitTest 也用同一坐标系。所以这里必须用 iframe 内的 client 坐标，
    // 不能用宿主页面 SVG 的 boundingRect 去减（两套坐标系相减必然 no-hit）。
    const hit = overlayer.hitTest?.(point);
    const ok = Array.isArray(hit) && hit.length > 0;
    return {
      ok,
      reason: ok ? "" : "no-hit",
      point: { x: Math.round(point.x), y: Math.round(point.y) },
      hitKey: ok ? String(hit[0]) : "",
    };
  }, []);

  /**
   * 覆盖层现状：图元数、每个图元的样式与颜色
   *
   * ⚠️ 颜色必须读 **computed style**，不能读 getAttribute("fill")：
   * fill 属性上写的是我们传的色值，而真正显示出来的颜色还要乘上
   * overlay 的不透明度（foliate 写死读 CSS 变量 --overlayer-highlight-opacity，
   * 变量没设对就会回退到默认 .3 —— 那样测出来的对比度全是假的）。
   */
  const overlayInfo = useCallback(() => {
    const v = viewRef.current;
    const contents = v?.renderer?.getContents?.()[0];
    const svg = contents?.overlayer?.element;
    const groups: any[] = [];
    for (const g of Array.from(svg?.childNodes || []) as any[]) {
      if (g.tagName !== "g") continue;
      const cs = getComputedStyle(g);
      groups.push({
        fill: cs.fill || g.getAttribute("fill"),
        stroke: cs.stroke || g.getAttribute("stroke"),
        opacity: cs.opacity,
        fillAttr: g.getAttribute("fill"),
        shapes: Array.from(g.childNodes || []).map((s: any) => ({
          tag: s.tagName,
          x: Number(s.getAttribute("x") || s.getAttribute("x1") || 0),
          y: Number(s.getAttribute("y") || s.getAttribute("y1") || 0),
          w: Number(s.getAttribute("width") || 0),
          h: Number(s.getAttribute("height") || 0),
        })),
      });
    }
    return { count: groups.length, groups };
  }, []);

  /**
   * 页面里真实生效的高亮不透明度与底色。
   *
   * 关键：**从 overlay 的 `<g>` 上读 computed opacity**（真正渲染出来的值），
   * 而不是从 iframe 的 documentElement 读 CSS 变量 ——
   * overlay 的 SVG 挂在宿主页面的 shadow DOM 里，
   * 变量写在 iframe 上对它没有任何影响（实测读到的仍是 foliate 默认的 .3）。
   */
  const renderedStyle = useCallback(() => {
    const v = viewRef.current;
    const contents = v?.renderer?.getContents?.()[0];
    const svg = contents?.overlayer?.element;
    const groups = Array.from(svg?.childNodes || []) as any[];
    // 只有 highlight 绘制器会设置 --overlayer-highlight-opacity（见 foliate
    // overlayer.js:184）；underline/strikethrough/squiggly/outline 都是不透明的
    // （opacity 恒为 1）。若取第一个 <g> 恰好是线型，就会读到 1，把对比度全算错。
    const opacities = groups
      .filter((g) => g.tagName === "g")
      .filter((g) => String(g.style?.opacity || "").includes("overlayer-highlight-opacity"))
      .map((g) => Number(getComputedStyle(g).opacity));
    const doc = contents?.doc;
    const cs = doc ? getComputedStyle(doc.body) : null;
    return {
      // overlay 上真正生效的不透明度（= CSS 变量解析后的值）
      opacity: opacities.length ? opacities[0] : null,
      opacities,
      // 宿主页上 CSS 变量的原始值（证明我们写了）
      hostVar:
        typeof document !== "undefined"
          ? getComputedStyle(document.documentElement)
              .getPropertyValue("--overlayer-highlight-opacity")
              .trim()
          : "",
      // iframe 内的底色与文字色（正文真正的配色）
      bg: cs?.backgroundColor || "",
      color: cs?.color || "",
    };
  }, []);

  /** 在正文里划词：选中第 n 个文本节点的第 off 个字符起、len 个字符 */
  const selectText = useCallback((nodeIdx: number, off: number, len: number) => {
    const v = viewRef.current;
    const doc = v?.renderer?.getContents?.()[0]?.doc;
    if (!doc) return { ok: false, error: "没有正文" };
    const texts: any[] = [];
    const walker = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT);
    let n: any;
    while ((n = walker.nextNode())) texts.push(n);
    const node = texts[nodeIdx];
    if (!node) return { ok: false, error: "文本节点不存在", total: texts.length };
    const sel = doc.getSelection();
    const range = doc.createRange();
    range.setStart(node, off);
    range.setEnd(node, Math.min(node.nodeValue.length, off + len));
    sel.removeAllRanges();
    sel.addRange(range);
    // 触发 mouseup（划词靠它）
    node.parentElement?.dispatchEvent(new MouseEvent("mouseup", { bubbles: true }));
    return { ok: true, selected: sel.toString() };
  }, []);

  const clearSelection = useCallback(() => {
    const v = viewRef.current;
    const doc = v?.renderer?.getContents?.()[0]?.doc;
    doc?.getSelection()?.removeAllRanges();
    return true;
  }, []);

  /** 跳到指定 section（触发换节 → overlay 重建 → 重放） */
  const goSection = useCallback(async (index: number) => {
    const v = viewRef.current;
    await v.goTo(index);
    await new Promise((r) => setTimeout(r, 400));
    return true;
  }, []);

  /** 改字号（触发重排 → overlay 要重放） */
  const setFontSize = useCallback(async (px: number) => {
    const v = viewRef.current;
    const doc = v?.renderer?.getContents?.()[0]?.doc;
    if (!doc) return false;
    const style = doc.createElement("style");
    style.textContent = `body { font-size: ${px}px !important; }`;
    doc.head.appendChild(style);
    // 模拟阅读器的重排：setStyles + render
    v.renderer.setStyles(["", `body { font-size: ${px}px !important; }`]);
    v.renderer.render();
    await new Promise((r) => setTimeout(r, 500));
    return true;
  }, []);

  /** 造 N 条标注并重放，测耗时 */
  const benchReplay = useCallback(async (n: number) => {
    const v = viewRef.current;
    const doc = await v.book.sections[0].createDocument();
    const rows: Row[] = [];
    for (let i = 0; i < n; i++) {
      const walker = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT);
      const node: any = walker.nextNode();
      if (!node) break;
      const range = doc.createRange();
      range.setStart(node, 0);
      range.setEnd(node, Math.min(5, node.nodeValue.length));
      const CFI = await import("foliate-js/epubcfi.js");
      const cfi = CFI.joinIndir(v.book.sections[0].cfi, CFI.fromRange(range));
      rows.push({
        id: `bench-${i}`, text: `bench${i}`, cfi, note: "",
        chapter: "第 1 节", at: Date.now(), color: "yellow", style: "highlight",
      });
    }
    saveStore(rows);
    await highlights.reload();
    await new Promise((r) => setTimeout(r, 300));
    const t0 = performance.now();
    const res = await highlights.replay(0);
    const ms = performance.now() - t0;
    return { ms: Math.round(ms), n: rows.length, res };
  }, [highlights]);

  // 暴露给 CDP
  useEffect(() => {
    (window as any).__hl = {
      ready,
      viewErr,
      records: highlights.records,
      pending: highlights.pending,
      broken: highlights.broken,
      palette: highlights.palette,
      styles: highlights.styles,
      notices: notices.current,
      // 划词计数：用于诊断「mouseup 有没有触发到」
      captureCount: captureCountRef.current,
      overlayInfo,
      renderedStyle,
      checkCover,
      selectText,
      clearSelection,
      goSection,
      setFontSize,
      benchReplay,
      highlight: highlights.highlight,
      remove: highlights.remove,
      setStyle: highlights.setStyle,
      drawTransient: highlights.drawTransient,
      clearTransient: highlights.clearTransient,
      reload: highlights.reload,
      replay: highlights.replay,
      setTheme: setTheme,
      setCustomBg: (bg: string) => {
        setCustomBg(bg);
        setTheme("custom");
      },
      setColor: setColor,
      setStylePref: setStyle,
      view: () => viewRef.current,
      sectionCount: () => viewRef.current?.book?.sections?.length ?? 0,
    };
  });

  return (
    <div>
      <div ref={hostRef} />
      <div id="status">{JSON.stringify({
        ready, viewErr, records: highlights.records.length,
        overlay: overlayInfo().count,
      })}</div>
    </div>
  );
}

const params = new URLSearchParams(location.search);
createRoot(document.getElementById("root")!).render(
  <App bookUrl={params.get("book") || "/fixtures/hl-book.epub"} />,
);
