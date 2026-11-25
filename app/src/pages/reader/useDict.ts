// 查词状态机 + 正文双击绑定。双击监听绑在渲染文档上，section 切换后
// doc 可能换新，用 WeakSet 去重；去重集合随 hook 生命周期存活。
import { useCallback, useRef, useState } from "react";
import type { MutableRefObject } from "react";
import { api, type DictResult } from "../../lib/core";

export function useDict(
  viewRef: MutableRefObject<any>,
  onNotice: (msg: string) => void,
) {
  const [dict, setDict] = useState<DictResult | null>(null);
  const [dictWord, setDictWord] = useState("");
  const [dictLoading, setDictLoading] = useState(false);
  const boundDocs = useRef(new WeakSet<Document>());

  const doLookup = useCallback(
    async (word: string) => {
      const w = word.trim().slice(0, 40);
      if (!w) return;
      setDictWord(w);
      setDictLoading(true);
      try {
        setDict(await api.lookup(w));
      } catch (e) {
        console.warn("lookup failed", e);
        setDict(null);
        onNotice("查词失败");
      } finally {
        setDictLoading(false);
      }
    },
    [onNotice],
  );

  const lookupSelection = useCallback(() => {
    const v = viewRef.current;
    const doc = v?.renderer?.getContents?.()[0]?.doc;
    const text = (doc?.getSelection()?.toString() || "").trim();
    if (!text) {
      onNotice("先在正文里选中要查的词");
      return;
    }
    onNotice("");
    doLookup(text);
  }, [viewRef, onNotice, doLookup]);

  const onDocReady = useCallback(
    (doc?: Document) => {
      if (!doc || boundDocs.current.has(doc)) return;
      boundDocs.current.add(doc);
      doc.addEventListener("dblclick", () => {
        const raw = (doc.getSelection()?.toString() || "").trim();
        const word = raw.replace(/^[\s\p{P}]+|[\s\p{P}]+$/gu, "");
        if (!word) return;
        doLookup(word.slice(0, 40));
      });
    },
    [doLookup],
  );

  const closeDict = useCallback(() => setDict(null), []);

  return { dict, dictWord, dictLoading, doLookup, lookupSelection, onDocReady, closeDict };
}
