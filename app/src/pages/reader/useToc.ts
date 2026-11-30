// 目录（TOC）：读 foliate 的 book.toc，支持折叠、跳转、当前项高亮。
// foliate 的 TOC 项是 { label, href, subitems? }，跳转用 view.goTo(href)。
// 重排后的诗词 EPUB 会有「卷 → 每首诗」两级目录，普通书是单级或章节级。
import { useCallback, useEffect, useRef, useState } from "react";
import type { MutableRefObject } from "react";

export type TocItem = {
  label: string;
  href: string;
  subitems?: TocItem[];
};

function countAll(items: TocItem[]): number {
  return items.reduce(
    (n, it) => n + 1 + (it.subitems ? countAll(it.subitems) : 0),
    0,
  );
}

export function useToc(viewRef: MutableRefObject<any>) {
  const [toc, setToc] = useState<TocItem[]>([]);
  const [currentHref, setCurrentHref] = useState("");
  const [open, setOpen] = useState(false);
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const offRef = useRef<(() => void) | null>(null);

  // 打开书后由 runtime 回调把 book.toc 传进来
  const load = useCallback((items: TocItem[] | undefined) => {
    setToc(Array.isArray(items) ? items : []);
    setCurrentHref("");
    setCollapsed(new Set());
  }, []);

  // 挂 relocate 监听，实时高亮当前目录项
  useEffect(() => {
    const view = viewRef.current;
    if (!view) return;
    const onRelocate = (e: any) => {
      const href = e?.detail?.tocItem?.href;
      if (href) setCurrentHref(String(href));
    };
    view.addEventListener("relocate", onRelocate);
    offRef.current = () => view.removeEventListener("relocate", onRelocate);
    return () => offRef.current?.();
  }, [viewRef, toc.length]);

  const jump = useCallback(
    (href: string) => {
      const view = viewRef.current;
      if (!view || !href) return;
      view.goTo(href).catch((e: any) => console.warn("toc jump failed", e));
    },
    [viewRef],
  );

  const toggle = useCallback((href: string) => {
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (next.has(href)) next.delete(href);
      else next.add(href);
      return next;
    });
  }, []);

  return {
    toc,
    total: countAll(toc),
    open,
    setOpen,
    currentHref,
    collapsed,
    toggle,
    jump,
    load,
  };
}
