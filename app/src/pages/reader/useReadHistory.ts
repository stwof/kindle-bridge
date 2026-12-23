// F-08：最近位置回跳 + 固定页 pin。
// 历史与 pin 均存在后端 progress.json 的对应书记录下，切书/换设备后依然在。
import { useCallback, useEffect, useRef, useState } from "react";
import type { MutableRefObject } from "react";
import { api, type LocatorItem } from "../../lib/core";
import { resolveKbToCfi } from "../../lib/cfi";
import { requestJump } from "../../lib/jump";

export function useReadHistory(
  key: string,
  viewRef: MutableRefObject<any>,
  onNotice: (msg: string) => void,
) {
  const [history, setHistory] = useState<LocatorItem[]>([]);
  const [pin, setPin] = useState<LocatorItem | null>(null);
  const [pins, setPins] = useState<LocatorItem[]>([]);
  const lastRecordedRef = useRef<string>("");

  useEffect(() => {
    lastRecordedRef.current = "";
  }, [key]);

  const refresh = useCallback(async () => {
    try {
      const [state, allPins] = await Promise.all([
        api.historyGet(key),
        api.pins(),
      ]);
      setHistory(state.history || []);
      setPin(state.pin || null);
      setPins(allPins || []);
    } catch (e) {
      console.warn("load read history failed", e);
    }
  }, [key]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  /** 进度保存时顺手记一条历史；后端按 cfi 去重，前端仅在 cfi 变化时发请求。 */
  const record = useCallback(async (cfi: string, percent: number, chapter: string) => {
    if (!cfi || lastRecordedRef.current === cfi) return;
    lastRecordedRef.current = cfi;
    try {
      const res = await api.historyAdd(key, cfi, percent, chapter);
      if (res.ok && res.history) setHistory(res.history);
    } catch (e) {
      console.warn("record read history failed", e);
    }
  }, [key]);

  const currentLocation = useCallback((): LocatorItem | null => {
    const v = viewRef.current;
    const loc = v?.lastLocation;
    const cfi = typeof loc?.cfi === "string" ? loc.cfi : "";
    if (!cfi) return null;
    const index = v?.renderer?.getContents?.()[0]?.index ?? 0;
    return {
      cfi,
      percent: Number(loc?.fraction || 0) * 100,
      chapter: `第 ${index + 1} 节`,
      at: Math.floor(Date.now() / 1000),
    };
  }, [viewRef]);

  const togglePin = useCallback(async () => {
    const cur = currentLocation();
    if (!cur) {
      onNotice("正文还没准备好，无法固定当前页");
      return;
    }
    if (pin?.cfi === cur.cfi) {
      await api.pinClear(key);
      setPin(null);
      setPins((list) => list.filter((p) => p.key !== key));
      onNotice("已取消固定页");
      return;
    }
    const res = await api.pinSet(key, cur.cfi, cur.percent, cur.chapter);
    if (res.ok && res.pin) {
      setPin(res.pin);
      setPins((list) => [
        { ...res.pin!, key, title: (window as any).__lastMeta?.title || "" },
        ...list.filter((p) => p.key !== key),
      ]);
      onNotice("已固定当前页");
    }
  }, [key, currentLocation, pin, onNotice]);

  /** 点击历史项或固定页：同书直接跳，异书先带目标 CFI 再切路由。 */
  const jumpTo = useCallback(async (item: LocatorItem) => {
    if (!item.cfi) return;
    if (item.key && item.key !== key) {
      requestJump(item.key, item.cfi);
      location.hash = `#/read/${item.key}`;
      return;
    }
    const v = viewRef.current;
    if (!v) return;
    try {
      if (item.cfi.startsWith("kb:")) {
        const res = await resolveKbToCfi(v, key, item.cfi);
        if (res.ok) {
          onNotice("已定位到文中相同段落");
          return;
        }
        onNotice("此位置由 Tk 版创建，可能因书籍重排失效");
        return;
      }
      await v.goTo(item.cfi);
      onNotice("已回到该位置");
    } catch (e) {
      console.warn("history jump failed", e);
      onNotice("这个位置的定位已失效");
    }
  }, [key, viewRef, onNotice]);

  return { history, pin, pins, refresh, record, togglePin, jumpTo };
}
