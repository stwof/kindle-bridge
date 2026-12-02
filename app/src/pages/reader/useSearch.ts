// 书内全文搜索（F-01）：局部（当前节）与全书两档，全部在 foliate 前端完成，
// 后端零改动。
//
// 档 1（局部）：裸 searchMatcher 作用于当前已渲染的 iframe doc，命中的 Range
//   用 view.getCFI(index, range) 补出 CFI —— 与档 2 的 CFI 同构，跳转统一走
//   view.goTo(cfi)，命中自带描边高亮。
// 档 2（全书）：消费 view.search() 的 async generator，按节分组。
//
// 已知风险（foliate 内部固有，非本文件引入）：foliate 的命中 CFI 是按
// section.createDocument() 解析出的 DOM 算的，而 goTo 解析时用的是渲染后的
// iframe DOM。实测同一部 EPUB 两者结构一致（正文长度、body 子节点数、命中
// CFI 全同），但换格式未逐个验证；CFI 的 id 断言稳，纯索引路径可能有偏移。
import { useCallback, useEffect, useRef, useState } from "react";
import type { MutableRefObject } from "react";
import { searchMatcher } from "foliate-js/search.js";
import { textWalker } from "foliate-js/text-walker.js";
import type { SearchGroup, SearchHit, SearchScope } from "./types";

/** 命中上限：超过就停，别把大书撑爆 */
export const MAX_HITS = 500;
/** 输入去抖：连续输入只在停手后触发一次 */
const DEBOUNCE_MS = 250;
/** 漫画书（CBZ）只有图片，没有可检索的文字层 */
const COMIC_HINT = "漫画书没有可搜索的文字";
/**
 * foliate 内部搜索标注前缀（view.js 的 SEARCH_PREFIX）。命中描边高亮走
 * view.addAnnotation()，带上此前缀才会被当成搜索标注而不是用户标注。
 */
const SEARCH_PREFIX = "foliate-search:";

/** 章节是否可搜索：CBZ 的 section 只有 load/unload/size，没有 createDocument */
function searchable(section: any): boolean {
  return !!section && typeof section.createDocument === "function";
}

/** 整本书有没有可搜索的文字层（CBZ 一页图都没有） */
function hasTextLayer(view: any): boolean {
  const sections = view?.book?.sections ?? [];
  return sections.length > 0 && sections.some((s: any) => searchable(s));
}

/**
 * 当前节的索引。分页渲染器（paginator）在 getContents() 里带 index；
 * 预分页渲染器（fixed-layout，用于 CBZ / 固定版式书）不带，从 renderer.index 取。
 */
function currentIndex(view: any, contents: any): number | null {
  if (typeof contents?.index === "number") return contents.index;
  const index = view?.renderer?.index;
  return typeof index === "number" ? index : null;
}

/**
 * 当前节的章节名。走 foliate 自己的目录进度（内部就是 book.toc 建的索引），
 * 与全书搜索给出的 label 同源；查不到就退回「当前节」，不显示空章节名。
 */
function sectionLabel(view: any, index: number): string {
  try {
    const label = String(view.getProgressOf?.(index)?.tocItem?.label ?? "").trim();
    if (label) return label;
  } catch {
    /* 目录不可用就退回「当前节」 */
  }
  return "当前节";
}

/**
 * 全书搜索里某一组的章节名。foliate 给的 label 在无目录的书上是空串，
 * 这时用命中 CFI 反查节号，给「第 N 节」兜底。
 */
function groupLabel(view: any, label: string, cfi: string): string {
  const text = String(label ?? "").trim();
  if (text) return text;
  try {
    const index = view.resolveCFI?.(cfi)?.index;
    if (typeof index === "number" && index >= 0) return `第 ${index + 1} 节`;
  } catch {
    /* 反查失败就退回「正文」 */
  }
  return "正文";
}

