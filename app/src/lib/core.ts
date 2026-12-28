// 调用层：sidecar 方法（core_call）与 Rust 命令的统一入口。
// 类型定义在 ./types.ts，经底部 re-export，页面仍从 "../lib/core" 导入。
import { invoke } from "@tauri-apps/api/core";
import type {
  Annotation,
  Book,
  BookMeta,
  Bookmark,
  ConvertResult,
  DeliverReport,
  DeliverRun,
  DeliverState,
  DictResult,
  EnsureResult,
  ExportResult,
  FreeSearch,
  FreeState,
  HighlightGroup,
  InboxItem,
  HistoryState,
  KbProgress,
  LocatorItem,
  MigrateResult,
  MigrateStatus,
  Overview,
  PluginActionResult,
  PluginView,
  ResolveInfo,
  StatsOverview,
  TtsSynth,
  TtsVoice,
} from "./types";
import { locatorKind } from "./locator";

/**
 * 把 Rust 层的裸字符串错误分类，UI 可按 kind 决定提示方式
 * （例如 core-down 时引导重启，not-allowed 属于前端 bug）。
 */
export class CoreError extends Error {
  kind: "core-down" | "not-allowed" | "timeout" | "other";

  constructor(message: string) {
    super(message);
    this.name = "CoreError";
    this.kind = /CORE_DOWN/.test(message)
      ? "core-down"
      : /not allowed/.test(message)
        ? "not-allowed"
        : /timed?\s*out|timeout/i.test(message)
          ? "timeout"
          : "other";
  }
}

function wrap(e: unknown): CoreError {
  return new CoreError(typeof e === "string" ? e : JSON.stringify(e));
}

/** sidecar 方法调用；Rust 侧负责白名单与超时。 */
export async function coreCall<T>(
  method: string,
  params: Record<string, unknown> = {},
): Promise<T> {
  try {
    return await invoke<T>("core_call", { method, params });
  } catch (e) {
    throw wrap(e);
  }
}

/** Rust 专用命令（ensure_book / refresh_shelf_paths），不走 sidecar 方法表。 */
async function rustCall<T>(cmd: string, args: Record<string, unknown> = {}): Promise<T> {
  try {
    return await invoke<T>(cmd, args);
  } catch (e) {
    throw wrap(e);
  }
}

