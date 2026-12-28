// F-14 对外扩展点注册表：与 desktop/plugins.py::PUBLIC_KINDS 严格对齐。
// theme / format 只保留协议位（Tk 内部注册机制不动），不在 Tauri 面板出现，
// 也不允许通过面板启用。
export const PUBLIC_PLUGIN_KINDS = ["booksource", "dictionary"] as const;
export type PublicPluginKind = (typeof PUBLIC_PLUGIN_KINDS)[number];

export const PLUGIN_KIND_LABELS: Record<PublicPluginKind, string> = {
  booksource: "书源",
  dictionary: "词典",
};

export function isPublicPluginKind(kind: string): kind is PublicPluginKind {
  return (PUBLIC_PLUGIN_KINDS as readonly string[]).includes(kind);
}

/** 后端返回的公开扩展点列表是否与前端注册表一致；不一致时面板要显式提示。 */
export function kindsAligned(backendKinds: string[]): boolean {
  return (
    backendKinds.length === PUBLIC_PLUGIN_KINDS.length &&
    PUBLIC_PLUGIN_KINDS.every((k, i) => backendKinds[i] === k)
  );
}
