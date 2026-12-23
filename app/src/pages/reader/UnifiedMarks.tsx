// F-07 高亮 / 笔记 / 书签统一列表 + 关键词过滤。
// 三份数据（书签 + 高亮 + 笔记）合并成一个按时间倒序的列表，
// 每条带类型标签；关键词过滤走 useMemo 同步计算，远快于 200ms。
import { useMemo, useState } from "react";
import type { Bookmark } from "../../lib/core";
import type { HighlightRecord } from "./useHighlights";

type Kind = "bookmark" | "highlight" | "note";
const KIND_LABEL: Record<Kind, string> = {
  bookmark: "书签",
  highlight: "高亮",
  note: "笔记",
};

type UnifiedItem = {
  key: string;
  kind: Kind;
  text: string;
  meta: string;
  cfi: string;
  broken?: boolean;
  onRemove: () => void;
};

function fmtTime(ts?: number): string {
  return ts ? new Date(ts * 1000).toLocaleString() : "";
}

export default function UnifiedMarks({
  bookmarks,
  annots,
  onJump,
  onRemoveBookmark,
  onRemoveAnnot,
}: {
  bookmarks: Bookmark[];
  annots: HighlightRecord[];
  onJump: (cfi: string) => void;
  onRemoveBookmark: (id: string) => void;
  onRemoveAnnot: (id: string) => void;
}) {
  const [keyword, setKeyword] = useState("");

  const items = useMemo<UnifiedItem[]>(() => {
    const list: (UnifiedItem & { at: number })[] = [
      ...bookmarks.map((b) => ({
        key: `bm-${b.id}`,
        kind: "bookmark" as const,
        text: b.excerpt || b.chapter || "书签",
        meta: [b.chapter, fmtTime(b.created_at), b.note].filter(Boolean).join(" · "),
        cfi: b.cfi,
        at: b.created_at || 0,
        onRemove: () => onRemoveBookmark(b.id),
      })),
      ...annots.map((a) => ({
        key: `an-${a.id}`,
        kind: (a.note ? "note" : "highlight") as "note" | "highlight",
        text: a.text,
        meta: [a.chapter, fmtTime(a.at), a.note].filter(Boolean).join(" · "),
        cfi: a.cfi,
        broken: a.broken,
        at: a.at || 0,
        onRemove: () => onRemoveAnnot(a.id),
      })),
    ];
    list.sort((x, y) => y.at - x.at);
    const q = keyword.trim().toLowerCase();
    if (!q) return list;
    return list.filter((x) =>
      `${KIND_LABEL[x.kind]} ${x.text} ${x.meta}`.toLowerCase().includes(q),
    );
  }, [bookmarks, annots, keyword, onRemoveBookmark, onRemoveAnnot]);

  return (
    <div className="unified-marks">
      <input
        className="marks-filter"
        type="search"
        value={keyword}
        onChange={(e) => setKeyword(e.target.value)}
        placeholder="筛选书签 / 高亮 / 笔记…"
        aria-label="筛选标注"
      />
      {items.length === 0 ? (
        <ul className="marks-list">
          <li className="empty">
            {keyword.trim() ? "没有匹配的标注" : "还没有书签或标注"}
          </li>
        </ul>
      ) : (
        <ul className="marks-list">
          {items.map((it) => (
            <li key={it.key}>
              <button
                className="del"
                onClick={(e) => { e.stopPropagation(); it.onRemove(); }}
                title="删除"
              >
                ×
              </button>
              <button className="jump" onClick={() => onJump(it.cfi)}>
                <span className={`mark-kind kind-${it.kind}`}>{KIND_LABEL[it.kind]}</span>
                {it.text}
              </button>
              <div className="meta">
                {it.meta}
                {it.broken ? " · 定位失效" : ""}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
