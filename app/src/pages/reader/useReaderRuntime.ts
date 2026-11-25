// 打开书籍的完整流程：读元数据 → 非_EPUB 先转换 → foliate 打开 →
// 恢复进度（现代 CFI 直接恢复；旧 kb: 进度按片段/百分比迁移）→ 正文样式 →
// relocate 防抖保存进度。
// 进度恢复/迁移与打开流程交织在同一异步链上，故并入本 hook 而不单独拆分。
import { useEffect } from "react";
import type { RefObject, MutableRefObject } from "react";
// 注册 <foliate-view> 自定义元素：必须先于 createElement 执行
import "foliate-js/view.js";
import { api, bookUrl, isModernCfi, type BookMeta } from "../../lib/core";
import { rangeFromSnippet, sectionCfi } from "../../lib/cfi";
import type { Runtime } from "./types";
import { SUPPORTED } from "./types";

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

        // 非 EPUB 先让 sidecar 转成 EPUB，并更新 kb:// 的路径缓存
        let ensureMs = 0;
        let converted = false;
        let cached = false;
        if (sourceExt !== ".epub") {
          opts.onStatus(sourceExt === ".txt" ? "转换 TXT…" : "准备书籍…");
          const ts = performance.now();
          const pre = await api.ensure(key);
          ensureMs = Math.round(performance.now() - ts);
          if (!pre.ok) throw new Error(pre.error || "转换失败");
          converted = !!pre.converted;
          cached = !!pre.cached;
        }

        const el = document.createElement("foliate-view");
        el.style.width = "100%";
        el.style.height = "100%";
        host.appendChild(el);
        view = el;
        viewRef.current = el;
        // 验收脚本要用它选中正文；正常 UI 不依赖
        (window as any).__readerView = el;

        opts.onStatus("解析 EPUB…");
        const t0 = performance.now();
        await view.open(bookUrl(key));
        const tOpen = performance.now();

        const oldLoc = typeof m.last?.cfi === "string" ? m.last.cfi : "";
        const modernCfi = isModernCfi(oldLoc) ? oldLoc : "";
        try {
          await view.init(
            modernCfi ? { lastLocation: modernCfi } : { showTextStart: true },
          );
        } catch {
          // 损坏 CFI 不该挡住打开书
          await view.init({ showTextStart: true });
        }
        const tInit = performance.now();
        onDoc(view.renderer.getContents?.()[0]?.doc);

        // 旧 kb: 进度 → CFI。先按文本片段精确找，找不到再按百分比降级。
        let migrated: { cfi: string; kind: "exact" | "fraction"; snippet: string } | null = null;
        let migrateMs = 0;
        if (!modernCfi && oldLoc.startsWith("kb:")) {
          const ts = performance.now();
          opts.onStatus("迁移旧进度…");
          try {
            const info = await api.resolve(key, oldLoc);
            if (info.ok && info.href) {
              const resolved = await view.book.resolveHref(info.href);
              if (resolved && typeof resolved.index === "number") {
                await view.goTo(resolved.index);
                const doc = view.renderer.getContents()[0]?.doc;
                const range = doc
                  ? rangeFromSnippet(doc, info.snippet || "")
                  : null;
                if (range) {
                  const cfi = view.getCFI(resolved.index, range);
                  if (cfi) {
                    await view.goTo(cfi);
                    await api.saveProgress(
                      key,
                      cfi,
                      Number(m.last?.percent || 0),
                      info.chapter || m.last?.chapter || "",
                    );
                    migrated = { cfi, kind: "exact", snippet: info.snippet || "" };
                  }
                }
              }
            }
            if (!migrated) {
              // 原 href 在重排后可能已不存在：用旧百分比落到大致位置
              const frac = Math.min(
                0.999,
                Math.max(0, Number(m.last?.percent || 0) / 100),
              );
              await view.goToFraction(frac);
              const idx = view.renderer.getContents()[0]?.index ?? 0;
              const cfi = sectionCfi(view, idx);
              if (cfi) {
                await api.saveProgress(
                  key,
                  cfi,
                  Number(m.last?.percent || 0),
                  m.last?.chapter || "",
                );
                migrated = { cfi, kind: "fraction", snippet: "" };
              }
            }
          } catch (e) {
            console.warn("migrate old progress failed", e);
          }
          migrateMs = Math.round(performance.now() - ts);
        }

        // PoC 结论：只改字号/行高，不碰 paginator 给 html 的左右 padding。
        // 快速连切 section 时 foliate 偶尔会在样式表未就绪时抛错，兜住即可。
        try {
          view.renderer.setStyles([
            `html, body { font-size: 17px !important; line-height: 1.35 !important; }
             body { padding-left: 6px !important; padding-right: 6px !important; }
             p { margin: 0 !important; padding: 0 !important; }`,
          ]);
        } catch (e) {
          console.warn("setStyles failed", e);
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
          if (!cfi) return;
          const frac = Number(d.fraction || 0);
          opts.onPercent(Math.round(frac * 1000) / 10);
          opts.onStatus(`已读 ${(frac * 100).toFixed(1)}%`);
          window.clearTimeout(saveTimer);
          saveTimer = window.setTimeout(async () => {
            try {
              await api.saveProgress(
                key,
                cfi,
                frac * 100,
                `第 ${(d.index ?? 0) + 1} 节`,
              );
              opts.onSaved(new Date().toLocaleTimeString());
              (window as any).__savedCfi = cfi;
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
