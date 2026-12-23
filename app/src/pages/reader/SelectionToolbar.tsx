// F-06 划词浮动工具条：查词 / 高亮 / 朗读 / 复制就地唤起。
import type { SelectionSnapshot } from "./useSelectionToolbar";

export default function SelectionToolbar({
  selection,
  highlighted,
  onLookup,
  onToggleHighlight,
  onSpeak,
  onCopy,
  onClose,
}: {
  selection: SelectionSnapshot;
  highlighted: boolean;
  onLookup: (text: string) => void;
  onToggleHighlight: () => void;
  onSpeak: (text: string) => void;
  onCopy: (text: string) => void;
  onClose: () => void;
}) {
  return (
    <div
      className="selection-toolbar"
      style={{ left: selection.x, top: selection.y }}
      // 点按钮时别让浏览器清掉正文选区（否则某些 WebView 会先触发 selectionchange）
      onMouseDown={(e) => e.preventDefault()}
      role="toolbar"
      aria-label="划词操作"
    >
      <button onClick={() => onLookup(selection.text)} title="查词">
        ⌕ 查词
      </button>
      <button
        onClick={onToggleHighlight}
        title={highlighted ? "取消这段高亮" : "高亮这段"}
      >
        {highlighted ? "▣ 取消高亮" : "▢ 高亮"}
      </button>
      <button onClick={() => onSpeak(selection.text)} title="朗读选中文字">
        ♪ 朗读
      </button>
      <button onClick={() => onCopy(selection.text)} title="复制选中文字">
        ⧉ 复制
      </button>
      <button className="close" onClick={onClose} title="收起（Esc）">
        ×
      </button>
    </div>
  );
}
