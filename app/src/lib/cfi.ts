// 旧进度迁移用的 DOM 文本定位。
//
// kb:<href>:<para>:<char> 里的 para 是 epubdoc 的块索引，和渲染后的 DOM
// 不一定一一对应；所以不按索引硬算，而是拿「块内文本片段」在当前 section
// 的纯文本里搜，再用 Range 反推 CFI。搜不到时由调用方降级到百分比定位。

type Seg = { node: Text; start: number };

/** 收集正文文本节点；跳过 paginator 注入的 pg-header / pg-footer 子树。 */
export function docText(doc: Document): { text: string; segs: Seg[] } {
  const segs: Seg[] = [];
  let text = "";
  const walker = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT, {
    acceptNode(node: Node) {
      const el = (node as Text).parentElement;
      if (!el || el.closest('[id^="pg-"]')) return NodeFilter.FILTER_REJECT;
      return NodeFilter.FILTER_ACCEPT;
    },
  });
  let node: Node | null;
  while ((node = walker.nextNode())) {
    const t = node as Text;
    if (!t.data) continue;
    segs.push({ node: t, start: text.length });
    text += t.data;
  }
  return { text, segs };
}

function offsetsToRange(
  doc: Document,
  segs: Seg[],
  start: number,
  end: number,
): Range | null {
  const segAt = (off: number) => {
    for (let i = segs.length - 1; i >= 0; i--) {
      if (off >= segs[i].start) {
        return { seg: segs[i], local: off - segs[i].start };
      }
    }
    return null;
  };
  const s = segAt(start);
  const e = segAt(Math.max(start, end - 1));
  if (!s || !e) return null;
  const range = doc.createRange();
  range.setStart(s.seg.node, Math.min(s.local, s.seg.node.data.length));
  range.setEnd(e.seg.node, Math.min(e.local + 1, e.seg.node.data.length));
  return range;
}

/** 忽略空白匹配 snippet，返回可交给 view.getCFI(index, range) 的 Range。 */
export function rangeFromSnippet(doc: Document, snippet: string): Range | null {
  const needle = (snippet || "").replace(/\s+/g, "");
  if (needle.length < 2) return null;

  const { text, segs } = docText(doc);
  let compact = "";
  const map: number[] = [];
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (!/\s/.test(ch)) {
      compact += ch;
      map.push(i);
    }
  }
  const at = compact.indexOf(needle);
  if (at < 0) return null;
  const start = map[at];
  const end = map[at + needle.length - 1] + 1;
  return offsetsToRange(doc, segs, start, end);
}

/** section 起始 CFI：view.getCFI(index) 在不传 range 时返回 section 的基础 CFI。 */
export function sectionCfi(view: any, index: number): string | null {
  try {
    const cfi = view.getCFI(index);
    return typeof cfi === "string" && cfi ? cfi : null;
  } catch {
    return null;
  }
}
