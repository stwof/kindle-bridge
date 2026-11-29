// 翻页：正文按钮 + 键盘快捷键。
// foliate 的正文在 iframe 里，iframe 内的 keydown 不会冒泡到主文档，
// 所以除了 window 还要给每节 doc 绑一次（WeakSet 去重，和 useDict 一致）。
// 不在 handler 里判断「rt 是否就绪」：doc 在 init 时就绑定，那时 rt 还没回传；
// 直接以 viewRef.current 是否存在为准，避免老 handler 永远处于禁用态。
import { useCallback, useEffect, useRef } from "react";
import type { MutableRefObject } from "react";

const TURN_KEYS = new Set(["ArrowLeft", "ArrowRight", "PageUp", "PageDown", " "]);

function isInteractive(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null;
  if (!el) return false;
  const tag = el.tagName?.toLowerCase();
  return (
    tag === "input" ||
    tag === "textarea" ||
    tag === "select" ||
    tag === "button" ||
    tag === "a" ||
    el.isContentEditable === true
  );
}

export function usePageTurn(viewRef: MutableRefObject<any>) {
  const boundDocs = useRef(new WeakSet<Document>());

  const turn = useCallback(
    (dir: "prev" | "next") => {
      const view = viewRef.current;
      if (!view) return;
      try {
        // foliate 的 goLeft/goRight 已按 book.dir 处理 RTL
        if (dir === "next") view.goRight?.();
        else view.goLeft?.();
      } catch (e) {
        console.warn("page turn failed", e);
      }
    },
    [viewRef],
  );

  const prev = useCallback(() => turn("prev"), [turn]);
  const next = useCallback(() => turn("next"), [turn]);

  const onKey = useCallback(
    (e: KeyboardEvent) => {
      if (!TURN_KEYS.has(e.key)) return;
      if (e.ctrlKey || e.metaKey || e.altKey || e.defaultPrevented) return;
      if (isInteractive(e.target)) return;
      if (e.key === "ArrowLeft" || e.key === "PageUp") turn("prev");
      else turn("next");
      e.preventDefault();
    },
    [turn],
  );

  useEffect(() => {
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onKey]);

  const onDocReady = useCallback(
    (doc?: Document) => {
      if (!doc || boundDocs.current.has(doc)) return;
      boundDocs.current.add(doc);
      doc.addEventListener("keydown", onKey as EventListener);
    },
    [onKey],
  );

  return { prev, next, onDocReady };
}
