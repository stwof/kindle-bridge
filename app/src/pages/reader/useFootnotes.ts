// F-09 EPUB 脚注/尾注跳转：接 foliate-js 的 FootnoteHandler。
// 它监听 view 的 link 事件，按 EPUB 语义（epub:type / role / sup 启发式）
// 判定脚注引用，抽出目标脚注片段后在 render 事件里交给我们展示。
// 弹层关闭即回到引用处（主视图从未离开当前页），不依赖 view.history。
import { useEffect, useState } from "react";
import type { MutableRefObject } from "react";
// foliate-js 1.0.1 的 footnotes.js 是独立模块，必须由 view 的宿主页面 import
import { FootnoteHandler } from "foliate-js/footnotes.js";

export type FootnoteData = {
  html: string;
  href: string;
  type: string | null;
  hidden: boolean;
};

export function useFootnotes(
  viewRef: MutableRefObject<any>,
  ready: boolean,
  onNotice?: (msg: string) => void,
) {
  const [footnote, setFootnote] = useState<FootnoteData | null>(null);

  useEffect(() => {
    const view = viewRef.current;
    if (!ready || !view) return;
    const handler = new FootnoteHandler();

    const onLink = (e: Event) => {
      const detail = (e as CustomEvent).detail;
      // 非脚注链接不要拦，交给 foliate 默认跳转（普通目录/外链不受影响）
      if (!detail?.a) return;
      try {
        const r = handler.handle(view.book, e);
        if (r && typeof r.catch === "function") {
          r.catch(() => {
            onNotice?.("脚注打开失败");
          });
        }
      } catch {
        onNotice?.("脚注打开失败");
      }
    };

    // FootnoteHandler 内部新建的临时 foliate-view 未插入 DOM 时，
    // 它的分页 iframe 不会加载，load/render 永远不会触发。
    // 必须在 before-render 时挂到离屏但可布局的隐藏容器里。
    const onBeforeRender = (e: Event) => {
      const fv = (e as CustomEvent).detail?.view;
      if (!fv) return;
      const host = document.createElement("div");
      host.className = "footnote-render-host";
      host.appendChild(fv);
      document.body.appendChild(host);
    };

    const onRender = (e: Event) => {
      const d = (e as CustomEvent).detail;
      const doc = d?.view?.renderer?.getContents?.()?.[0]?.doc;
      if (!doc) {
        onNotice?.("脚注打开失败");
        return;
      }
      setFootnote({
        html: doc.body.innerHTML,
        href: d.href || "",
        type: d.type ?? null,
        hidden: !!d.hidden,
      });
      // 抽完内容后延后一拍释放临时 foliate-view 与离屏容器：
      // 立刻 close 会让 paginator 的 ResizeObserver / iframe 卸载竞态抛未捕获异常。
      const host = d.view?.parentElement;
      setTimeout(() => {
        try { d.view.close?.(); } catch { /* ignore */ }
        host?.remove();
      }, 300);
    };

    view.addEventListener("link", onLink);
    handler.addEventListener("before-render", onBeforeRender);
    handler.addEventListener("render", onRender);
    return () => {
      view.removeEventListener("link", onLink);
      handler.removeEventListener("before-render", onBeforeRender);
      handler.removeEventListener("render", onRender);
    };
  }, [ready, viewRef, onNotice]);

  return { footnote, close: () => setFootnote(null) };
}
