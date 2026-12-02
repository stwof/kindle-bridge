// 搜索面板（F-01）：输入框 + 两个动作（当前节 / 全书）+ 结果列表。
//
// 结果分两态：档 1 局部搜索是扁平命中列表（每条自带章节名），
// 档 2 全书搜索按节分组。两态用 scope 区分，不塞进同一个数据结构。
import type { SearchGroup, SearchHit, SearchScope } from "./types";
import { MAX_HITS } from "./useSearch";

export default function SearchPanel({
  query,
  onQueryChange,
  onSearchLocal,
  onSearchBook,
  onCancel,
  onJump,
  scope,
  localHits,
  bookGroups,
  searching,
  cancelled,
  error,
  hitCount,
  truncated,
  progress,
}: {
  query: string;
  onQueryChange: (q: string) => void;
  onSearchLocal: () => void;
  onSearchBook: () => void;
  onCancel: () => void;
  onJump: (cfi: string) => void | Promise<void>;
  scope: SearchScope;
  localHits: SearchHit[];
  bookGroups: SearchGroup[];
  searching: boolean;
  cancelled: boolean;
  error: string;
  hitCount: number;
  truncated: boolean;
  progress: number;
}) {
  const groups: SearchGroup[] =
    scope === "book"
      ? bookGroups
      : localHits.length
        ? [{ label: localHits[0].label, hits: localHits }]
        : [];

  const percent = Math.round(Math.max(0, Math.min(1, progress)) * 100);

  return (
    <div className="search-panel">
      <input
        className="search-input"
        value={query}
        placeholder="搜索书内文字…"
        aria-label="搜索书内文字"
        onChange={(e) => onQueryChange(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            onSearchLocal();
          }
        }}
      />
      <div className="search-actions">
        {/* 搜索中仍可点：新搜索会取消上一次（hook 内已处理），只有「取消」是禁用态的终点 */}
        <button type="button" onClick={onSearchLocal}>搜索当前节</button>
        <button type="button" onClick={onSearchBook}>搜索全书</button>
        {searching && (
          <button type="button" className="search-cancel" onClick={onCancel}>
            取消
          </button>
        )}
      </div>

      {searching && (
        <p className="marks-msg">
          搜索中…{scope === "book" && percent > 0 ? ` ${percent}%` : ""}
        </p>
      )}
      {!searching && cancelled && <p className="marks-msg">已取消</p>}
      {!searching && !cancelled && error && <p className="marks-msg">{error}</p>}
      {!searching && !error && !cancelled && hitCount > 0 && (
        <p className="marks-msg">
          找到 {hitCount} 处
          {truncated ? `，已显示前 ${MAX_HITS} 处，请细化关键词` : ""}
        </p>
      )}

      <ul className="marks-list search-results">
        {groups.map((g, gi) => (
          <li key={`${gi}-${g.label}`}>
            <div className="search-group">{g.label}</div>
            {g.hits.map((h, hi) => (
              <button
                key={`${gi}-${hi}-${h.cfi}`}
                type="button"
                className="jump search-hit"
                onClick={() => void onJump(h.cfi)}
                title={h.label}
              >
                <span className="search-excerpt">
                  <span className="pre">{h.excerpt.pre}</span>
                  <mark>{h.excerpt.match}</mark>
                  <span className="post">{h.excerpt.post}</span>
                </span>
              </button>
            ))}
          </li>
        ))}
        {!searching && groups.length === 0 && (
          <li className="empty">
            {query.trim() ? "没有找到" : "输入关键词开始搜索"}
          </li>
        )}
      </ul>
    </div>
  );
}
