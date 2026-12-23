// 视觉高亮（F-02）：把「用户划的词」变成正文里看得见的颜色标记。
//
// 为什么用 foliate 的 overlay 而不是 DOM <mark>：
//   - paginator 把一个 section 渲成 CSS 多列（同一 iframe、同一 Document），
//     所以跨页选区在 DOM 里是一个 Range，Overlayer 用 getClientRects()
//     自然产出多个矩形 → 跨页高亮自动连续，不需要自己拼 CFI。
//   - overlay 是独立图层，改字号触发重排时 foliate 自己 redraw()，
//     不用重新插 DOM 节点。
//
// 关键契约（foliate 1.0.1 源码核实，非印象）：
//   - view.addAnnotation({value, ...}) 的 value 必须是 CFI。foliate 解析出
//     index 后去「当前已渲染的 section」里找 overlayer（view.js:389 #getOverlayer），
//     找不到就什么都不画 → 未渲染的 section 加注解无效，重放必须跟着渲染走。
//   - 画法由 draw-annotation 事件决定（view.js:380）：宿主调 draw(Overlayer[style], {color})。
//     Overlayer 的 5 个绘制器：highlight / underline / squiggly / strikethrough / outline
//     ——注意拼写是 strikethrough，不是 strikeout。
//   - 搜索命中的标注走 'foliate-search:' 前缀的另一条分支（固定画 outline）。
//     用户高亮与搜索高亮必须用不同的 value，否则删搜索标注会误删用户高亮。
//   - foliate 只读 value，其余字段（color/style）原样传给 draw-annotation 回调，
//     由我们自己取用。
//   - create-overlay 事件（view.js:405）在「某个 section 的 overlay 刚建好」时触发，
//     正好是重放该 section 高亮的时机 —— 比监听 relocate 精确（翻页不换 section 时
//     不必重放，换 section 时必定重放）。
//
// 本期明确不支持跨节划词：浏览器选区不跨 iframe，DOM 里取不到跨节 Range。
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { MutableRefObject } from "react";
import { Overlayer } from "foliate-js/overlayer.js";
import { api, type Annotation } from "../../lib/core";
import {
  HIGHLIGHT_PALETTE,
  HIGHLIGHT_STYLES,
  highlightAlpha,
  resolveHighlightColor,
} from "./readerPrefs";
import type { HighlightStyle } from "./types";
import type { ReaderThemeId } from "./readerPrefs";

/** 绘制器名 → Overlayer 静态方法。名字必须与 foliate overlayer.js 一致。 */
const DRAWERS: Record<HighlightStyle, (rects: any[], opts?: any) => any> = {
  highlight: Overlayer.highlight,
  underline: Overlayer.underline,
  squiggly: Overlayer.squiggly,
  strikethrough: Overlayer.strikethrough,
  outline: Overlayer.outline,
};

/**
 * 重放窗口：当前 section ± 1。
 * foliate 只在「已渲染的 section」上找 overlayer，所以真正能画上的只有当前节；
 * 相邻节留一手是为了翻页预加载时也能画上。
 */
const REPLAY_WINDOW = 1;

/** 划词后防抖：连续拖选（selectionchange 连发）只在停下时记一次 */
const SELECTION_SETTLE_MS = 120;

/**
 * 临时高亮的 overlay key 前缀（F-04 朗读跟随）。
 * 必须与用户高亮的裸 cfi key、以及 foliate 的 'foliate-search:' 都区分开，
 * 否则 clearTransient 会误删用户标注 / 搜索高亮。
 */
const TRANSIENT_PREFIX = "kb-transient:";

/**
 * 高亮填充的不透明度。
 *
 * 取值与依据全在 readerPrefs.HIGHLIGHT_ALPHA —— 那里是唯一的真相源，
 * 按 WCAG 对比度实测反解出来的。此处不再另设常量，
 * 免得两处数值打架（之前就出现过 0.4/0.45/0.55 三个版本并存）。
 */

