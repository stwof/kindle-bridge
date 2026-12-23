// F-08：最近位置回跳 + 固定页 pin（折叠区块，不占侧栏 tab）。
import type { LocatorItem } from "../../lib/core";

export function formatAgo(at: number): string {
  if (!at) return "";
  const sec = Math.max(0, Math.floor(Date.now() / 1000) - at);
  if (sec < 60) return "刚刚";
  if (sec < 3600) return `${Math.floor(sec / 60)} 分钟前`;
  if (sec < 86400) return `${Math.floor(sec / 3600)} 小时前`;
  const d = new Date(at * 1000);
  return `${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function labelOf(item: LocatorItem): string {
  return item.label || item.chapter || "正文";
}

export default function HistoryPanel({
  open,
  onToggle,
  history,
  pin,
  pins,
  currentCfi,
  onTogglePin,
  onJump,
}: {
  open: boolean;
  onToggle: () => void;
  history: LocatorItem[];
  pin: LocatorItem | null;
  pins: LocatorItem[];
  currentCfi: string;
  onTogglePin: () => void;
  onJump: (item: LocatorItem) => void;
}) {
  const pinned = !!pin && pin.cfi === currentCfi;
  const total = history.length + pins.length;
  return (
    <div className="history-block">
      <button className="toc-header" onClick={onToggle}>
        <span>{open ? "▾" : "▸"} 最近位置</span>
        <span className="toc-count">{total} 项</span>
      </button>
      {open && (
        <div className="history-body">
          <div className="history-actions">
            <button
              className={pinned ? "on" : ""}
              onClick={onTogglePin}
              title={pinned ? "取消固定当前页" : "固定当前页，切书后仍可跳转"}
            >
              {pinned ? "★ 取消固定" : "☆ 固定当前页"}
            </button>
          </div>

          {pins.length > 0 && (
            <ul className="history-list pinned-list">
              {pins.map((p, i) => (
                <li key={`pin-${p.key || "cur"}-${p.cfi}-${i}`}>
                  <button className="jump" onClick={() => onJump(p)}>
                    <span className="pin-flag">★</span>
                    {p.title && <span className="loc-book">{p.title}</span>}
                    <span>{labelOf(p)}</span>
                    <span className="loc-meta">
                      {Number(p.percent || 0).toFixed(1)}% · {formatAgo(p.at)}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}

          {history.length > 0 ? (
            <ul className="history-list">
              {history.slice(0, 8).map((h, i) => (
                <li key={`h-${h.cfi}-${h.at}-${i}`}>
                  <button className="jump" onClick={() => onJump(h)}>
                    <span>{labelOf(h)}</span>
                    <span className="loc-meta">
                      {Number(h.percent || 0).toFixed(1)}% · {formatAgo(h.at)}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="hint">翻页后会自动记录最近位置</p>
          )}
        </div>
      )}
    </div>
  );
}
