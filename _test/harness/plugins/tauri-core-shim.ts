// 把 @tauri-apps/api/core 的 invoke 桥到真实 kb_core.py 子进程（经本地 /core 转发），
// 让浏览器实测跑真实前端 Plugins.tsx + 真实后端 plugins.py + 真实临时插件目录。
export async function invoke<T>(cmd: string, args?: Record<string, unknown>): Promise<T> {
  if (cmd !== "core_call") throw new Error(`unsupported tauri command: ${cmd}`);
  const r = await fetch("/core", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(args || {}),
  });
  const d = await r.json();
  if (!d.ok) throw new Error(d.error?.message || "core error");
  return d.result as T;
}

export function convertFileSrc(path: string): string {
  return path;
}
