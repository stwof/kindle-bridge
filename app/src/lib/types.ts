// sidecar / Rust 命令的返回类型，全部集中在此；core.ts 负责调用层。
// 页面统一从 ../lib/core 导入（core.ts re-export 本文件）。

export type BookProgress = { percent: number; chapter: string; at: number };

/** F-08：单条阅读位置（最近位置 / 固定页共用）。 */
export type LocatorItem = {
  cfi: string;
  percent: number;
  chapter: string;
  at: number;
  label?: string;
  /** 跨书固定页列表才有 key / title */
  key?: string;
  title?: string;
};

export type HistoryState = { history: LocatorItem[]; pin: LocatorItem | null };

/** F-12：阅读统计口径与 Tk reading-stats.json 一致（秒 / 翻页数 / 有效会话数）。 */
export type StatsCounts = { seconds: number; pages: number; sessions: number };
export type StatsDay = StatsCounts & { day: string };
export type StatsBook = StatsCounts & { key: string; title: string; at: number };
export type StatsOverview = {
  total: StatsCounts;
  daily: StatsDay[];
  books: StatsBook[];
};

export type Book = {
  key: string;
  title: string;
  author: string;
  ext: string;
  size: number;
  modified: string;
  drm: boolean;
  needs_convert: boolean;
  openable: boolean;
  progress: BookProgress;
};

export type BookMeta = {
  key: string;
  title: string;
  author: string;
  ext: string;
  drm: boolean;
  needs_convert: boolean;
  last: { percent?: number; cfi?: string; chapter?: string; at?: number };
  bookmarks: unknown[];
  annotations: unknown[];
};

export type Bookmark = {
  id: string;
  cfi: string;
  href: string;
  chapter: string;
  excerpt: string;
  note: string;
  created_at: number;
  updated_at: number;
};

export type Annotation = {
  id: string;
  text: string;
  cfi: string;
  note: string;
  chapter: string;
  at: number;
  /** 高亮颜色（#rgb/#rrggbb）。旧记录没有这字段 —— 空串表示用默认色。 */
  color?: string;
  /** 高亮绘制器：highlight/underline/squiggly/strikethrough/outline。 */
  style?: string;
  /** 划词时所在段落的前后文（F-03 导出用；旧记录没有这两个字段）。 */
  pre?: string;
  post?: string;
};

export type DictResult = {
  found: boolean;
  word: string;
  phonetic?: string;
  entries?: string[];
  definition?: string;
  note?: string;
  source?: string;
  suggestions?: string[];
};

export type Overview = {
  device: { connected: boolean; label: string };
  shelf: number;
  device_books: number;
  highlights: { total: number; books: number; types: Record<string, number> };
  vocab: { total: number; zh: number; en: number; lookups: number };
  calibre_ok: boolean;
  tts: { available: boolean; detail?: string | null };
};

export type HighlightGroup = {
  title: string;
  author: string;
  count: number;
  items: { text: string; type: string; chapter: string; at: number }[];
};

export type InboxItem = {
  name: string;
  size: number;
  modified: string;
  ext: string;
};

export type ConvertResult = {
  ok: boolean;
  out?: string;
  bytes?: number;
  converted?: number;
  note?: string;
  error?: string;
};

export type ExportResult = {
  ok: boolean;
  count?: number;
  out_dir?: string;
  error?: string;
};

export type FreeState = {
  active: number;
  done: number;
  failed: number;
  jobs: { title: string; status: string; percent: number }[];
};

export type DeliverState = {
  device_ok: boolean;
  calibre_ok: boolean;
  calibre_version: string;
  inbox: number;
  routes: string[];
};

export type DeliverReport = {
  name: string;
  kind: string;
  valid: boolean;
  issues: string[];
  warnings: string[];
};

export type DeliverRun = {
  ok: boolean;
  mode?: string;
  out_name?: string;
  results?: { ok: boolean; name: string; message: string }[];
  pushed?: number;
  missing?: string[];
  error?: string;
};

export type TtsVoice = {
  id: string;
  label: string;
  lang: string;
  ready?: boolean;
  note?: string;
};

export type TtsSynth = {
  ok: boolean;
  name?: string;
  duration?: number;
  sr?: number;
  voice?: string;
  bytes?: number;
  error?: string;
};

export type FreeItem = {
  id: string;
  title: string;
  author: string;
  source: string;
  source_name: string;
  downloads: number;
  files: { label: string; ext: string; native: boolean; url: string; classic: boolean }[];
};

export type FreeSearch = {
  items: FreeItem[];
  count: number;
  errors: string[];
  hint: string;
};

export type MigrateStats = {
  path: string;
  books: number;
  progress: number;
  bookmarks: number;
  annotations: number;
};

export type MigrateStatus = {
  target: MigrateStats;
  candidates: MigrateStats[];
  migrated: boolean;
};

export type MigrateResult = {
  ok: boolean;
  copied?: number;
  progress?: number;
  bookmarks?: number;
  annotations?: number;
  source?: string;
  error?: string;
};

export type KbProgress = {
  key: string;
  loc: string;
  title: string;
  ext: string;
  percent: number;
  chapter: string;
};

export type ResolveInfo = {
  ok: boolean;
  reason?: string;
  href?: string;
  chapter?: string;
  snippet?: string;
  block?: string;
  message?: string;
  para?: number;
  char?: number;
};

/** F-14：对外只开放 booksource + dictionary 两个扩展点。 */
export type PluginItem = {
  id: string;
  name: string;
  kind: string;
  version: string;
  description: string;
  source: "user" | "builtin";
  enabled: boolean;
  error: string;
  public?: boolean;
};

export type PluginView = {
  dir: string;
  gate: boolean;
  publicKinds: string[];
  reservedKinds: string[];
  items: PluginItem[];
  builtins: PluginItem[];
};

export type PluginActionResult = {
  ok: boolean;
  gate?: boolean;
  error?: string;
  id?: string;
  enabled?: boolean;
  restartRequired?: boolean;
  bootstrap?: {
    applied: string[];
    failed: { id: string; error: string }[];
    skipped: number;
  };
};

/** Rust ensure_book 命令（TXT/MOBI → EPUB 转换）。 */
export type EnsureResult = {
  ok: boolean;
  converted?: boolean;
  cached?: boolean;
  reflowed?: boolean;
  ext?: string;
  error?: string;
  need_calibre?: boolean;
};
