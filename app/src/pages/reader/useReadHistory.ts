// F-08：最近位置回跳 + 固定页 pin。
// 历史与 pin 均存在后端 progress.json 的对应书记录下，切书/换设备后依然在。
import { useCallback, useEffect, useRef, useState } from "react";
import type { MutableRefObject } from "react";
import { api, type LocatorItem } from "../../lib/core";
import { requestJump } from "../../lib/jump";
import { useLocator } from "./useLocator";

export function useReadHistory(
  key: string,
  viewRef: MutableRefObject<any>,
  onNotice: (msg: string) => void,
) {
  const [history, setHistory] = useState<LocatorItem[]>([]);
  const [pin, setPin] = useState<LocatorItem | null>(null);
  const [pins, setPins] = useState<LocatorItem[]>([]);
  const lastRecordedRef = useRef<string>("");
  // F-21：跨端定位串跳转统一收敛到 useLocator
  const locator = useLocator(key, viewRef, onNotice);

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
    await locator.jumpTo(item.cfi, "history");
  }, [key, locator]);

  return { history, pin, pins, refresh, record, togglePin, jumpTo };
}
