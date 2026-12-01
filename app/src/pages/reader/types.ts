// 阅读页各 hook 共享的类型与常量。

// 书内全文搜索（F-01）：foliate 的命中结构。
// excerpt 是 foliate search.js 给的上下文片段，pre/post 各 50 字，
// 自带省略号标记，UI 直接展示，不要自己再截断。
export type SearchExcerpt = { pre: string; match: string; post: string };

// 一条命中：CFI 定位串 + 上下文 + 所属章节名。
// 章节名可能来自 foliate 给的 label（全书搜索按节分组），
// 也可能是我们按当前 section 反查出来的（局部搜索只有当前节）。
export type SearchHit = { cfi: string; excerpt: SearchExcerpt; label: string };

// 全书搜索按节分组：同一节的多个命中收在一组里。
export type SearchGroup = { label: string; hits: SearchHit[] };

// 搜索档位：local=当前节（默认），book=全书。
export type SearchScope = "local" | "book";

export type Runtime = {
  sections: number;
  pages: number;
  openMs: number;
  initMs: number;
  resumed: boolean;
  startCfi: string | null;
  migrated: boolean;
  migrateKind: "exact" | "fraction" | null;
  migrateSnippet: string;
  migrateFrom: string;
  migrateMs: number;
  ensureMs: number;
  converted: boolean;
  cached: boolean;
  reflowed: boolean;
  directMobi: boolean; // foliate 原生直读，未经 sidecar/Calibre 转换
};

// .txt/.pdf 由 sidecar 抽文本转 EPUB；mobi/azw3 走 Calibre（装了才能用）；
// 诗词合集 EPUB 会被结构化重排。所有格式最终统一渲染为 EPUB。
export const SUPPORTED = [
  ".epub",
  ".txt",
  ".text",
  ".md",
  ".pdf",
  ".mobi",
  ".azw",
  ".azw3",
  ".prc",
  ".fb2",
  ".fbz",
  ".cbz",
];
