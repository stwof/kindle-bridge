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
  isDarkTheme,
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
 * 高亮填充的不透明度。
 *
 * 色板两种底色都用 dark 档色（见 readerPrefs 的 pickHighlightShade），
 * 差别在透明度：
 * - 浅底 0.40：实测高亮块与纸白底的可辨识度 1.73~2.02，正文对比度 7.35~8.60。
 * - 深底 0.55：可辨识度 1.53~1.92，正文对比度 6.52~8.18。
 * 两档都远高于「正文压在高亮上 ≥ 3:1」这条硬门槛。
 */
const OPACITY_LIGHT = 0.4;
const OPACITY_DARK = 0.55;

export type HighlightRecord = {
  id: string;
  cfi: string;
  text: string;
  note: string;
  chapter: string;
  at: number;
  color: string;
  style: HighlightStyle;
  /** CFI 解析不出来（书重排过、文件损坏）时标记为失效，列表里要提示 */
  broken: boolean;
};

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
    broken,
  };
}

/**
 * CFI → section index。foliate 的 resolveCFI 对非 EPUB（MOBI/FB2）走
 * CFI.fake.fromIndex 的 fallback；解析失败返回 null。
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
  const selTimerRef = useRef(0);

  const dark = isDarkTheme(theme, bgColor);

  /** 当前主题下该记录该用的颜色 */
  const colorOf = useCallback(
    (rec: HighlightRecord) => resolveHighlightColor(rec.color, theme, bgColor),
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
   * 样式（字号/行高/字体/主题）变化后重放当前渲染节的高亮。
   *
   * 为什么必须自己做：foliate 的 `setStyles()` 不重绘 overlay ——
   * 它调的是 section 内部 `view.expand()`，不是 paginator 那个带
   * `overlayer.redraw()` 的 `#expand()`。所以改字号后 overlay 里的
   * 矩形还是旧坐标 → 高亮与文字错位（验收第 5 条）。
   *
   * 选「重放」而不是「redraw」：redraw 依赖已存的 range 对象，
   * 字号变化后它可能已经失准；重放会重新 resolveNavigation 拿到新 anchor。
   * 代价是异步，所以要防抖 —— 拖字号滑块会连续触发。
   */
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
    ): Promise<HighlightRecord | null> => {
      const view = viewRef.current;
      if (!view || !text || !cfi) {
        onNotice("先在正文里选中一段文字");
        return null;
      }
      const rec: HighlightRecord = {
        id: `tmp-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
        cfi,
        text,
        note: "",
        chapter,
        at: Date.now(),
        color,
        style,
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
        const res = await api.addAnnotation(key, text, cfi, chapter, color, style);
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
      try {
        const range = sel.getRangeAt(0);
        const contents = view.renderer?.getContents?.()[0];
        const index = contents?.index ?? 0;
        cfi = view.getCFI(index, range) || "";
        chapter = `第 ${index + 1} 节`;
      } catch (e) {
        console.warn("selection cfi failed", e);
        return;
      }
      if (!cfi) return;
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
      await highlight(text, cfi, chapter, defaultColorRef.current, defaultStyleRef.current);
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
    opacity: dark ? OPACITY_DARK : OPACITY_LIGHT,
    reload,
    replay: replaySection,
    replayCurrent,
    scheduleReplay,
    highlight,
    remove,
    setStyle,
    onDocReady,
  };
}
