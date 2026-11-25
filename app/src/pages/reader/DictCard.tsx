// 查词结果卡片。词、拼音、释义、候选词与来源。
import type { DictResult } from "../../lib/core";

export function DictCard({
  dict,
  dictWord,
  onClose,
  onLookup,
}: {
  dict: DictResult;
  dictWord: string;
  onClose: () => void;
  onLookup: (word: string) => void;
}) {
  return (
    <div className="dict-card">
      <button className="dict-close" onClick={onClose}>
        ×
      </button>
      <div className="dict-head">
        <strong>{dict.word || dictWord}</strong>
        {dict.phonetic && <span className="phonetic">{dict.phonetic}</span>}
      </div>
      {dict.found ? (
        <ul className="dict-entries">
          {(dict.entries || []).map((e, i) => (
            <li key={i}>{e}</li>
          ))}
        </ul>
      ) : (
        <div className="dict-miss">没找到「{dictWord}」</div>
      )}
      {(dict.suggestions?.length ?? 0) > 0 && (
        <div className="dict-suggest">
          {dict.suggestions!.slice(0, 6).map((s) => (
            <button key={s} onClick={() => onLookup(s)}>
              {s}
            </button>
          ))}
        </div>
      )}
      <div className="dict-src">{dict.source || dict.note}</div>
    </div>
  );
}
