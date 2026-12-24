// F-11：Book Map 页索引、停留时长采集与跳转。
//
// 页索引在首次打开 Book Map 时才构建（离屏 createDocument + 逻辑分页），
// 不拖慢开书；缩略图由面板按可见区懒加载，缓存见 lib/thumbCache.ts。
// 停留时长按「当前页 → 下一页」结算，落 reading-stats.json 的 _pages 保留键，
// 与 F-12 统计同源。
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { MutableRefObject } from "react";
import { api } from "../../lib/core";
import { buildBookMap, findPageByFraction, type BookMapData, type BookPage } from "../../lib/bookmap";
import { resolvedColors, type ReaderPrefs } from "./readerPrefs";
import type { ThumbTheme } from "../../lib/thumbCache";

export function useBookMap(
  key: string,
  viewRef: MutableRefObject<any>,
  prefs: ReaderPrefs,
  onMessage: (msg: string) => void,
) {
  const [open, setOpen] = useState(false);
  const [building, setBuilding] = useState(false);
  const [map, setMap] = useState<BookMapData | null>(null);
  const [dwell, setDwell] = useState<Record<string, number>>({});
  const [currentPage, setCurrentPage] = useState(-1);

  const mapRef = useRef<BookMapData | null>(null);
  const buildingRef = useRef(false);
  const dwellRef = useRef<Record<string, number>>({});
  const lastRef = useRef<{ page: number; at: number }>({ page: -1, at: 0 });
  const keyRef = useRef(key);
  keyRef.current = key;

  const ensureMap = useCallback(async () => {
    if (mapRef.current || buildingRef.current) return mapRef.current;
    if (!viewRef.current?.book) return null;
    buildingRef.current = true;
    setBuilding(true);
    try {
      const data = await buildBookMap(viewRef.current);
      mapRef.current = data;
      setMap(data);
      return data;
    } catch (e) {
      console.warn("build book map failed", e);
      return null;
    } finally {
      buildingRef.current = false;
      setBuilding(false);
    }
  }, [viewRef]);

  const openMap = useCallback(async () => {
    setOpen(true);
    const data = await ensureMap();
    try {
      const stored = await api.statsPageDwellGet(keyRef.current);
      if (stored && typeof stored === "object") {
        dwellRef.current = stored;
        setDwell(stored);
      }
    } catch (e) {
      console.warn("load page dwell failed", e);
    }
    if (data) {
      const page = findPageByFraction(data.pages, Number((window as any).__kbFraction || 0));
      setCurrentPage(page);
      lastRef.current = { page, at: Date.now() };
    }
  }, [ensureMap]);

  const closeMap = useCallback(() => setOpen(false), []);
  const toggleMap = useCallback(() => {
    if (open) closeMap();
    else void openMap();
  }, [open, closeMap, openMap]);

  /** 结算上一页停留并把当前页设为计时起点。 */
  const settle = useCallback((page: number, now: number) => {
    const prev = lastRef.current;
    if (prev.page >= 0 && prev.page !== page) {
      const secs = Math.max(0, (now - prev.at) / 1000);
      if (secs >= 1) {
        const k = String(prev.page);
        const next = Math.round(((dwellRef.current[k] || 0) + secs) * 10) / 10;
        dwellRef.current = { ...dwellRef.current, [k]: next };
        setDwell(dwellRef.current);
        void api.statsPageDwell(keyRef.current, prev.page, secs).catch((e) => {
          console.warn("save page dwell failed", e);
        });
      }
    }
    lastRef.current = { page, at: now };
    setCurrentPage(page);
  }, []);

  /** 由 Reader 的全书比例（0..1）驱动，只在页索引就绪后计时。 */
  const onRelocated = useCallback((fraction: number) => {
    (window as any).__kbFraction = fraction;
    const data = mapRef.current;
    if (!data?.pages.length) return;
    const page = findPageByFraction(data.pages, fraction);
    if (page !== lastRef.current.page) settle(page, Date.now());
  }, [settle]);

  // 切书 / 离开页面时结算最后一页
  useEffect(() => {
    return () => {
      const prev = lastRef.current;
      lastRef.current = { page: -1, at: 0 };
      if (prev.page >= 0 && mapRef.current) {
        const secs = Math.max(0, (Date.now() - prev.at) / 1000);
        if (secs >= 1) {
          void api.statsPageDwell(keyRef.current, prev.page, secs).catch(() => {});
        }
      }
    };
  }, [key]);

  const jumpTo = useCallback(async (page: BookPage) => {
    const view = viewRef.current;
    if (!view || !page?.cfi) {
      onMessage("该页暂无定位信息");
      return;
    }
    try {
      await view.goTo(page.cfi);
      setOpen(false);
      onMessage(`已跳至第 ${page.index + 1} 页`);
    } catch (e) {
      console.warn("book map jump failed", e);
      onMessage("跳转失败，请重试");
    }
  }, [viewRef, onMessage]);

  const theme: ThumbTheme = useMemo(() => {
    const c = resolvedColors(prefs);
    return {
      bg: c.bg,
      fg: c.text,
      muted: c.soft,
      accent: c.link,
      fontSize: prefs.fontSize,
    };
  }, [prefs.theme, prefs.bgColor, prefs.textColor, prefs.fontSize]);

  return {
    open,
    building,
    map,
    dwell,
    currentPage,
    theme,
    openMap,
    closeMap,
    toggleMap,
    onRelocated,
    jumpTo,
  };
}