export function useSearch(
  viewRef: MutableRefObject<any>,
  onNotice: (msg: string) => void,
) {
  const [query, setQueryState] = useState("");
  const [scope, setScope] = useState<SearchScope>("local");
  const [localHits, setLocalHits] = useState<SearchHit[]>([]);
  const [bookGroups, setBookGroups] = useState<SearchGroup[]>([]);
  const [searching, setSearching] = useState(false);
  const [cancelled, setCancelled] = useState(false);
  const [error, setError] = useState("");
  const [hitCount, setHitCount] = useState(0);
  const [truncated, setTruncated] = useState(false);
  const [progress, setProgress] = useState(0);

  // 递增序号：新搜索作废旧搜索的结果
  const seqRef = useRef(0);
  const timerRef = useRef(0);
  const genRef = useRef<any>(null);
  // 档 1 手动加的描边标注，换查询/卸载时清掉
  const notesRef = useRef<string[]>([]);

  /** 停掉正在跑的 generator（for await 会调用 generator.return()） */
  const stopScan = useCallback(() => {
    const gen = genRef.current;
    genRef.current = null;
    if (gen && typeof gen.return === "function") {
      try {
        const p = gen.return();
        if (p && typeof p.catch === "function") p.catch(() => {});
      } catch {
        /* 已经结束了 */
      }
    }
  }, []);

  /** 移除档 1 手动加的描边标注 */
  const clearNotes = useCallback(() => {
    const view = viewRef.current;
    for (const value of notesRef.current) {
      try {
        const p = view?.deleteAnnotation?.({ value });
        if (p && typeof p.catch === "function") p.catch(() => {});
      } catch {
        /* 忽略 */
      }
    }
    notesRef.current = [];
  }, [viewRef]);

  /** 档 1：搜当前节 */
  const searchLocal = useCallback(
    (raw: string) => {
      const view = viewRef.current;
      const q = raw.trim();
      window.clearTimeout(timerRef.current);
      if (!view) {
        setError("正文还没准备好");
        return;
      }
      // 新搜索作废旧搜索
      seqRef.current += 1;
      stopScan();
      clearNotes();
      setError("");
      setCancelled(false);
      setTruncated(false);
      setProgress(0);
      // 局部搜索是同步的，跑完就没在搜了：接手「搜索中」这个状态，
      // 否则被顶掉的全书搜索会把标记永久留在 true 上（面板一直显示「搜索中」）
      setSearching(false);
      setScope("local");

      // 漫画书没有文字层：说清楚是「没有可搜的文字」，不是「不支持漫画」
      if (!hasTextLayer(view)) {
        setError(COMIC_HINT);
        onNotice(COMIC_HINT);
        return;
      }
      const contents = view.renderer?.getContents?.()[0];
      const doc = contents?.doc;
      const index = currentIndex(view, contents);
      if (!doc || index === null) {
        setError("正文还没准备好");
        return;
      }
      if (!q) {
        setLocalHits([]);
        setHitCount(0);
        return;
      }

      const label = sectionLabel(view, index);
      const hits: SearchHit[] = [];
      try {
        const matcher = searchMatcher(textWalker, { defaultLocale: "zh" });
        for (const { range, excerpt } of matcher(doc, q)) {
          // 命中数「超出」上限才算截断。正好等于上限时结果是完整的，
          // 不该弹「已显示前 500 处」——那是误导用户去细化本不需要细化的关键词。
          // 判据与全书搜索一致：收满 500 条后又来了下一条，才算真的被截断。
          if (hits.length >= MAX_HITS) {
            setTruncated(true);
            break;
          }
          hits.push({ cfi: view.getCFI(index, range), excerpt, label });
        }
      } catch (e) {
        console.warn("local search failed", e);
        setError("搜索失败");
        setLocalHits([]);
        setHitCount(0);
        return;
      }
      setLocalHits(hits);
      setHitCount(hits.length);
      // 命中描边高亮：复用 foliate 的搜索标注机制
      for (const hit of hits) {
        const value = SEARCH_PREFIX + hit.cfi;
        try {
          const p = view.addAnnotation?.({ value });
          if (p && typeof p.catch === "function") p.catch(() => {});
        } catch {
          /* 标注失败不影响搜索结果 */
        }
        notesRef.current.push(value);
      }
    },
    [viewRef, onNotice, stopScan, clearNotes],
  );

  /** 档 2：搜全书 */
  const searchBook = useCallback(
    async (raw: string) => {
      const view = viewRef.current;
      const q = raw.trim();
      window.clearTimeout(timerRef.current);
      if (!view) {
        setError("正文还没准备好");
        return;
      }
      seqRef.current += 1;
      const seq = seqRef.current;
      stopScan();
      clearNotes();
      setError("");
      setCancelled(false);
      setTruncated(false);
      setProgress(0);
      setScope("book");
      setBookGroups([]);
      setLocalHits([]);
      setHitCount(0);
      if (!q) {
        setSearching(false);
        return;
      }
      // 漫画书没有文字层：全书搜索会静默返回 0 条，这里提前给明确提示
      if (!hasTextLayer(view)) {
        setError(COMIC_HINT);
        onNotice(COMIC_HINT);
        setSearching(false);
        return;
      }
      setSearching(true);
      let count = 0;
      try {
        const gen = view.search({ query: q });
        genRef.current = gen;
        for await (const r of gen) {
          // 期间又发起了新搜索：旧结果直接丢弃，for await 会结束 generator
          if (seq !== seqRef.current) return;
          if (r === "done") break;
          if (!r || typeof r !== "object") continue;
          // foliate 1.0.1 会把内部进度对象一并透出；没有它就按分组数估算
          if (typeof r.progress === "number") {
            setProgress(r.progress);
            continue;
          }
          if (!Array.isArray(r.subitems)) continue;
          const label = groupLabel(view, r.label, r.subitems[0]?.cfi);
          const hits: SearchHit[] = [];
          // 超出上限才算截断：正好 500 条时结果是完整的，不该提示「已显示前 500 处」。
          // 判据是「还有第 501 条」——即收满 500 条后又来了下一条，才算真的被截断。
          let overflow = false;
          for (const s of r.subitems) {
            if (count >= MAX_HITS) {
              overflow = true;
              break;
            }
            hits.push({ cfi: s.cfi, excerpt: s.excerpt, label });
            count += 1;
          }
          setBookGroups((prev) => [...prev, { label, hits }]);
          setHitCount(count);
          if (overflow) {
            setTruncated(true);
            break;
          }
        }
      } catch (e) {
        console.warn("book search failed", e);
        if (seq === seqRef.current) setError("搜索失败");
      } finally {
        if (seq === seqRef.current) setSearching(false);
      }
    },
    [viewRef, onNotice, stopScan, clearNotes],
  );

  /** 输入：去抖后自动搜当前节（全书必须显式点按钮才触发） */
  const setQuery = useCallback(
    (q: string) => {
      setQueryState(q);
      window.clearTimeout(timerRef.current);
      if (!q.trim()) return;
      timerRef.current = window.setTimeout(() => searchLocal(q), DEBOUNCE_MS);
    },
    [searchLocal],
  );

  /** 取消正在进行的扫描 */
  const cancel = useCallback(() => {
    seqRef.current += 1;
    stopScan();
    setSearching(false);
    setCancelled(true);
  }, [stopScan]);

  /** 跳到命中位置 */
  const jumpTo = useCallback(
    async (cfi: string) => {
      const view = viewRef.current;
      if (!view || !cfi) return;
      try {
        // goTo 是异步的，必须 await —— 只 try/catch 同步异常的话，
        // 异步 rejection 会被完全吞掉，用户点了命中正文纹丝不动且没有任何提示。
        await view.goTo(cfi);
      } catch (e) {
        console.warn("jump failed", e);
        onNotice("跳转失败，可能定位已失效");
      }
    },
    [viewRef, onNotice],
  );

  // 卸载/换书：停掉扫描，清掉手动加的标注
  useEffect(
    () => () => {
      window.clearTimeout(timerRef.current);
      seqRef.current += 1;
      stopScan();
      clearNotes();
    },
    [stopScan, clearNotes],
  );

  return {
    query,
    setQuery,
    scope,
    localHits,
    bookGroups,
    searching,
    cancelled,
    error,
    hitCount,
    truncated,
    progress,
    searchLocal,
    searchBook,
    cancel,
    jumpTo,
  };
}
