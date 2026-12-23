import { useEffect } from "react";
import type { FootnoteData } from "./useFootnotes";

const TYPE_LABEL: Record<string, string> = {
  footnote: "脚注",
  endnote: "尾注",
  rearnote: "尾注",
  biblioentry: "参考文献",
  definition: "释义",
  note: "注释",
};

export default function FootnoteOverlay({
  data,
  onClose,
}: {
  data: FootnoteData;
  onClose: () => void;
}) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const label = (data.type && TYPE_LABEL[data.type]) || "脚注";
  return (
    <div className="footnote-backdrop" onMouseDown={onClose}>
      <div
        className="footnote-sheet"
        role="dialog"
        aria-label={label}
        onMouseDown={(e) => e.stopPropagation()}
      >
        <div className="footnote-head">
          <span className="footnote-title">{label}</span>
          <button className="footnote-return" onClick={onClose}>
            ← 返回引用处
          </button>
        </div>
        {/* 脚注片段来自本书自身的 XHTML，已由 foliate 抽出；样式由阅读器统一排版 */}
        <div
          className="footnote-body"
          dangerouslySetInnerHTML={{ __html: data.html }}
        />
      </div>
    </div>
  );
}