export const api = {
  ping: () => coreCall<{ ok: boolean; version: string; python: string }>("ping"),
  shelf: (force = false) => coreCall<Book[]>("shelf.list", { force }),
  meta: (key: string) => coreCall<BookMeta>("book.meta", { key }),
  saveProgress: (key: string, cfi: string, percent: number, chapter: string) =>
    coreCall<{ ok: boolean }>("progress.set", { key, cfi, percent, chapter }),
  kbList: () => coreCall<KbProgress[]>("progress.kbList"),
  /** F-21 兼容别名：kb: 解析已收敛到 locatorResolve。 */
  resolve: (key: string, loc: string) =>
    coreCall<ResolveInfo>("progress.resolve", { key, loc }),
  /** F-21：跨端定位串统一解析入口（kb: / CFI / percent）。 */
  locatorResolve: (key: string, loc: string, percent?: number) =>
    coreCall<ResolveInfo>("locator.resolve", { key, loc, percent }),
  /** F-08：最近位置 + 固定页 */
  historyGet: (key: string) =>
    coreCall<HistoryState>("progress.historyGet", { key }),
  historyAdd: (key: string, cfi: string, percent: number, chapter: string) =>
    coreCall<{ ok: boolean; history?: LocatorItem[] }>("progress.historyAdd", {
      key, cfi, percent, chapter,
    }),
  pinSet: (key: string, cfi: string, percent: number, chapter: string, label = "") =>
    coreCall<{ ok: boolean; pin?: LocatorItem }>("progress.pinSet", {
      key, cfi, percent, chapter, label,
    }),
  pinClear: (key: string) =>
    coreCall<{ ok: boolean }>("progress.pinClear", { key }),
  pins: () => coreCall<LocatorItem[]>("progress.pins"),
  /** F-12：阅读统计采集与面板 */
  statsAdd: (p: {
    key: string;
    seconds: number;
    pages?: number;
    countSession?: boolean;
    sessionSeconds?: number;
  }) => coreCall<{ ok: boolean; skipped?: boolean }>("stats.add", p),
  statsGet: (key: string) =>
    coreCall<{ seconds?: number; pages?: number; sessions?: number }>("stats.get", { key }),
  statsOverview: (days = 14) =>
    coreCall<StatsOverview>("stats.overview", { days }),
  /** F-11：每页停留时长（Book Map 热力着色） */
  statsPageDwell: (key: string, page: number, seconds: number) =>
    coreCall<{ ok: boolean; skipped?: boolean; page?: number; seconds?: number }>(
      "stats.pageDwell", { key, page, seconds },
    ),
  statsPageDwellGet: (key: string) =>
    coreCall<Record<string, number>>("stats.pageDwellGet", { key }),
  ensure: (key: string) => rustCall<EnsureResult>("ensure_book", { key }),
  bookmarks: (key: string) => coreCall<Bookmark[]>("bookmark.list", { key }),
  addBookmark: (key: string, cfi: string, chapter: string, excerpt: string) =>
    coreCall<{ ok: boolean; item?: Bookmark; error?: string }>("bookmark.add", {
      key,
      cfi,
      chapter,
      excerpt,
    }),
  removeBookmark: (key: string, id: string) =>
    coreCall<{ ok: boolean }>("bookmark.remove", { key, id }),
  overview: () => coreCall<Overview>("overview"),
  highlights: () =>
    coreCall<{ stats: Overview["highlights"]; groups: HighlightGroup[] }>("highlights"),
  vocab: () =>
    coreCall<{ stats: Overview["vocab"]; words: Record<string, unknown>[] }>("vocab"),
  inbox: () => coreCall<InboxItem[]>("inbox.list"),
  convertFile: (name: string, direction = "auto") =>
    coreCall<ConvertResult>("inbox.convert", { name, direction }),
  calibreState: () =>
    coreCall<{ ok: boolean; version: string; installer_ready: boolean }>("calibre.state"),
  exportBooks: (keys: string[], mode = "copy", target = "azw3") =>
    coreCall<ExportResult>("export.books", { keys, mode, target }),
  /** F-03：sidecar 读 annotations.json → base64 返回；前端不碰绝对路径。 */
  exportAnnotations: (format: string) =>
    coreCall<{
      ok: boolean;
      filename?: string;
      content_b64?: string;
      mime?: string;
      error?: string;
    }>("export.annotations", { format }),
  /** F-03：Rust 命令弹保存对话框并写盘（不是 sidecar 方法，走 invoke）。 */
  saveTextFile: (name: string, content_b64: string) =>
    rustCall<string>("save_text_file", { name, content_b64 }),
  migrateStatus: () => coreCall<MigrateStatus>("migrate.status"),
  migrateRun: (source: string) =>
    coreCall<MigrateResult>("migrate.run", { source }),
  refreshShelf: () => rustCall<number>("refresh_shelf_paths"),
  importBooks: () => rustCall<{
    ok: boolean;
    added?: number;
    names?: string[];
    note?: string;
    error?: string;
  }>("import_books"),
  freeState: () => coreCall<FreeState>("free.state"),
  deliverState: () => coreCall<DeliverState>("deliver.state"),
  deliverInspect: (names: string[]) =>
    coreCall<{ reports: DeliverReport[]; missing: string[] }>("deliver.inspect", { names }),
  deliverRun: (names: string[], mode: string, push: boolean) =>
    coreCall<DeliverRun>("deliver.run", { names, mode, push }),
  deliverEml: (name: string, to = "", from = "") =>
    coreCall<{ ok: boolean; name?: string; error?: string }>("deliver.eml", { name, to, from }),
  deliverSmtp: (p: {
    name: string; to: string; from?: string;
    host?: string; port?: number; user?: string; password?: string; use_tls?: boolean;
  }) =>
    coreCall<{ ok: boolean; to?: string; size?: number; error?: string }>("deliver.smtp", p),
  ttsVoices: () => coreCall<TtsVoice[]>("tts.voices"),
  ttsSynth: (text: string, voice?: string) =>
    coreCall<TtsSynth>("tts.synth", { text, voice }),
  freeSearch: (q: string, source = "all", lang = "", page = 1) =>
    coreCall<FreeSearch>("free.search", { q, source, lang, page }),
  freeEnqueue: (items: Record<string, unknown>[]) =>
    coreCall<{ ok: boolean; added?: number; skipped?: number; error?: string }>(
      "free.enqueue",
      { items },
    ),
  classicsBuild: (id: string, target = "azw3") =>
    coreCall<{
      ok: boolean;
      title?: string;
      chapters?: number;
      note?: string;
      name?: string;
      error?: string;
    }>("classics.build", { id, target }),
  annotations: (key: string) => coreCall<Annotation[]>("annotation.list", { key }),
  addAnnotation: (key: string, text: string, cfi: string, chapter: string,
                   color?: string, style?: string, pre?: string, post?: string) =>
    coreCall<{ ok: boolean; item?: Annotation; error?: string }>("annotation.add", {
      key,
      text,
      cfi,
      chapter,
      color: color ?? "",
      style: style ?? "highlight",
      pre: pre ?? "",
      post: post ?? "",
    }),
  setAnnotationStyle: (key: string, id: string, color: string, style: string) =>
    coreCall<{ ok: boolean; item?: Annotation; error?: string }>(
      "annotation.style",
      { key, id, color, style },
    ),
  removeAnnotation: (key: string, id: string) =>
    coreCall<{ ok: boolean }>("annotation.remove", { key, id }),
  lookup: (word: string) => coreCall<DictResult>("dict.lookup", { word }),
  pluginsList: () => coreCall<PluginView>("plugins.list"),
  pluginsGate: (enabled: boolean) =>
    coreCall<PluginActionResult>("plugins.gateSet", { enabled }),
  pluginsSetEnabled: (id: string, enabled: boolean) =>
    coreCall<PluginActionResult>("plugins.setEnabled", { id, enabled }),
};

export const bookUrl = (key: string) =>
  `http://kb.localhost/book/${encodeURIComponent(key)}`;

export const isModernCfi = (cfi?: string | null) =>
  locatorKind(cfi) === "cfi";

export * from "./types";
