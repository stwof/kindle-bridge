// F-11 Book Map：全书页索引（离屏解析 + 逻辑分页 + 可跳转 CFI）。
//
// 为什么用「离屏 createDocument + 按页容量切块」而不是逐个 iframe 真分页：
//   foliate 一次只渲染一个 section 的 iframe，逐节离屏渲染 300 页大书会反复
//   load/render，既慢又容易踩 iframe 卸载竞态；而 book.sections[i].createDocument()
//   是纯内存解析，几百节通常 <200ms。页容量用当前已渲染节的实际
//   「文本长度 / renderer.pages」校准，让逻辑页与真实视觉分页尽量接近。
//   每页取页首文本节点构造 range，再经 view.getCFI() 生成与 foliate 同源的 CFI，
//   点击缩略图直接 view.goTo(cfi)，与 F-08 历史/固定页同一套定位体系。

export type BookPage = {
  /** 全书逻辑页序，从 0 开始 */
  index: number;
  sectionIndex: number;
  /** 页首文本节点的 CFI，供 view.goTo() 跳转 */
  cfi: string;
  /** 页首文本（缩略图内容的来源） */
  text: string;
  /** 页内最近的标题（若有） */
  heading: string;
  /** 本页字符数，决定缩略图行密度 */
  chars: number;
  /** 全书位置比例 0..1 */
  fraction: number;
};

export type BookMapData = {
  pages: BookPage[];
  charsPerPage: number;
  totalChars: number;
  builtMs: number;
};

type Block = {
  text: string;
  // 页首定位用：该块里第一个非空文本节点与偏移
  node: Text | null;
  offset: number;
  heading: boolean;
  headingText: string;
};

const SKIP_TAGS = new Set([
  "SCRIPT", "STYLE", "NOSCRIPT", "TEMPLATE", "SVG", "MATH",
  "NAV", "HEADER", "FOOTER", "FORM", "BUTTON", "INPUT",
]);
const BLOCK_TAGS = new Set([
  "P", "H1", "H2", "H3", "H4", "H5", "H6", "LI", "BLOCKQUOTE",
  "PRE", "DT", "DD", "FIGCAPTION", "CAPTION", "TD", "TH",
]);
const HEADING_TAGS = new Set(["H1", "H2", "H3", "H4", "H5", "H6"]);

function isHidden(el: Element): boolean {
  if (el.hasAttribute("hidden") || el.getAttribute("aria-hidden") === "true") return true;
  const style = (el as HTMLElement).style;
  if (!style) return false;
  return style.display === "none" || style.visibility === "hidden";
}

function firstTextNode(el: Element): { node: Text | null; offset: number } {
  const walker = el.ownerDocument.createTreeWalker(el, NodeFilter.SHOW_TEXT);
  let n: Node | null;
  while ((n = walker.nextNode())) {
    const t = n as Text;
    const s = (t.nodeValue || "").trim();
    if (s) {
      const raw = t.nodeValue || "";
      return { node: t, offset: Math.max(0, raw.indexOf(s.charAt(0))) };
    }
  }
  return { node: null, offset: 0 };
}

/** 从离屏 section 文档里抽出可读正文块（保留文本节点供 CFI 生成）。 */
function extractBlocks(doc: Document): Block[] {
  const out: Block[] = [];
  const root = doc.body || doc.documentElement;
  if (!root) return out;

  const walk = (el: Element) => {
    const tag = el.tagName?.toUpperCase() || "";
    if (SKIP_TAGS.has(tag) || isHidden(el)) return;
    const heading = HEADING_TAGS.has(tag);
    const ownText = (el.textContent || "").replace(/\s+/g, " ").trim();

    if (BLOCK_TAGS.has(tag) || (tag === "DIV" && !el.querySelector("p,div,h1,h2,h3,h4,h5,h6,li,blockquote"))) {
      if (ownText) {
        const { node, offset } = firstTextNode(el);
        out.push({
          text: ownText,
          node,
          offset,
          heading,
          headingText: heading ? ownText : "",
        });
      }
      return;
    }

    for (const child of Array.from(el.children)) walk(child);
  };

  walk(root);
  return out;
}

/** 用当前已渲染节的实际容量校准每页字符数；无渲染信息时给 CJK 常用值。 */
function calibrateCharsPerPage(view: any, blocks: Block[][]): number {
  const pages = Math.max(1, Number(view?.renderer?.pages) || 1);
  const idx = Number(view?.renderer?.getContents?.()[0]?.index);
  const cur = Number.isInteger(idx) ? blocks[idx] : undefined;
  if (cur && cur.length) {
    const chars = cur.reduce((a, b) => a + b.text.length, 0);
    const per = chars / pages;
    // 短章/封面页容易把估算压得过小，钳制到常见区间
    if (per >= 180 && per <= 2000) return Math.round(per);
  }
  return 600;
}

