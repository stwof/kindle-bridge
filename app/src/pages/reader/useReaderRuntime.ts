// 打开书籍的完整流程：读元数据 → 非_EPUB 先转换 → foliate 打开 →
// 恢复进度（现代 CFI 直接恢复；旧 kb: 进度按片段/百分比迁移）→ 正文样式 →
// relocate 防抖保存进度。
// 进度恢复/迁移与打开流程交织在同一异步链上，故并入本 hook 而不单独拆分。
import { useEffect } from "react";
import type { RefObject, MutableRefObject } from "react";
// 注册 <foliate-view> 自定义元素：必须先于 createElement 执行
import "foliate-js/view.js";
import { api, bookUrl, isModernCfi, type BookMeta } from "../../lib/core";
import { locateLocator } from "./useLocator";
import { locatorKind } from "../../lib/locator";
import { takeJump } from "../../lib/jump";
import type { Runtime } from "./types";
import { SUPPORTED } from "./types";

// foliate.js 可直接解析的 MOBI 家族：走 mobi.js（isMOBI 按 BOOKMOBI magic
// 判定，与文件名无关；MOBI.open 纯 JS 解 PDB），无需 sidecar/Calibre 转换。
const MOBI_EXTS = [".mobi", ".azw", ".azw3", ".prc"];
const DIRECT_READ_EXTS = MOBI_EXTS;

