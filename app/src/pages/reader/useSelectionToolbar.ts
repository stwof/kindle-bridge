// F-06 划词浮动工具条：选区旁就地唤起「查词 / 高亮 / 朗读 / 复制」。
//
// 绑定策略与 useHighlights / useDict 一致：mouseup 绑在渲染文档的 doc 上，
// section 切换会换 doc，用 WeakSet 去重。位置换算要穿过 foliate 的 iframe：
// range.getBoundingClientRect() 给的是 iframe 内视口坐标，必须加上 iframe
// 元素在页面里的偏移，再减去 .reader-stage 的偏移才是浮层用的绝对坐标。
import { useCallback, useEffect, useRef, useState } from "react";
import type { MutableRefObject } from "react";
import { api } from "../../lib/core";
import { selectionContext } from "./useHighlights";

export type SelectionSnapshot = {
  text: string;
  cfi: string;
  chapter: string;
  pre: string;
  post: string;
  /** 相对 .reader-stage 的坐标 */
  x: number;
  y: number;
};

const SETTLE_MS = 60;
const TOOLBAR_W = 272;
const TOOLBAR_H = 40;

export function useSelectionToolbar(
  hostRef: MutableRefObject<HTMLDivElement | null>,
  viewRef: MutableRefObject<any>,
  onNotice: (msg: string) => void,
) {
  const [selection, setSelection] = useState<SelectionSnapshot | null>(null);
  const boundDocs = useRef(new WeakSet<Document>());
  const timer = useRef(0);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  const hide = useCallback(() => {
    window.clearTimeout(timer.current);
    setSelection(null);
  }, []);

  const onDocReady = useCallback(
    (doc?: Document) => {
      if (!doc || boundDocs.current.has(doc)) return;
      boundDocs.current.add(doc);
      const onUp = () => {
        window.clearTimeout(timer.current);
        timer.current = window.setTimeout(() => {
          const view = viewRef.current;
          const sel = doc.getSelection();
          if (!view || !sel || sel.isCollapsed || sel.rangeCount === 0) {
            setSelection(null);
            return;
          }
          const text = (sel.toString() || "").trim();
          if (!text) {
            setSelection(null);
            return;
          }
          const range = sel.getRangeAt(0);
          const contents = view.renderer?.getContents?.()[0];
          const index = contents?.index ?? 0;
          let cfi = "";
          try {
            cfi = view.getCFI(index, range) || "";
          } catch (e) {
            console.warn("selection toolbar cfi failed", e);
          }
          if (!cfi) {
            setSelection(null);
            return;
          }
          const stage = hostRef.current?.parentElement;
          const stageRect = stage?.getBoundingClientRect();
          const iframeRect = doc.defaultView?.frameElement?.getBoundingClientRect();
          const r = range.getBoundingClientRect();
          if (!stageRect || (r.width === 0 && r.height === 0)) {
            setSelection(null);
            return;
          }
          const left = (iframeRect?.left ?? 0) + r.left - stageRect.left;
          const top = (iframeRect?.top ?? 0) + r.top - stageRect.top;
          const x = Math.max(8, Math.min(left, stageRect.width - TOOLBAR_W - 8));
          // 优先浮在选区上方；上方放不下则落到选区下方
          const above = top - TOOLBAR_H - 8;
          const y = above >= 8 ? above : Math.min(top + r.height + 8, stageRect.height - TOOLBAR_H - 8);
          const { pre, post } = selectionContext(range);
          setSelection({ text, cfi, chapter: `第 ${index + 1} 节`, pre, post, x, y });
        }, SETTLE_MS);
      };
      doc.addEventListener("mouseup", onUp);
    },
    [hostRef, viewRef],
  );

  /** 朗读选区：复用 Voice 页的 tts.synth + http://tts.localhost 播放通道 */
  const speak = useCallback(
    async (text: string) => {
      if (audioRef.current) {
        audioRef.current.pause();
        audioRef.current = null;
      }
      try {
        const res = await api.ttsSynth(text.slice(0, 500));
        if (!res.ok || !res.name) {
          onNotice(res.error || "朗读失败");
          return;
        }
        const audio = new Audio(`http://tts.localhost/${res.name}`);
        audioRef.current = audio;
        await audio.play();
        onNotice("正在朗读选区");
      } catch (e) {
        console.warn("selection tts failed", e);
        onNotice("朗读失败");
      }
    },
    [onNotice],
  );

  /** 复制选区：优先 Clipboard API，WebView 拒权时退回 execCommand */
  const copy = useCallback(
    async (text: string) => {
      try {
        await navigator.clipboard.writeText(text);
        onNotice("已复制选区");
        return;
      } catch {
        // 兜底：临时 textarea + execCommand
      }
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand("copy");
      ta.remove();
      onNotice(ok ? "已复制选区" : "复制失败");
    },
    [onNotice],
  );

  // Esc 收起工具条；换书/卸载时停掉正在播放的朗读
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") hide();
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.clearTimeout(timer.current);
      audioRef.current?.pause();
    };
  }, [hide]);

  return { selection, hide, onDocReady, speak, copy };
}