function makeCfi(view: any, sectionIndex: number, node: Text | null, offset: number): string {
  const fallback = () => {
    try {
      return view.book?.sections?.[sectionIndex]?.cfi || "";
    } catch {
      return "";
    }
  };
  if (!node || !node.ownerDocument) return fallback();
  try {
    const doc = node.ownerDocument;
    const range = doc.createRange();
    const len = (node.nodeValue || "").length;
    range.setStart(node, Math.min(offset, len));
    range.setEnd(node, Math.min(offset + 1, len));
    if (typeof view.getCFI === "function") return view.getCFI(sectionIndex, range) || fallback();
  } catch {
    /* 个别畸形文档的节点可能已脱树，退回节级 CFI */
  }
  return fallback();
}

/** 构建全书页索引。只读 book.sections，不改动当前阅读位置。 */
export async function buildBookMap(view: any, opts: { charsPerPage?: number } = {}): Promise<BookMapData> {
  const t0 = performance.now();
  const sections: any[] = view?.book?.sections || [];
  const blocksBySection: Block[][] = [];
  for (let i = 0; i < sections.length; i++) {
    const sec = sections[i];
    if (sec?.linear === "no") {
      blocksBySection.push([]);
      continue;
    }
    try {
      const doc = await sec.createDocument();
      blocksBySection.push(doc ? extractBlocks(doc) : []);
    } catch {
      blocksBySection.push([]);
    }
  }

  const charsPerPage = Math.max(120, Math.min(2400,
    Number(opts.charsPerPage) || calibrateCharsPerPage(view, blocksBySection)));
  const totalChars = blocksBySection.reduce(
    (a, bs) => a + bs.reduce((b, blk) => b + blk.text.length, 0), 0);
  if (!totalChars) {
    return { pages: [], charsPerPage, totalChars: 0, builtMs: Math.round(performance.now() - t0) };
  }

  const pages: BookPage[] = [];
  let seen = 0;
  let heading = "";
  let buf: string[] = [];
  let pageChars = 0;
  let first: { node: Text | null; offset: number } | null = null;
  let headingOfPage = "";

  const flush = (sectionIndex: number) => {
    const text = buf.join(" ").replace(/\s+/g, " ").trim();
    if (!text && !first) return;
    const chars = Math.max(1, pageChars || text.length);
    pages.push({
      index: pages.length,
      sectionIndex,
      cfi: makeCfi(view, sectionIndex, first?.node || null, first?.offset || 0),
      text: text.slice(0, 240),
      heading: headingOfPage,
      chars,
      fraction: Math.min(1, (seen + chars / 2) / totalChars),
    });
    seen += chars;
    buf = [];
    pageChars = 0;
    first = null;
    headingOfPage = "";
  };

  for (let s = 0; s < blocksBySection.length; s++) {
    const blocks = blocksBySection[s];
    for (const blk of blocks) {
      if (blk.heading && blk.headingText) {
        heading = blk.headingText;
        // 新标题另起一页，缩略图更接近真实书页
        if (buf.length) flush(s);
      }
      let rest = blk.text;
      while (rest.length) {
        const room = charsPerPage - pageChars;
        if (room <= 0) {
          flush(s);
          continue;
        }
        const take = rest.slice(0, room);
        if (!first && blk.node) first = { node: blk.node, offset: blk.offset };
        if (!headingOfPage) headingOfPage = heading;
        buf.push(take);
        pageChars += take.length;
        rest = rest.slice(room);
        if (pageChars >= charsPerPage) flush(s);
      }
    }
    // 每节结束时收尾，避免下一节的文本并到上一节页里
    if (buf.length) flush(s);
  }
  if (buf.length) flush(Math.max(0, blocksBySection.length - 1));

  return {
    pages,
    charsPerPage,
    totalChars,
    builtMs: Math.round(performance.now() - t0),
  };
}

/** 由 foliate relocate 的全书比例（0..1）反查当前逻辑页，最稳。 */
export function findPageByFraction(pages: BookPage[], fraction: number): number {
  if (!pages.length) return -1;
  const f = Math.max(0, Math.min(1, Number(fraction) || 0));
  let lo = 0, hi = pages.length - 1;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (pages[mid].fraction < f) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

/** 由当前 CFI 反查最接近的逻辑页（CFI 含节级 /6/N! 前缀）。 */
export function findPageByCfi(pages: BookPage[], cfi: string): number {
  if (!cfi || !pages.length) return -1;
  const m = cfi.match(/^epubcfi\(\/6(?:\[[^\]]*\])?\/(\d+)/);
  if (m && Number(m[1]) % 2 === 0) {
    const sectionIndex = Number(m[1]) / 2 - 1;
    const inSection = pages.filter((p) => p.sectionIndex === sectionIndex);
    if (inSection.length) {
      // 用 CFI 的末段偏移做节内近似排序
      const tail = cfi.split("!").pop() || "";
      const pos = Number(tail.match(/,(\d+)/)?.[1] || 0);
      const ratio = Math.min(1, pos / 40);
      const pick = Math.min(inSection.length - 1, Math.round(ratio * (inSection.length - 1)));
      return inSection[pick].index;
    }
  }
  // 没有节级信息时按 CFI 字符串前缀做二分近似
  let lo = 0, hi = pages.length - 1;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (pages[mid].cfi < cfi) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}
