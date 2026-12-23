// 书签与笔记：加载、增删、跳转。消息提示由调用方（onNotice）统一展示。
import { useCallback, useEffect, useState } from "react";
import type { MutableRefObject } from "react";
import { api, type Annotation, type Bookmark } from "../../lib/core";
import { resolveKbToCfi, sectionCfi } from "../../lib/cfi";

// F-07：书签/高亮/笔记合并为统一列表（all），搜索保持独立 tab
export type MarksTab = "all" | "search";

export function useMarks(
  key: string,
  viewRef: MutableRefObject<any>,
  setTab: (t: MarksTab) => void,
  onNotice: (msg: string) => void,
  /**
   * 落库回调。由 Reader.tsx 注入「高亮层」的 addHighlight ——
   * 「✎ 笔记」与「划词即高亮」走**同一条链**，
   * 否则会出现两个入口行为不一致（点笔记正文里什么都没发生，
   * 而且后端 add_annot 返回「新构造的 item」会让前端显示错色）。
   */
  onAnnotate?: (text: string, cfi: string, chapter: string) => Promise<boolean>,
) {
  const [bookmarks, setBookmarks] = useState<Bookmark[]>([]);
  const [annots, setAnnots] = useState<Annotation[]>([]);

  const refreshMarks = useCallback(async () => {
    try {
      const [b, a] = await Promise.all([
        api.bookmarks(key),
        api.annotations(key),
      ]);
      setBookmarks(b);
      setAnnots(a);
    } catch (e) {
      console.warn("load marks failed", e);
    }
  }, [key]);

  useEffect(() => {
    refreshMarks();
  }, [refreshMarks]);

  const addBookmark = useCallback(async () => {
    const v = viewRef.current;
    const contents = v?.renderer?.getContents?.()[0];
    if (!v || !contents) {
      onNotice("正文还没准备好");
      return;
    }
    const index = contents.index ?? 0;
    const loc = v.lastLocation;
    const cfi =
      (loc && typeof loc.cfi === "string" && loc.cfi) || sectionCfi(v, index);
    if (!cfi) {
      onNotice("拿不到当前位置");
      return;
    }
    const excerpt = (contents.doc?.body?.textContent || "")
      .replace(/\s+/g, " ")
      .trim()
      .slice(0, 60);
    const res = await api.addBookmark(key, cfi, `第 ${index + 1} 节`, excerpt);
    if (!res.ok) {
      onNotice(res.error || "添加书签失败");
      return;
    }
    onNotice("已加书签");
    setTab("all");
    await refreshMarks();
  }, [key, viewRef, onNotice, setTab, refreshMarks]);

  /**
   * 加一条笔记。
   * 返回是否成功 —— 调用方需要据此刷新高亮列表：笔记和高亮存在同一份
   * annotations.json 里，列表要显示高亮就不能各拉一份。
   */
  const addNote = useCallback(async (): Promise<boolean> => {
    const v = viewRef.current;
    const contents = v?.renderer?.getContents?.()[0];
    const doc: Document | undefined = contents?.doc;
    if (!v || !doc) {
      onNotice("正文还没准备好");
      return false;
    }
    const text = (doc.getSelection()?.toString() || "").trim();
    if (!text) {
      onNotice("先在正文里选中一段文字");
      return false;
    }
    let cfi = "";
    try {
      const range = doc.getSelection()!.getRangeAt(0);
      cfi = v.getCFI(contents.index ?? 0, range) || "";
    } catch {
      cfi = "";
    }
    const chapter = `第 ${(contents.index ?? 0) + 1} 节`;
    // 走高亮层的同一条链：既存下笔记，也在正文里画出高亮
    if (onAnnotate) {
      const ok = await onAnnotate(text, cfi, chapter);
      if (!ok) return false;
    } else {
      // 没有注入回调（独立使用 useMarks 时）才退回直接落库
      const res = await api.addAnnotation(key, text, cfi, chapter);
      if (!res.ok) {
        onNotice(res.error || "添加笔记失败");
        return false;
      }
    }
    onNotice("已记笔记");
    setTab("all");
    await refreshMarks();
    return true;
  }, [key, viewRef, onNotice, setTab, refreshMarks, onAnnotate]);

  const removeBookmark = useCallback(
    async (id: string) => {
      await api.removeBookmark(key, id);
      await refreshMarks();
    },
    [key, refreshMarks],
  );

  const removeAnnotation = useCallback(
    async (id: string) => {
      await api.removeAnnotation(key, id);
      await refreshMarks();
    },
    [key, refreshMarks],
  );

  const jumpTo = useCallback(async (cfi: string) => {
    if (!cfi) return;
    const view = viewRef.current;
    if (!view) return;
    if (!cfi.startsWith("kb:")) {
      // 本端（Tauri/foliate）写的 CFI，直接跳
      try {
        await view.goTo(cfi);
      } catch (e) {
        console.warn("jump failed", e);
        onNotice("这个书签的定位已失效");
      }
      return;
    }
    // 桌面版（epubdoc/Tk）写的 kb: 串：本端读不懂，得先解析成 CFI。
    //
    // ⚠️ 不回写阅读进度：书签跳转 ≠ 阅读进度，
    //    回写会把用户浏览的位置改成书签的位置。
    // ⚠️ 精度上限：片段是段落内 24 字窗口，重复段落可能命中第一处，
    //    所以文案只能说「定位到文中相同段落」，不能说「精确恢复」。
    try {
      const res = await resolveKbToCfi(view, key, cfi);
      if (res.ok) {
        onNotice("已定位到文中相同段落");
        return;
      }
      if (res.reason === "unsupported") {
        onNotice("此进度由桌面版记录，但该书是纯文本，无法按位置恢复");
        return;
      }
      onNotice("此书签由 Tk 版创建，可能因书籍重排失效");
    } catch (e) {
      console.warn("jump kb locator failed", e);
      onNotice("此书签由 Tk 版创建，可能因书籍重排失效");
    }
  }, [key, viewRef, onNotice]);

  return {
    bookmarks,
    annots,
    addBookmark,
    addNote,
    removeBookmark,
    removeAnnotation,
    jumpTo,
  };
}
