// 阅读视口同步：把外部容器（.reader-host）的尺寸变化显式传导给 foliate
// 分页器，并管理全屏切换。
//
// 背景：foliate paginator 内部虽有 ResizeObserver，但它观察的是 shadow DOM
// 里的 #container。原本 .reader-host 带 max-height:880px，窗口放大/全屏时
// host 不再增高，#container 尺寸不变，内部 observer 不触发，阅读区就卡在
// 880px 不铺满。去掉硬限制后仍需应用层兜底：窗口缩放、进入/退出全屏这类
// 视口突变，统一在这里合并到一帧后调用 renderer.render() 重排。
// foliate 的 render() 内部会 #scrollToAnchor(anchor)，正常会保持阅读位置。
import { useCallback, useEffect, useRef, useState } from "react";
import type { MutableRefObject, RefObject } from "react";

export function useReaderViewport(
  hostRef: RefObject<HTMLDivElement | null>,
  viewRef: MutableRefObject<any>,
) {
  const [fullscreen, setFullscreen] = useState(false);
  const rafRef = useRef(0);

  // 同一帧内的多次变化（resize + ResizeObserver + fullscreenchange）合并成
  // 一次重排，避免抖动时反复 render。
  const scheduleRender = useCallback(() => {
    if (rafRef.current) return;
    rafRef.current = requestAnimationFrame(() => {
      rafRef.current = 0;
      const renderer = viewRef.current?.renderer;
      if (!renderer) return;
      // 切书/切节间隙 iframe 的 doc.body 可能尚未就绪，foliate 的 render
      // 会假定它存在；此时跳过，等下一次 load/relocate 触发的同步补齐。
      const doc = renderer.getContents?.()?.[0]?.doc;
      if (!doc?.body) return;
      try {
        renderer.render();
      } catch (e) {
        console.warn("render on viewport resize failed", e);
      }
    });
  }, [viewRef]);

  useEffect(() => {
    const host = hostRef.current;
    let ro: ResizeObserver | null = null;
    if (host && typeof ResizeObserver !== "undefined") {
      let lastW = 0;
      let lastH = 0;
      ro = new ResizeObserver((entries) => {
        const cr = entries[0]?.contentRect;
        if (!cr) return;
        const w = Math.round(cr.width);
        const h = Math.round(cr.height);
        if (w === lastW && h === lastH) return;
        lastW = w;
        lastH = h;
        scheduleRender();
      });
      ro.observe(host);
    }

    const onResize = () => scheduleRender();
    const onFullscreenChange = () => {
      setFullscreen(!!document.fullscreenElement);
      // 全屏切换会改动顶栏/stage 内边距，布局稳定后需要重排一次
      scheduleRender();
    };

    window.addEventListener("resize", onResize);
    document.addEventListener("fullscreenchange", onFullscreenChange);
    return () => {
      ro?.disconnect();
      window.removeEventListener("resize", onResize);
      document.removeEventListener("fullscreenchange", onFullscreenChange);
      if (rafRef.current) cancelAnimationFrame(rafRef.current);
      rafRef.current = 0;
    };
  }, [hostRef, scheduleRender]);

  const toggleFullscreen = useCallback(async () => {
    try {
      if (document.fullscreenElement) {
        await document.exitFullscreen();
      } else {
        await document.documentElement.requestFullscreen();
      }
    } catch (e) {
      console.warn("fullscreen toggle failed", e);
    }
  }, []);

  return { fullscreen, toggleFullscreen, scheduleRender };
}
