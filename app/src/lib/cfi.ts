// 旧进度迁移用的 DOM 文本定位。
//
// kb:<href>:<para>:<char> 里的 para 是 epubdoc 的块索引，和渲染后的 DOM
// 不一定一一对应；所以不按索引硬算，而是拿「块内文本片段」在当前 section
// 的纯文本里搜，再用 Range 反推 CFI。搜不到时由调用方降级到百分比定位。
import { api, type ResolveInfo } from "./core";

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

/** kb: 定位串的解析结果。 */
export type KbResolution = {
  /** 是否精确落到 CFI（片段命中） */
  ok: boolean;
  /** 精确命中的 CFI；降级时给的是 section 起始 CFI */
  cfi: string;
  /** 后端给的正文片段（命中后即定位到它） */
  snippet: string;
  /** 后端解析出的章节 href */
  href: string;
  /** 章节标题 */
  chapter: string;
  /** 解析出的 section 下标 */
  index: number | null;
  /** 失败原因：unsupported / href-not-found / empty-chapter / snippet-not-found / failed */
  reason: string;
  /** 后端给的补充说明 */
  message: string;
};

/**
 * 把桌面版（epubdoc）写的 kb: 定位串解析成 foliate 的 CFI。
 *
 * ⚠️ 顺序不能反：foliate 的正确用法是「先 goTo(section index) 把该 section
 * 渲染出来，再在该 doc 里找 range」—— 未渲染的 section 里根本没有 doc。
 *
 * ⚠️ 精度上限：snippet 是「段落内 24 字窗口」（kb_core.py），
 * rangeFromSnippet 归一化后按 indexOf 命中**第一处** —— 重复段落
 * （古籍/诗集很常见）可能跳到同文的第一处。所以只能说「定位到文中相同段落」，
 * 不能说「精确恢复」。
 *
 * @param opts.fallbackFraction 片段没找到时的降级比例（0~1）
 * @param opts.fallbackWhenUnresolved 连解析都失败时是否也降级
 *        （打开书时按百分比恢复要降级；纯文本书无法按位置恢复，不降级）
 */
export async function resolveKbToCfi(
  view: any,
  key: string,
  locator: string,
  opts: { fallbackFraction?: number; fallbackWhenUnresolved?: boolean } = {},
): Promise<KbResolution> {
  const empty: KbResolution = {
    ok: false, cfi: "", snippet: "", href: "", chapter: "",
    index: null, reason: "", message: "",
  };
  let info: ResolveInfo;
  try {
    info = await api.resolve(key, locator);
  } catch (e) {
    console.warn("resolve kb locator failed", e);
    return { ...empty, reason: "failed" };
  }
  if (!info?.ok || !info.href) {
    const reason = info?.reason || "failed";
    if (!opts.fallbackWhenUnresolved) {
      return { ...empty, reason, message: info?.message || "" };
    }
    const frac = Math.min(0.999, Math.max(0, opts.fallbackFraction ?? 0));
    await view.goToFraction(frac);
    const idx = view.renderer.getContents()?.[0]?.index ?? 0;
    return {
      ...empty, cfi: sectionCfi(view, idx) || "", reason,
      message: info?.message || "",
    };
  }
  const resolved = await view.book.resolveHref(info.href);
  if (!resolved || typeof resolved.index !== "number") {
    if (!opts.fallbackWhenUnresolved) {
      return { ...empty, reason: "href-not-found", href: info.href,
               chapter: info.chapter || "" };
    }
    const frac = Math.min(0.999, Math.max(0, opts.fallbackFraction ?? 0));
    await view.goToFraction(frac);
    const idx = view.renderer.getContents()?.[0]?.index ?? 0;
    return {
      ...empty, cfi: sectionCfi(view, idx) || "", reason: "href-not-found",
      href: info.href, chapter: info.chapter || "",
      message: info?.message || "",
    };
  }
  const index = resolved.index;
  // 先把该 section 渲染出来，才能拿到它的 doc
  await view.goTo(index);
  const doc = view.renderer.getContents()?.[0]?.doc;
  const range = doc ? rangeFromSnippet(doc, info.snippet || "") : null;
  if (range) {
    const cfi = view.getCFI(index, range);
    if (cfi) {
      await view.goTo(cfi);
      return {
        ok: true, cfi, snippet: info.snippet || "", href: info.href,
        chapter: info.chapter || "", index, reason: "", message: "",
      };
    }
  }
  // 片段没找到（书被重排 / 文字改过）→ 降级到该 section 的起点。
  //
  // ⚠️ 降级比例用「该 section 的序号 / 总节数」，**不用整书百分比**：
  //    书签/进度指的是某一章，跳整书百分比会落到完全无关的位置，
  //    比「停在章首」更糟。打开书那条链路另有全书百分比可用
  //    （调用方显式传 fallbackFraction）。
  const sections = view.book?.sections?.length || 0;
  const frac = opts.fallbackFraction ?? (sections ? index / sections : 0);
  await view.goToFraction(Math.min(0.999, Math.max(0, frac)));
  const idx = view.renderer.getContents()?.[0]?.index ?? index;
  return {
    ok: false, cfi: sectionCfi(view, idx) || "", snippet: info.snippet || "",
    href: info.href, chapter: info.chapter || "", index,
    reason: "snippet-not-found", message: "",
  };
}
