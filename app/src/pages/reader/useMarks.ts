// 书签与笔记：加载、增删、跳转。消息提示由调用方（onNotice）统一展示。
import { useCallback, useEffect, useState } from "react";
import type { MutableRefObject } from "react";
import { api, type Annotation, type Bookmark } from "../../lib/core";
import { sectionCfi } from "../../lib/cfi";

export type MarksTab = "bookmarks" | "annots" | "search";

export function useMarks(
  key: string,
  viewRef: MutableRefObject<any>,
  setTab: (t: MarksTab) => void,
  onNotice: (msg: string) => void,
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
    setTab("bookmarks");
    await refreshMarks();
  }, [key, viewRef, onNotice, setTab, refreshMarks]);

  /**
   * 加一条纯文本笔记（不画高亮）。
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
    const res = await api.addAnnotation(
      key,
      text,
      cfi,
      `第 ${(contents.index ?? 0) + 1} 节`,
    );
    if (!res.ok) {
      onNotice(res.error || "添加笔记失败");
      return false;
    }
    onNotice("已记笔记");
    setTab("annots");
    await refreshMarks();
    return true;
  }, [key, viewRef, onNotice, setTab, refreshMarks]);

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
    try {
      await viewRef.current?.goTo(cfi);
    } catch (e) {
      console.warn("jump failed", e);
    }
  }, [viewRef]);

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