export function useReaderRuntime(
  key: string,
  hostRef: RefObject<HTMLDivElement | null>,
  viewRef: MutableRefObject<any>,
  opts: {
    onStatus: (s: string) => void;
    onError: (msg: string) => void;
    onMeta: (m: BookMeta) => void;
    onPercent: (p: number) => void;
    onSaved: (t: string) => void;
    onRuntime: (rt: Runtime) => void;
    onDoc: (doc?: Document) => void;
    onToc?: (toc: any[]) => void;
    onStylesReady?: () => void;
    /** F-08：进度保存成功后通知历史记录层 */
    onMoved?: (cfi: string, percent: number, chapter: string) => void;
    /** F-08：打开书/定位后同步当前 CFI（供固定页按钮判断状态，不写盘） */
    onCurrent?: (cfi: string) => void;
  },
) {
  // opts 各成员都来自 setState 包装或稳定 useCallback，这里只在 key 变化时重跑
  useEffect(() => {
    let cancelled = false;
    let view: any = null;
    let saveTimer = 0;
    let onRelocate: ((e: any) => void) | null = null;
    const { onDoc } = opts;
    const host = hostRef.current;
    if (!host) return;
    host.innerHTML = "";

    (async () => {
      try {
        opts.onStatus("读取书目…");
        const m = await api.meta(key);
        if (cancelled) return;
        opts.onMeta(m);
        (window as any).__lastMeta = m;
        const sourceExt = (m.ext || "").toLowerCase();
        if (!SUPPORTED.includes(sourceExt)) {
          throw new Error(`暂不支持打开 ${sourceExt || "该格式"}`);
        }

        // foliate-js 原生带 mobi.js（isMOBI + MOBI.open，纯 JS 解 MOBI/PDB），
        // 无需 Calibre / sidecar 转换。kb:// 会把原始文件字节直接喂给 foliate，
        // 由 makeBook 按 BOOKMOBI magic 自动识别。故 MOBI 类跳过 ensure，直读原文件。
        // 其余：TXT/PDF 由 sidecar 转 EPUB；EPUB 可能被结构化重排（诗词合集）。
        const directMobi = MOBI_EXTS.includes(sourceExt);
        const directRead = DIRECT_READ_EXTS.includes(sourceExt);
        let ensureMs = 0;
        let converted = false;
        let cached = false;
        let reflowed = false;
        if (!directRead) {
          opts.onStatus(
            sourceExt === ".txt" ? "转换 TXT…"
              : sourceExt === ".pdf" ? "转换 PDF…"
              : "准备书籍…",
          );
          const ts = performance.now();
          const pre = await api.ensure(key);
          ensureMs = Math.round(performance.now() - ts);
          if (!pre.ok) throw new Error(pre.error || "转换失败");
          converted = !!pre.converted;
          cached = !!pre.cached;
          reflowed = !!pre.reflowed;
        } else {
          // 直读书不经 ensure_book（那是写 kb:// 路径缓存的入口），
          // 这里主动刷新一次路径，避免首启时后台 preload 尚未完成导致 404。
          opts.onStatus("解析 MOBI…");
          try {
            await api.refreshShelf();
          } catch (e) {
            console.warn("refresh paths before MOBI open failed", e);
          }
        }

        const el = document.createElement("foliate-view");
        el.style.width = "100%";
        el.style.height = "100%";
        host.appendChild(el);
        view = el;
        viewRef.current = el;
        // 验收脚本要用它选中正文；正常 UI 不依赖
        (window as any).__readerView = el;

        opts.onStatus(directMobi ? "解析 MOBI…" : "解析书籍…");
        const t0 = performance.now();
        await view.open(bookUrl(key));
        const tOpen = performance.now();

        const oldLoc = typeof m.last?.cfi === "string" ? m.last.cfi : "";
        // 结构化重排会改变 section 数量与顺序，旧 CFI 的索引已失效：
        // MOBI 直读则换掉了 Calibre 转换产物，section 结构也变了。
        // 这两种情况都用百分比定位，避免跳到错误的诗/章节。
        const structureChanged = reflowed || directMobi;
        const modernCfi = isModernCfi(oldLoc) && !structureChanged ? oldLoc : "";
        try {
          await view.init(
            modernCfi ? { lastLocation: modernCfi } : { showTextStart: true },
          );
        } catch {
          // 损坏 CFI 不该挡住打开书
          await view.init({ showTextStart: true });
        }
        // 重排 / MOBI 直读结构变化后若有旧进度，按百分比落到大致位置并回写新 CFI
        if (structureChanged && !modernCfi && Number(m.last?.percent || 0) > 0) {
          try {
            const frac = Math.min(0.999, Math.max(0, Number(m.last.percent) / 100));
            await view.goToFraction(frac);
          } catch {
            /* 定位失败就停在开头，不影响阅读 */
          }
        }
        const tInit = performance.now();
        opts.onCurrent?.(typeof view.lastLocation?.cfi === "string" ? view.lastLocation.cfi : "");
        onDoc(view.renderer.getContents?.()[0]?.doc);
        // 目录交给上层（重排后的诗词书会有「卷 → 诗」两级结构）
        opts.onToc?.(view.book?.toc || []);

        // 旧 kb: 进度 → CFI。先按文本片段精确找，找不到再按百分比降级。
        // （F-21：与书签/历史跳转共用 locateLocator 单一入口；这里允许
        //  「解析也失败时也降级」，因为打开书时按百分比恢复总比停在开头好。
        //  回写进度是「打开时的迁移」，所以这里显式回写；书签跳转那条链路不回写
        //  —— 书签 ≠ 阅读进度。）
        let migrated: { cfi: string; kind: "exact" | "fraction"; snippet: string } | null = null;
        let migrateMs = 0;
        if (!modernCfi && locatorKind(oldLoc) === "kb") {
          const ts = performance.now();
          opts.onStatus("迁移旧进度…");
          try {
            const percent = Number(m.last?.percent || 0);
            const res = await locateLocator(view, key, oldLoc, {
              fallbackFraction: Math.min(0.999, Math.max(0, percent / 100)),
              fallbackWhenUnresolved: true,
              intent: "progress",
            });
            if (res.ok) {
              await api.saveProgress(
                key,
                res.cfi,
                percent,
                res.chapter || m.last?.chapter || "",
              );
              migrated = { cfi: res.cfi, kind: "exact", snippet: res.snippet || "" };
            } else if (res.cfi) {
              await api.saveProgress(key, res.cfi, percent, m.last?.chapter || "");
              migrated = { cfi: res.cfi, kind: "fraction", snippet: "" };
            }
          } catch (e) {
            console.warn("migrate old progress failed", e);
          }
          migrateMs = Math.round(performance.now() - ts);
        }

        // 统一排版 + 用户配置：样式表由 readerPrefs.buildStyle 生成，覆盖
        // 所有格式（EPUB/TXT/PDF/MOBI/FB2）的标题/段落/间距/配色；阅读模式
        // （分页/滚动/双页）走 renderer.setAttribute。二者都在书打开后套用，
        // 之后用户改设置再由 useReaderPrefs 即时重套，无需重开书。
        try {
          opts.onStylesReady?.();
        } catch (e) {
          console.warn("apply reader styles failed", e);
        }

        // F-08：跨书固定页/历史跳转在书就绪后一次性消费；
        // 放在进度恢复之后，避免被旧进度覆盖。
        const jumpCfi = takeJump(key);
        if (jumpCfi) {
          try {
            await view.goTo(jumpCfi);
            (window as any).__kbJumpCfi = jumpCfi;
          } catch (e) {
            console.warn("pending jump failed", e);
            opts.onStatus("固定页定位已失效，已恢复上次进度");
          }
        }

        const runtime: Runtime = {
          sections: view.book.sections.length,
          pages: view.renderer.pages,
          openMs: Math.round(tOpen - t0),
          initMs: Math.round(tInit - tOpen),
          resumed: !!modernCfi || !!migrated,
          startCfi: modernCfi || migrated?.cfi || null,
          migrated: !!migrated,
          migrateKind: migrated?.kind ?? null,
          migrateSnippet: migrated?.snippet ?? "",
          migrateFrom: oldLoc,
          migrateMs,
          ensureMs,
          converted,
          cached,
          reflowed,
          directMobi,
        };
        if (cancelled) return;
        opts.onRuntime(runtime);
        opts.onStatus("就绪");
        opts.onPercent(Number(m.last?.percent || 0));

        onRelocate = (e: any) => {
          const contents = view?.renderer?.getContents?.()[0];
          if (contents?.doc) onDoc(contents.doc);
          const d = e.detail || {};
          const cfi = String(d.cfi || "");
          opts.onCurrent?.(cfi);
          if (!cfi) return;
          const frac = Number(d.fraction || 0);
          opts.onPercent(Math.round(frac * 1000) / 10);
          opts.onStatus(`已读 ${(frac * 100).toFixed(1)}%`);
          window.clearTimeout(saveTimer);
          saveTimer = window.setTimeout(async () => {
            const chapter = `第 ${(d.index ?? 0) + 1} 节`;
            try {
              await api.saveProgress(key, cfi, frac * 100, chapter);
              opts.onSaved(new Date().toLocaleTimeString());
              (window as any).__savedCfi = cfi;
              opts.onMoved?.(cfi, frac * 100, chapter);
            } catch (err) {
              console.warn("save progress failed", err);
            }
          }, 1000);
        };
        view.addEventListener("relocate", onRelocate);
      } catch (e: any) {
        console.error(e);
        if (!cancelled) {
          opts.onError(String(e?.message ?? e));
          opts.onStatus("打开失败");
        }
      }
    })();

    return () => {
      cancelled = true;
      if (viewRef.current === view) viewRef.current = null;
      (window as any).__readerView = null;
      window.clearTimeout(saveTimer);
      try {
        if (view && onRelocate) view.removeEventListener("relocate", onRelocate);
      } catch {
        /* ignore */
      }
      try {
        view?.destroy?.();
      } catch {
        /* ignore */
      }
      try {
        view?.remove?.();
      } catch {
        /* ignore */
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
}
