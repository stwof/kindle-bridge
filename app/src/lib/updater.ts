import { check, type Update } from "@tauri-apps/plugin-updater";
import { relaunch } from "@tauri-apps/plugin-process";

export type UpdateState =
  | { kind: "idle" }
  | { kind: "checking" }
  | { kind: "none" }
  | { kind: "available"; version: string; notes: string }
  | { kind: "downloading"; progress: number }
  | { kind: "ready" }
  | { kind: "error"; message: string };

/**
 * 检查更新。预埋态下 tauri.conf.json 的 endpoints 为空数组，插件 check()
 * 会抛 "Updater does not have any endpoints set."（不是返回 null）。
 * 这里把它归一成 null，让调用方进入 "none"（未启用）状态；其它错误照常抛出。
 */
export async function checkForUpdate(): Promise<Update | null> {
  try {
    return await check();
  } catch (e) {
    const msg = String(e);
    if (/endpoint/i.test(msg) || /not configured/i.test(msg)) return null;
    throw e;
  }
}

/** 下载并安装；安装完成后调用 relaunch 重启应用。 */
export async function installUpdate(update: Update, onProgress?: (p: number) => void): Promise<void> {
  let downloaded = 0;
  let total = 0;
  await update.downloadAndInstall((event) => {
    if (event.event === "Started") {
      total = event.data.contentLength ?? 0;
    } else if (event.event === "Progress") {
      downloaded += event.data.chunkLength;
      onProgress?.(total > 0 ? Math.min(100, Math.round((downloaded / total) * 100)) : 0);
    }
  });
  await relaunch();
}
