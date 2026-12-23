import { useEffect } from "react";
import type { ZoomImage } from "./useImageZoom";

export default function ImageZoomOverlay({
  image,
  zoom,
  setZoom,
  onClose,
}: {
  image: ZoomImage;
  zoom: number;
  setZoom: (z: number) => void;
  onClose: () => void;
}) {
  const zoomBy = (delta: number) =>
    setZoom(Math.min(4, Math.max(0.25, Math.round((zoom + delta) * 100) / 100)));

  useEffect(() => {
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const d = e.deltaY < 0 ? 0.25 : -0.25;
      setZoom(Math.min(4, Math.max(0.25, Math.round((zoom + d) * 100) / 100)));
    };
    window.addEventListener("wheel", onWheel, { passive: false });
    return () => window.removeEventListener("wheel", onWheel);
  }, [zoom, setZoom]);

  return (
    <div className="image-zoom-backdrop" onMouseDown={onClose}>
      <div
        className="image-zoom-bar"
        onMouseDown={(e) => e.stopPropagation()}
        role="toolbar"
        aria-label="图片缩放"
      >
        <span className="image-zoom-caption" title={image.alt}>
          {image.alt || "插图"}
        </span>
        <button onClick={() => zoomBy(-0.25)} title="缩小">
          −
        </button>
        <button className="image-zoom-pct" onClick={() => setZoom(1)} title="恢复 100%">
          {Math.round(zoom * 100)}%
        </button>
        <button onClick={() => zoomBy(0.25)} title="放大">
          +
        </button>
        <button onClick={onClose} title="关闭（Esc）">
          ×
        </button>
      </div>
      <div className="image-zoom-stage">
        <img
          src={image.src}
          alt={image.alt}
          draggable={false}
          style={{ transform: `scale(${zoom})` }}
          onMouseDown={(e) => e.stopPropagation()}
        />
      </div>
      <div className="image-zoom-hint">滚轮 / 按钮缩放 25%–400% · Esc 关闭</div>
    </div>
  );
}
