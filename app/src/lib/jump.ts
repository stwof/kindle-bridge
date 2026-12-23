// F-08：跨书跳转的一次性意图（例如从固定页列表跳到另一本书的某页）。
// 不落盘、不进 URL：切书由 location.hash 驱动，这里只在内存里带一个目标 CFI。

type PendingJump = { key: string; cfi: string; at: number };

let pending: PendingJump | null = null;

export function requestJump(key: string, cfi: string): void {
  pending = { key, cfi, at: Date.now() };
}

/** 只消费匹配当前书且未过期的跳转；过期自动丢弃，避免下次打开误跳。 */
export function takeJump(key: string): string | null {
  if (!pending || pending.key !== key || Date.now() - pending.at > 10000) {
    pending = null;
    return null;
  }
  const cfi = pending.cfi;
  pending = null;
  return cfi;
}