export type HighlightRecord = {
  id: string;
  cfi: string;
  text: string;
  note: string;
  chapter: string;
  at: number;
  color: string;
  style: HighlightStyle;
  /** 划词所在段落的前后文（F-03 导出用；旧记录为空串） */
  pre: string;
  post: string;
  /** CFI 解析不出来（书重排过、文件损坏）时标记为失效，列表里要提示 */
  broken: boolean;
};

/**
 * 划词前后文（F-03）：取选区所在文本节点 pre/post 各 30 字。
 * 跨节点选区用 commonAncestor 的纯文本兜底；任何 DOM 异常都退化成空串，
 * 绝不能因为取上下文失败而让「划词高亮」本身失效。
 */
export function selectionContext(range: Range): { pre: string; post: string } {
  try {
    const selected = range.toString() || "";
    const startText = range.startContainer.textContent || "";
    const off = range.startOffset;
    const pre = startText.slice(Math.max(0, off - 30), off).trim();
    const endText = range.startContainer === range.endContainer
      ? startText
      : (range.endContainer.textContent || "");
    const post = endText.slice(range.endOffset, range.endOffset + 30).trim();
    if (range.startContainer === range.endContainer || !selected) {
      return { pre, post };
    }
    // 跨节点：从共同祖先的拼接文本里找回选区，再取两侧各 30 字
    const full = range.cloneRange();
    full.selectNodeContents(range.commonAncestorContainer);
    const all = full.toString();
    const idx = all.indexOf(selected.slice(0, 24));
    if (idx >= 0) {
      const after = idx + selected.length;
      return {
        pre: all.slice(Math.max(0, idx - 30), idx).trim() || pre,
        post: all.slice(after, after + 30).trim() || post,
      };
    }
    return { pre, post };
  } catch {
    return { pre: "", post: "" };
  }
}

/** 后端返回的标注 → 前端记录。旧记录没有 color/style，用默认值兜底。 */
function toRecord(a: Annotation, broken = false): HighlightRecord {
  const style = (a.style ?? "highlight") as HighlightStyle;
  return {
    id: a.id,
    cfi: a.cfi ?? "",
    text: a.text ?? "",
    note: a.note ?? "",
    chapter: a.chapter ?? "",
    at: a.at ?? 0,
    color: a.color ?? "",
    style: HIGHLIGHT_STYLES.some((s) => s.id === style) ? style : "highlight",
    pre: a.pre ?? "",
    post: a.post ?? "",
    broken,
  };
}

/**
 * CFI → section index。
 *
 * 非 EPUB（MOBI/FB2）的 section 没有 `.cfi`，foliate 走 fake 路径：
 * `getCFI` 用 `CFI.fake.fromIndex(index)` 造 base，`resolveCFI` 的 fallback
 * （view.js:423-431）用 `fake.toIndex` 解回 index + 精确的 `toRange` anchor。
 * **实测（_test/f02/probe-nonepub.mjs）：合规 CFI 稳定返回数字 index 和
 * 段内字符级 anchor，不是 section 级近似，也不返回 null** —— 所以 MOBI/FB2
 * 的高亮不会被误标 broken。只有 CBZ 无文字层，根本不产生选区/CFI。
 *
 * 这里返回 null 只代表「CFI 为空 / 解析抛错 / index 非法」这类真失败，
 * 不是非 EPUB 的常态。已知限制：fake CFI 只含 index 不含 id 断言，
 * 书重排导致节数变化时仍会返回数字 index，但 overlay 找不到对应节会静默不画
 * （不崩，但高亮丢失）——这是「静默丢高亮」，不是解析失败。
 */
function resolveIndex(view: any, cfi: string): number | null {
  if (!view || !cfi) return null;
  try {
    const idx = view.resolveCFI?.(cfi)?.index;
    return typeof idx === "number" && idx >= 0 ? idx : null;
  } catch {
    return null;
  }
}

