// F-10 内嵌图片点击放大：在渲染文档上绑 click，命中正文插图时弹出大图层。
// 不改动主视图的滚动/分页状态，关闭后正文位置保持不变。
import { useCallback, useEffect, useRef, useState } from "react";

export type ZoomImage = {
  src: string;
  alt: string;
};

const MIN_SIZE = 32; // 小于此尺寸的多为装饰/公式小图标，不抢点击

export function useImageZoom() {
  const [image, setImage] = useState<ZoomImage | null>(null);
  const [zoom, setZoom] = useState(1);
  const boundDocs = useRef<Set<Document>>(new Set());

  const onDocReady = useCallback((doc?: Document) => {
    if (!doc) return;
    // 同一 doc 重排可复用，别重复绑监听
    if (boundDocs.current.has(doc)) return;
    boundDocs.current.add(doc);
    doc.addEventListener("click", (e: MouseEvent) => {
      const target = e.target as Element | null;
      const img = target?.closest?.("img") as HTMLImageElement | null;
      if (!img) return;
      // 链接里的图片让链接正常工作；数学公式/图标不放大
      if (img.closest("a[href]")) return;
      if (/math|formula|icon/i.test(`${img.className} ${img.getAttribute("alt") || ""}`)) return;
      const src = img.currentSrc || img.src;
      if (!src) return;
      // 等渲染完成后再判断尺寸；尚未加载时按可放大处理
      if (img.naturalWidth > 0 && img.naturalWidth < MIN_SIZE) return;
      const rect = img.getBoundingClientRect();
      if (rect.width > 0 && rect.width < MIN_SIZE && rect.height < MIN_SIZE) return;
      e.preventDefault();
      e.stopPropagation();
      setZoom(1);
      setImage({ src, alt: img.getAttribute("alt") || "" });
    }, true);
  }, []);

  const close = useCallback(() => setImage(null), []);

  useEffect(() => {
    if (!image) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        close();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [image, close]);

  return {
    image,
    zoom,
    setZoom,
    onDocReady,
    close,
    zoomBy: (delta: number) =>
      setZoom((z) => Math.min(4, Math.max(0.25, Math.round((z + delta) * 100) / 100))),
  };
}
