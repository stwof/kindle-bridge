// 导航「阅读」入口：打开最近读过的一本书；没有阅读记录就回书架。
import { useEffect } from "react";
import { api } from "../lib/core";

export default function LastRead() {
  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const books = await api.shelf();
        const last = books
          .filter((b) => b.openable && b.progress?.at)
          .sort((a, b) => (b.progress.at || 0) - (a.progress.at || 0))[0];
        if (alive) location.hash = last ? `#/read/${last.key}` : "";
      } catch (e) {
        console.warn("find last read failed", e);
        if (alive) location.hash = "";
      }
    })();
    return () => {
      alive = false;
    };
  }, []);

  return <p className="muted">正在打开最近阅读…</p>;
}
