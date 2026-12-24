// F-11：Book Map 全书缩略图网格（覆盖阅读区的弹层）。
// 网格 DOM 一次性建立（300 页 <100ms），缩略图由 IntersectionObserver
// 按可见区懒加载，经离屏 Canvas 渲染 + LRU 缓存，不一次性渲染全书。
import { useEffect, useRef, useState } from "react";
import type { BookMapData, BookPage } from "../../lib/bookmap";
import { renderPageThumb, thumbCacheStats, type ThumbTheme } from "../../lib/thumbCache";

export default function BookMapPanel({
  bookKey,
  map,
  dwell,
  currentPage,
  theme,
  building,
  onJump,
  onClose,
}: {
  bookKey: string;
  map: BookMapData | null;
  dwell: Record<string, number>;
  currentPage: number;
  theme: ThumbTheme;
  building: boolean;
  onJump: (page: BookPage) => void;
  onClose: () => void;
}) {
  const gridRef = useRef<HTMLDivElement>(null);
  const [onlyDwell, setOnlyDwell] = useState(false);

  const maxDwell = Math.max(1, ...Object.values(dwell).map((v) => Number(v) || 0));
  const visited = Object.values(dwell).filter((v) => Number(v) > 0).length;

  // 缩略图只渲染进入视口的格子；直接写 img.src，避免 300 次 React 重渲染
  useEffect(() => {
    const grid = gridRef.current;
    if (!grid || !map?.pages.length) return;
    const thumbOf = (cell: Element) =>
      cell.querySelector("img.bm-thumb-img") as HTMLImageElement | null;
    const paint = (cell: Element) => {
      const img = thumbOf(cell);
      if (!img || img.dataset.painted) return;
      const idx = Number(cell.getAttribute("data-page"));
      const page = map.pages[idx];
      if (!page) return;
      img.dataset.painted = "1";
      img.src = renderPageThumb(bookKey, page, theme);
      (window as any).__bookMapCache = thumbCacheStats();
    };

    const io = new IntersectionObserver((entries) => {
      for (const e of entries) {
        if (e.isIntersecting) {
          paint(e.target);
          io.unobserve(e.target);
        }
      }
    }, { root: grid, rootMargin: "120px" });

    grid.querySelectorAll(".bm-cell").forEach((cell) => io.observe(cell));
    return () => io.disconnect();
  }, [bookKey, map, theme, onlyDwell]);

  // Esc 关闭
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const pages = map?.pages || [];
  const shown = onlyDwell ? pages.filter((p) => Number(dwell[String(p.index)] || 0) > 0) : pages;

  return (
    <div className="bookmap-overlay" role="dialog" aria-label="书页地图">
      <div className="bookmap-head">
        <div>
          <h3>书页地图</h3>
          <p className="muted">
            {building
              ? "正在生成页索引…"
              : `共 ${pages.length} 页 · 已停留 ${visited} 页 · 点击缩略图跳转`}
          </p>
        </div>
        <div className="bookmap-tools">
          <button
            className={onlyDwell ? "mini on" : "mini"}
            onClick={() => setOnlyDwell(!onlyDwell)}
          >
            仅看已停留
          </button>
          <button className="mini" onClick={onClose}>✕ 关闭</button>
        </div>
      </div>

      <div className="bookmap-grid" ref={gridRef}>
        {shown.length === 0 && !building && (
          <p className="hint">暂无页面索引；翻页后停留时长会显示在这里</p>
        )}
        {shown.map((page) => {
          const sec = Number(dwell[String(page.index)] || 0);
          const heat = sec > 0 ? Math.max(0.15, Math.min(1, sec / maxDwell)) : 0;
          return (
            <button
              key={page.index}
              className={`bm-cell${page.index === currentPage ? " current" : ""}`}
              data-page={page.index}
              data-cfi={page.cfi}
              data-fraction={page.fraction.toFixed(4)}
              onClick={() => onJump(page)}
              title={`第 ${page.index + 1} 页${sec > 0 ? ` · 停留 ${Math.round(sec)} 秒` : ""}${page.heading ? ` · ${page.heading}` : ""}`}
            >
              <span className="bm-frame" style={{ background: theme.bg }}>
                <img className="bm-thumb-img" alt={`第 ${page.index + 1} 页缩略图`} />
              </span>
              <span className="bm-meta">
                <span className="bm-num">{page.index + 1}</span>
                <span className="bm-dwell" style={{ background: theme.bg }}>
                  <i style={{ width: `${heat * 100}%`, background: theme.accent }} />
                </span>
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
