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
};

// .txt 先由 sidecar 转 EPUB 再读；mobi/azw3 走 Calibre（装了才能用）
export const SUPPORTED = [
  ".epub",
  ".txt",
  ".mobi",
  ".azw",
  ".azw3",
  ".fb2",
  ".fbz",
  ".cbz",
];
