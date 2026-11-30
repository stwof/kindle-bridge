// 翻页：正文按钮 + 键盘快捷键 + 鼠标滚轮。
// foliate 的正文在 iframe 里，iframe 内的 keydown/wheel 都不冒泡到主文档，
// 所以除了 window 还要给每节 doc 绑一次（WeakSet 去重，和 useDict 一致）。
// 不在 handler 里判断「rt 是否就绪」：doc 在 init 时就绑定，那时 rt 还没回传；
// 直接以 viewRef.current 是否存在为准，避免老 handler 永远处于禁用态。
import { useCallback, useEffect, useRef } from "react";
import type { MutableRefObject } from "react";

const TURN_KEYS = new Set(["ArrowLeft", "ArrowRight", "PageUp", "PageDown", " "]);
// 滚轮翻页：累积到阈值才翻一页，翻完进入冷却，避免触摸板惯性一次滚掉好几页
const WHEEL_THRESHOLD = 80;
const WHEEL_COOLDOWN_MS = 420;
const WHEEL_IDLE_MS = 700;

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

/** 把不同 deltaMode（像素/行/页）归一到大致像素，保证鼠标和触摸板手感接近 */
function wheelPixels(e: WheelEvent): number {
  let d = e.deltaY;
  if (e.deltaMode === 1) d *= 16; // 行
  else if (e.deltaMode === 2) d *= window.innerHeight; // 页
  return d;
}

export function usePageTurn(viewRef: MutableRefObject<any>) {
  const boundDocs = useRef(new WeakSet<Document>());
  const wheel = useRef({ acc: 0, dir: 0, lastTurn: 0, lastEvent: 0 });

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

  const onWheel = useCallback(
    (e: WheelEvent) => {
      const view = viewRef.current;
      if (!view) return;
      // 滚动模式交给 foliate 原生滚动，不劫持滚轮翻页
      if (view.renderer?.getAttribute?.("flow") === "scrolled") return;
      if (e.ctrlKey || e.metaKey || e.altKey || e.defaultPrevented) return;
      // 横向位移为主（触摸板左右滑）不翻页，交给 foliate 自己的 touch 逻辑
      if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) return;
      const now = performance.now();
      const st = wheel.current;
      // 两次滚动间隔太久 → 视为新一轮，清零累积
      if (now - st.lastEvent > WHEEL_IDLE_MS) {
        st.acc = 0;
        st.dir = 0;
      }
      st.lastEvent = now;
      // 冷却期内丢弃惯性事件
      if (now - st.lastTurn < WHEEL_COOLDOWN_MS) {
        e.preventDefault();
        return;
      }
      const d = wheelPixels(e);
      if (!d) return;
      const dir = d > 0 ? 1 : -1;
      // 方向变了 → 从新方向重新累积
      if (st.dir !== dir) {
        st.acc = 0;
        st.dir = dir;
      }
      st.acc += Math.abs(d);
      if (st.acc >= WHEEL_THRESHOLD) {
        st.acc = 0;
        st.lastTurn = now;
        turn(dir > 0 ? "next" : "prev");
      }
      e.preventDefault(); // 分页模式下正文不该整体滚动
    },
    [turn, viewRef],
  );

  useEffect(() => {
    window.addEventListener("wheel", onWheel, { passive: false });
    return () => window.removeEventListener("wheel", onWheel);
  }, [onWheel]);

  const onDocReady = useCallback(
    (doc?: Document) => {
      if (!doc || boundDocs.current.has(doc)) return;
      boundDocs.current.add(doc);
      doc.addEventListener("keydown", onKey as EventListener);
      doc.addEventListener("wheel", onWheel as EventListener, { passive: false });
    },
    [onKey, onWheel],
  );

  return { prev, next, onDocReady };
}