export function useHighlights(
  key: string,
  viewRef: MutableRefObject<any>,
  theme: ReaderThemeId,
  /** 划词默认颜色（色板 id 或十六进制）与默认绘制器 —— 跟着设置面板走 */
  defaultColor: string,
  defaultStyle: HighlightStyle,
  onNotice: (msg: string) => void,
  /** 当前生效的背景色。custom 主题下由用户自选，可能偏深 ——
   *  高亮取色板的哪一档要按它判断，不能只看主题 id。 */
  bgColor = "",
) {
  const [records, setRecords] = useState<HighlightRecord[]>([]);
  /** 乐观更新中（已画在正文里、还没落库成功）的记录 */
  const [pending, setPending] = useState<HighlightRecord[]>([]);
  /** 已画在 overlay 上的 cfi 集合。用来避免重复叠加、也用来回滚。 */
  const drawnRef = useRef<Set<string>>(new Set());
  /** records/pending 的 ref 镜像：replay 是异步的，读 state 会拿到旧闭包的值 */
  const recordsRef = useRef<HighlightRecord[]>([]);
  const pendingRef = useRef<HighlightRecord[]>([]);
  /** 已挂过事件监听的 view 元素（换书要重新挂） */
  const boundViewRef = useRef<any>(null);
  /** 已经绑过 mouseup 的 doc（section 换了 doc 也会换，用 WeakSet 去重） */
  const boundDocsRef = useRef<WeakSet<Document>>(new WeakSet());
  /** 最近一次记过的 cfi：同一个选区重复 mouseup 不重复记 */
  const lastCfiRef = useRef("");
  /** 已画的临时高亮：overlay key → section index。不进 records/pending/drawnRef。 */
  const transientRef = useRef<Map<string, { index: number }>>(new Map());
  const selTimerRef = useRef(0);

  /** 当前主题下该记录该用的颜色 */
  const colorOf = useCallback(
    (rec: HighlightRecord) => resolveHighlightColor(rec.color, theme, bgColor),
    [theme, bgColor],
  );

  /**
   * 把填充高亮的不透明度写进 overlay 所在的文档。
   *
   * ⚠️ 这是个容易漏的坑：foliate 的 `Overlayer.highlight` 把不透明度写成
   * `g.style.opacity = 'var(--overlayer-highlight-opacity, .3)'`
   * （overlayer.js:184）—— **读的是 CSS 变量，不是我们能传的参数**。
   * 不设这个变量，不管代码里算的是 0.42 还是 0.46，
   * 实际渲染出来都是 foliate 的默认 .3。
   *
   * ⚠️⚠️ 更隐蔽的一层：**变量必须写在宿主页面上，不能写在 iframe 里**。
   * overlay 的 SVG 由 foliate 挂在 `foliate-paginator` 的 shadow root 下
   * （paginator.js:405 `this.#element.append(overlayer.element)`），
   * 而 shadow DOM 里的元素**不会**继承 iframe 文档（section doc）上的变量 ——
   * 那是完全不同的 document，写了也不生效（实测：写了变量，
   * getComputedStyle 读到的 overlay 不透明度仍是 .3）。
   * 变量写在宿主页 `document.documentElement` 上，才能沿着
   * 宿主页 → shadow root → overlay SVG 这条链继承下去。
   *
   * 顺带说明：既然 overlay 不在 iframe 里，
   * `getComputedStyle(doc.documentElement)` 读到的变量值只能证明
   * 「我们写了」，不能证明「overlay 用上了」——
   * 所以验证脚本要直接读 overlay 上 `<g>` 的 computed opacity。
   */
  const applyOverlayAlpha = useCallback(
    (view: any) => {
      const alpha = highlightAlpha(theme, bgColor);
      // 宿主页的根元素 —— overlay 的 SVG 就在这棵树上
      const hostRoot = view?.ownerDocument?.documentElement
        ?? (typeof document !== "undefined" ? document.documentElement : null);
      if (!hostRoot) return;
      hostRoot.style.setProperty("--overlayer-highlight-opacity", String(alpha));
      // iframe 内也写一份：foliate 未来若把 overlay 挪进 section doc，
      // 这里能兜住；同时不写也不影响当前实现。
      const doc = view?.renderer?.getContents?.()[0]?.doc;
      const root = doc?.documentElement;
      root?.style.setProperty("--overlayer-highlight-opacity", String(alpha));
    },
    [theme, bgColor],
  );

  /**
   * 把一条记录画到 overlay 上。
   * 返回 false = 画不出来（section 没渲染 / CFI 失效）。
   * 单条失败不影响整批 —— 损坏 EPUB 与失效 CFI 必须跳过而不是整批崩掉。
   */
  const drawOne = useCallback(
    async (rec: HighlightRecord): Promise<boolean> => {
      const view = viewRef.current;
      if (!view || !rec.cfi) return false;
      try {
        await view.addAnnotation({
          value: rec.cfi,
          color: colorOf(rec),
          style: rec.style,
        });
        drawnRef.current.add(rec.cfi);
        return true;
      } catch (e) {
        console.warn("highlight draw failed", e);
        return false;
      }
    },
    [viewRef, colorOf],
  );

  /** 从 overlay 上抹掉一条（删除/回滚用） */
  const eraseOne = useCallback(
    async (cfi: string) => {
      const view = viewRef.current;
      try {
        await view?.deleteAnnotation?.({ value: cfi });
      } catch (e) {
        console.warn("highlight erase failed", e);
      }
      drawnRef.current.delete(cfi);
    },
    [viewRef],
  );

  /**
   * 临时高亮（F-04 朗读跟随的前置）：画一条不落库的标记，用调用方给的样式/颜色。
   *
   * ⚠️ 为什么不直接走 view.addAnnotation({ value: cfi })：
   * foliate 用 value 同时当 CFI 和 overlay 的 key，且在 emit('draw-annotation')
   * 之前先 overlayer.remove(value)（view.js:369-380）。若用户在同一段已有高亮，
   * 这一下就把用户那条擦了；清临时时按 cfi 删也会连用户的一起删。
   * 所以临时高亮直接用 Overlayer.add/remove，但 key 用独立前缀，
   * CFI 解析仍走 view.resolveNavigation，绘制器仍是同一套 DRAWERS。
   * 用户高亮（裸 cfi）与临时高亮（带前缀）因此能共存、互不干扰。
   */
  const drawTransient = useCallback(
    async (cfi: string, style: HighlightStyle, color: string): Promise<void> => {
      const view = viewRef.current;
      if (!view || !cfi) return;
      let nav: any;
      try {
        nav = await view.resolveNavigation(cfi);
      } catch (e) {
        console.warn("transient highlight resolve failed", e);
        return;
      }
      if (!nav || typeof nav.index !== "number") return;
      // 只在已渲染的 section 上画 —— 与 foliate 的 #getOverlayer 行为一致
      const contents = view.renderer?.getContents?.();
      const obj = contents?.find((c: any) => c.index === nav.index && c.overlayer);
      if (!obj) return;
      let range: Range | null = null;
      try {
        range = obj.doc ? nav.anchor(obj.doc) : nav.anchor;
      } catch (e) {
        console.warn("transient highlight anchor failed", e);
        return;
      }
      const key = TRANSIENT_PREFIX + cfi;
      try {
        // 填充透明度仍走 overlay 所在的宿主页 CSS 变量
        applyOverlayAlpha(view);
        // Overlayer.add 内部先 remove 同 key —— 同一句重画不会叠加
        obj.overlayer.add(key, range, DRAWERS[style] ?? DRAWERS.highlight, {
          color: resolveHighlightColor(color, theme, bgColor),
        });
        transientRef.current.set(key, { index: nav.index });
      } catch (e) {
        console.warn("transient highlight draw failed", e);
      }
    },
    [viewRef, theme, bgColor, applyOverlayAlpha],
  );

  /** 只清临时高亮（按独立前缀的 key），不碰用户标注 */
  const clearTransient = useCallback(
    async (): Promise<void> => {
      const view = viewRef.current;
      const entries = Array.from(transientRef.current.entries());
      transientRef.current.clear();
      if (!view) return;
      for (const [key, { index }] of entries) {
        try {
          const obj = view.renderer?.getContents?.()?.find(
            (c: any) => c.index === index && c.overlayer,
          );
          obj?.overlayer?.remove(key);
        } catch (e) {
          console.warn("transient highlight clear failed", e);
        }
      }
    },
    [viewRef],
  );

  /**
   * 重放某个 section 的高亮。
   * 触发时机：create-overlay（该 section 的 overlay 刚建好）。
   * 只画当前 section ± 窗口内的 —— 大书几百条一次性重放会卡住主线程。
   */
  const replaySection = useCallback(
    async (index: number) => {
      const view = viewRef.current;
      if (!view) return;
      const all = [...recordsRef.current, ...pendingRef.current];
      if (!all.length) return;
      let ok = 0;
      let broken = 0;
      for (const rec of all) {
        const idx = resolveIndex(view, rec.cfi);
        if (idx === null) {
          broken += 1;
          continue;
        }
        if (Math.abs(idx - index) > REPLAY_WINDOW) continue;
        if (await drawOne(rec)) ok += 1;
      }
      if (broken > 0) {
        setRecords((prev) =>
          prev.map((r) =>
            resolveIndex(view, r.cfi) === null ? { ...r, broken: true } : r,
          ),
        );
      }
      return { ok, broken };
    },
    [viewRef, drawOne],
  );

  /**
   * 重放当前渲染节的高亮。
   *
   * 为什么必须自己做：foliate 的 `setStyles()` 不重绘 overlay ——
   * 它调的是 section 内部 `view.expand()`，不是 paginator 那个带
   * `overlayer.redraw()` 的 `#expand()`。所以改字号后 overlay 里的
   * 矩形还是旧坐标 → 高亮与文字错位（验收第 5 条）。
   *
   * 选「重放」而不是「redraw」：redraw 依赖已存的 range 对象，
   * 字号变化后它可能已经失准；重放会重新 resolveNavigation 拿到新 anchor。
   *
   * 带防抖：拖字号滑块会连续触发 setStyles，不防抖会重放很多次。
   */
  const layoutTimerRef = useRef(0);
  const replayCurrent = useCallback(async () => {
    const view = viewRef.current;
    const contents = view?.renderer?.getContents?.()[0];
    const index = contents?.index;
    if (typeof index !== "number") return;
    await replaySection(index);
  }, [replaySection]);

  /** 防抖版：连续调用只重放最后一次（拖字号滑块时用） */
  const scheduleReplay = useCallback(() => {
    window.clearTimeout(layoutTimerRef.current);
    layoutTimerRef.current = window.setTimeout(() => {
      void replayCurrent();
    }, 180);
  }, [replayCurrent]);

  /**
   * 主题/底色变了 → 重新设置 overlay 的不透明度并重放当前节。
   *
   * 两件事都要做，缺一不可：
   * 1) 不透明度走 CSS 变量 `--overlayer-highlight-opacity`，
   *    而变量只在**画新标注**时才会被写进去 —— 切主题不触发画新标注，
   *    变量还是旧值（实测切到夜间仍是浅底的 0.42）。
   * 2) 颜色也要换档：浅底用深色调、深底用亮色调（见 readerPrefs 的色板），
   *    已画好的图元得重画一遍颜色才对。
   *
   * 这里用 replayCurrent（内部取当前 section index）而不是自己存 index ——
   * 自己存的话，换节后存的是旧 index，重放就会放错节。
   */
  useEffect(() => {
    const view = viewRef.current;
    if (!view) return;
    applyOverlayAlpha(view);
    void replayCurrent();
  }, [theme, bgColor, viewRef, applyOverlayAlpha, replayCurrent]);

  /** 拉全书标注 */
  const reload = useCallback(async () => {
    try {
      const list = await api.annotations(key);
      const view = viewRef.current;
      const next = list.map((a) =>
        toRecord(a, resolveIndex(view, a.cfi ?? "") === null),
      );
      setRecords(next);
      recordsRef.current = next;
    } catch (e) {
      console.warn("load highlights failed", e);
    }
  }, [key, viewRef]);

  // 换书：清干净，重新拉
  useEffect(() => {
    drawnRef.current.clear();
    transientRef.current.clear();
    setRecords([]);
    setPending([]);
    recordsRef.current = [];
    pendingRef.current = [];
    lastCfiRef.current = "";
    reload();
  }, [key, reload]);

  /**
   * 划词高亮：先乐观画出来，再异步落库；落库失败回滚并提示。
   */
  const highlight = useCallback(
    async (
      text: string,
      cfi: string,
      chapter: string,
      color: string,
      style: HighlightStyle,
      // 别处（查词笔记）复用高亮层时不传 → 默认空串，保持兼容
      pre: string = "",
      post: string = "",
    ): Promise<HighlightRecord | null> => {
      const view = viewRef.current;
      if (!view || !text || !cfi) {
        onNotice("先在正文里选中一段文字");
        return null;
      }
      // 幂等保护：划词即显色（120ms 防抖）与浮动工具条（60ms）可能同时命中同一选区，
      // 落库完成前重复调用不能画两遍或写两条标注。
      const dup = [...recordsRef.current, ...pendingRef.current].find((r) => r.cfi === cfi);
      if (dup) return dup;
      const rec: HighlightRecord = {
        id: `tmp-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
        cfi,
        text,
        note: "",
        chapter,
        at: Date.now(),
        color,
        style,
        pre,
        post,
        broken: false,
      };
      const painted = await drawOne(rec);
      if (!painted) {
        onNotice("这段文字定位不到，没法高亮");
        return null;
      }
      setPending((prev) => [...prev, rec]);
      pendingRef.current = [...pendingRef.current, rec];
      try {
        const res = await api.addAnnotation(key, text, cfi, chapter, color, style, pre, post);
        if (!res.ok) throw new Error(res.error || "保存失败");
        const saved = toRecord(res.item as Annotation);
        // 用后端返回的 id 换掉临时 id（临时 id 只是乐观更新期间用）
        const dropTmp = (arr: HighlightRecord[]) => arr.filter((p) => p.id !== rec.id);
        setPending(dropTmp);
        pendingRef.current = dropTmp(pendingRef.current);
        // 同一条记录可能已存在（后端 id 相同）——去重，别让列表出现两条
        const addRec = (arr: HighlightRecord[]) =>
          [saved, ...arr.filter((r) => r.id !== saved.id)];
        setRecords(addRec);
        recordsRef.current = addRec(recordsRef.current);
        return saved;
      } catch (e) {
        console.warn("save highlight failed", e);
        // 落库失败：回滚掉刚画的高亮，别让用户以为存上了
        await eraseOne(cfi);
        const dropTmp = (arr: HighlightRecord[]) => arr.filter((p) => p.id !== rec.id);
        setPending(dropTmp);
        pendingRef.current = dropTmp(pendingRef.current);
        onNotice("高亮保存失败，已撤销");
        return null;
      }
    },
    [key, viewRef, drawOne, eraseOne, onNotice],
  );

  /** 删除一条高亮：正文里的图形同步消失 */
  const remove = useCallback(
    async (id: string) => {
      const rec = [...recordsRef.current, ...pendingRef.current].find(
        (r) => r.id === id,
      );
      if (!rec) return;
      try {
        await api.removeAnnotation(key, id);
      } catch (e) {
        console.warn("remove highlight failed", e);
      }
      await eraseOne(rec.cfi);
      const drop = (arr: HighlightRecord[]) => arr.filter((r) => r.id !== id);
      setRecords(drop);
      setPending(drop);
      recordsRef.current = drop(recordsRef.current);
      pendingRef.current = drop(pendingRef.current);
      // 这段现在没有高亮了，允许再次划词（去重标记不能比高亮活得更久）
      if (lastCfiRef.current === rec.cfi) lastCfiRef.current = "";
    },
    [key, eraseOne],
  );

  /**
   * 改一条高亮的样式（颜色/绘制器）。
   * 只影响这一条 —— 改全局默认色不该批量改旧标注（验收第 3 条）。
   */
  const setStyle = useCallback(
    async (id: string, color: string, style: HighlightStyle) => {
      const rec = recordsRef.current.find((r) => r.id === id);
      if (!rec) return;
      const next = { ...rec, color, style };
      // 先按新样式重画这一条（addAnnotation 内部会先 remove 同 key，不会叠加）
      await eraseOne(rec.cfi);
      await drawOne(next);
      try {
        const res = await api.setAnnotationStyle(key, id, color, style);
        if (!res.ok) throw new Error(res.error || "保存失败");
        const apply = (arr: HighlightRecord[]) =>
          arr.map((r) => (r.id === id ? next : r));
        setRecords(apply);
        setPending(apply);
        recordsRef.current = apply(recordsRef.current);
        pendingRef.current = apply(pendingRef.current);
      } catch (e) {
        console.warn("set highlight style failed", e);
        onNotice("样式保存失败");
        // 落库失败：画回旧样式
        await eraseOne(rec.cfi);
        await drawOne(rec);
      }
    },
    [key, viewRef, drawOne, eraseOne, onNotice],
  );

  /**
   * 划词即显色：正文里选好文字就记一条高亮。
   * 绑在渲染文档的 mouseup 上（与查词的 dblclick 同一层）。
   */
  const captureSelection = useCallback(
    async (doc: Document) => {
      const view = viewRef.current;
      if (!view) return;
      const sel = doc.getSelection();
      if (!sel || sel.isCollapsed || sel.rangeCount === 0) return;
      const text = (sel.toString() || "").trim();
      if (!text) return;
      let cfi = "";
      let chapter = "";
      let range: Range;
      try {
        range = sel.getRangeAt(0);
        const contents = view.renderer?.getContents?.()[0];
        const index = contents?.index ?? 0;
        cfi = view.getCFI(index, range) || "";
        chapter = `第 ${index + 1} 节`;
      } catch (e) {
        console.warn("selection cfi failed", e);
        return;
      }
      if (!cfi) return;
      // F-03：前后文与选区一起取，失败退化空串（selectionContext 内部兜底）
      const { pre, post } = selectionContext(range);
      // 同一个选区重复触发（点两次）不重复记。
      //
      // 判据是「当前是否真的已有这条高亮」，而不是「上次划的是不是同一个 cfi」——
      // 后者会把去重标记留得比高亮还久：用户划一段 → 删掉 → 再划同一段，
      // 会因为标记还在而被静默拦掉（划了没反应、也没提示）。
      const already = [...recordsRef.current, ...pendingRef.current].some(
        (r) => r.cfi === cfi,
      );
      if (already) return;
      lastCfiRef.current = cfi;
      await highlight(text, cfi, chapter, defaultColorRef.current, defaultStyleRef.current,
                      pre, post);
    },
    [viewRef, highlight],
  );

  // 划词用的默认颜色/样式（跟着设置走）。用 ref 避免 captureSelection 反复重建
  const defaultColorRef = useRef(defaultColor);
  const defaultStyleRef = useRef<HighlightStyle>(defaultStyle);
  defaultColorRef.current = defaultColor;
  defaultStyleRef.current = defaultStyle;

  /** 文档换新（换 section）时重新绑 mouseup */
  const onDocReady = useCallback(
    (doc?: Document) => {
      if (!doc || boundDocsRef.current.has(doc)) return;
      boundDocsRef.current.add(doc);
      const onUp = () => {
        // selectionchange 会连发，mouseup 后再等一下让选区稳定
        window.clearTimeout(selTimerRef.current);
        selTimerRef.current = window.setTimeout(() => {
          void captureSelection(doc);
        }, SELECTION_SETTLE_MS);
      };
      doc.addEventListener("mouseup", onUp);
    },
    [captureSelection],
  );

  /**
   * 挂 view 级事件（draw-annotation / create-overlay）。
   * view 元素是换书时新建的，所以要按 view 元素去重。
   *
   * ⚠️ 关键：view 在**书加载完成后**才被赋值（useReaderRuntime 里
   * `viewRef.current = el`），而 effect 在首次渲染时就跑 —— 那时
   * viewRef.current 还是 null。如果这里直接 return，监听就永远绑不上，
   * `draw-annotation` 收不到 → **高亮一条都画不出来**。
   *
   * 所以不能只靠 effect 的依赖来重跑，必须能被「view 就绪」这件事唤醒。
   * 做法：用一个 state 记录当前 view 元素，在 view 变化时重新执行本 effect。
   */
  const [boundView, setBoundView] = useState<any>(null);

  // 书加载完 → 把 view 元素交给上面的 state，触发 effect 重跑
  useEffect(() => {
    let cancelled = false;
    const check = () => {
      if (cancelled) return;
      const v = viewRef.current;
      if (v && v !== boundView) setBoundView(v);
      else if (!v) requestAnimationFrame(check);
    };
    check();
    return () => {
      cancelled = true;
    };
  }, [viewRef, boundView]);

  useEffect(() => {
    const view = boundView;
    if (!view || boundViewRef.current === view) return;
    boundViewRef.current = view;

    const onDraw = (e: any) => {
      const { draw, annotation } = e.detail || {};
      if (typeof draw !== "function") return;
      const rec = [...recordsRef.current, ...pendingRef.current].find(
        (r) => r.cfi === annotation?.value,
      );
      const style = rec?.style ?? (annotation?.style as HighlightStyle) ?? "highlight";
      const color = rec
        ? colorOf(rec)
        : resolveHighlightColor(annotation?.color, theme, bgColor);
      // Overlayer.highlight 的不透明度走 CSS 变量 `--overlayer-highlight-opacity`
      // （overlayer.js:184），不是我们能直接传的参数 —— 不设就用 foliate 的默认 .3。
      // 所以要先把变量写到 overlay 所在的文档上，否则浅底/深底的对比度全是默认值。
      applyOverlayAlpha(view);
      draw(DRAWERS[style] ?? DRAWERS.highlight, { color });
    };

    const onCreateOverlay = (e: any) => {
      const index = e?.detail?.index;
      if (typeof index !== "number") return;
      // 该 section 的 overlay 刚建好 → 重放它的高亮
      void replaySection(index);
    };

    view.addEventListener("draw-annotation", onDraw);
    view.addEventListener("create-overlay", onCreateOverlay);
    return () => {
      view.removeEventListener("draw-annotation", onDraw);
      view.removeEventListener("create-overlay", onCreateOverlay);
      if (boundViewRef.current === view) boundViewRef.current = null;
    };
  }, [boundView, colorOf, theme, bgColor, replaySection]);

  /** 换书/卸载：擦掉 overlay 上的高亮 */
  useEffect(
    () => () => {
      const view = viewRef.current;
      for (const cfi of Array.from(drawnRef.current)) {
        try {
          void view?.deleteAnnotation?.({ value: cfi });
        } catch {
          /* 忽略 */
        }
      }
      drawnRef.current.clear();
      transientRef.current.clear();
      window.clearTimeout(selTimerRef.current);
      // 重放定时器也要清：残留的定时器会对已切走的 view 触发重放
      window.clearTimeout(layoutTimerRef.current);
    },
    [viewRef],
  );

  const broken = useMemo(() => records.filter((r) => r.broken), [records]);

  return {
    records,
    pending,
    broken,
    palette: HIGHLIGHT_PALETTE,
    styles: HIGHLIGHT_STYLES,
    opacity: highlightAlpha(theme, bgColor),
    reload,
    replay: replaySection,
    replayCurrent,
    scheduleReplay,
    highlight,
    remove,
    setStyle,
    drawTransient,
    clearTransient,
    onDocReady,
  };
}
