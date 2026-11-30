// 阅读配置的 React 状态层：读写 localStorage、改参数后即时套用到已打开的 foliate view。
// 不重开书：模式走 renderer.setAttribute，字体/颜色/间距走 setStyles。
import { useCallback, useRef, useState } from "react";
import type { MutableRefObject } from "react";
import {
  DEFAULT_PREFS,
  buildStyle,
  loadPrefs,
  modeAttributes,
  savePrefs,
  type ReaderPrefs,
} from "./readerPrefs";

export function useReaderPrefs(viewRef: MutableRefObject<any>) {
  const [prefs, setPrefs] = useState<ReaderPrefs>(() => loadPrefs());
  // ref 保存最新值：运行时回调可能捕获旧闭包，这里始终读 ref
  const prefsRef = useRef<ReaderPrefs>(prefs);

  /** 把当前配置施加到 view（书刚打开、或参数变化时调用）。 */
  const apply = useCallback(
    (p: ReaderPrefs) => {
      const view = viewRef.current;
      if (!view?.renderer) return;
      // 切模式会触发 foliate paginator 的 render()，它假定 iframe 的
      // document.body 已就绪；快速切书/切节时可能短暂为 null，此时跳过，
      // 等书的 load/relocate 事件再次触发 applyReady 补齐，避免竞态报错。
      const doc = view.renderer.getContents?.()?.[0]?.doc;
      if (!doc?.body) return;
      try {
        view.renderer.setStyles(["", buildStyle(p)]);
        for (const [k, v] of Object.entries(modeAttributes(p))) {
          view.renderer.setAttribute(k, v);
        }
      } catch (e) {
        console.warn("apply reader prefs failed", e);
      }
    },
    [viewRef],
  );

  /** 书打开后由 runtime 调一次，把持久化配置补上。 */
  const applyReady = useCallback(() => apply(prefsRef.current), [apply]);

  const patch = useCallback(
    (partial: Partial<ReaderPrefs>) => {
      const next = { ...prefsRef.current, ...partial };
      prefsRef.current = next;
      setPrefs(next);
      savePrefs(next);
      apply(next);
    },
    [apply],
  );

  const reset = useCallback(() => patch(DEFAULT_PREFS), [patch]);

  return { prefs, patch, reset, applyReady };
}
