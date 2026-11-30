// 阅读页各 hook 共享的类型与常量。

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
