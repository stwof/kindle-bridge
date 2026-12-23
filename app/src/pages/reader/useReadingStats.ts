// F-12：Tauri 侧阅读统计采集埋点。
// 与 Tk 侧 viewmix.py::_flush_reading_stats 同口径：
//   - 阅读时每 30s 心跳上报增量时长/页数（不重复计会话）
//   - 切书/离开页面时结算本次会话，由后端按「≥30s 才计一次有效会话」判定
import { useCallback, useEffect, useRef } from "react";
import { api } from "../../lib/core";

const DEFAULT_TICK_MS = 30000;

export function useReadingStats(key: string, tickMs = DEFAULT_TICK_MS) {
  const state = useRef({
    key,
    startAt: Date.now(),
    lastFlushAt: Date.now(),
    pendingPages: 0,
    lastCfi: "",
    closed: false,
  });

  /** 翻页时累加页数（同一 cfi 的重复 relocate 不重复计）。 */
  const onMoved = useCallback((cfi: string) => {
    const s = state.current;
    if (!cfi || s.lastCfi === cfi) return;
    s.lastCfi = cfi;
    s.pendingPages += 1;
  }, []);

  useEffect(() => {
    const s = state.current;
    s.key = key;
    s.startAt = Date.now();
    s.lastFlushAt = Date.now();
    s.pendingPages = 0;
    s.lastCfi = "";
    s.closed = false;

    const flush = async (final: boolean) => {
      if (s.closed || s.key !== key) return;
      const now = Date.now();
      const deltaSec = Math.max(0, (now - s.lastFlushAt) / 1000);
      const pages = s.pendingPages;
      const sessionSeconds = final ? Math.max(0, (now - s.startAt) / 1000) : undefined;
      s.lastFlushAt = now;
      s.pendingPages = 0;
      if (final) s.closed = true;
      if (deltaSec < 1 && !pages && !final) return;
      try {
        await api.statsAdd({
          key,
          seconds: deltaSec,
          pages,
          countSession: final,
          ...(sessionSeconds !== undefined ? { sessionSeconds } : {}),
        });
      } catch (e) {
        console.warn("flush reading stats failed", e);
      }
    };

    const timer = window.setInterval(() => {
      void flush(false);
    }, Math.max(200, tickMs));

    return () => {
      window.clearInterval(timer);
      void flush(true);
    };
  }, [key, tickMs]);

  return { onMoved };
}
