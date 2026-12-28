// F-21：跨端定位串收敛治理 —— Tauri 侧唯一入口。
//
// P0-f 的兜底逻辑原先散落在三处：useReaderRuntime（旧进度迁移）、
// useMarks（书签/标注跳转）、useReadHistory（历史/pin 跳转），三处各写
// 一遍「kb: 还是 CFI / 解析失败怎么提示」。本模块统一收口：
//   locatorKind       —— 格式判别（与 desktop/epubdoc.py::locator_format 对齐）
//   locateLocator     —— 后端 locator.resolve + DOM 片段→CFI 的唯一实现
//   noticeForLocator  —— 按意图映射用户提示的唯一实现
//   useLocator        —— 供 hooks 调用的 jumpTo / locate
//
// 边界（沿用 P0-f，不推翻 D1）：不迁移存量、不统一两套体系；
// 书签跳转不回写 progress（书签 ≠ 阅读进度）；只有打开书迁移旧进度才回写。
import { useCallback } from "react";
import type { MutableRefObject } from "react";
import { api } from "../../lib/core";
import { locatorKind, type LocatorKind } from "../../lib/locator";
import { resolveSnippetToCfi, sectionCfi } from "../../lib/cfi";

export { locatorKind };
export type { LocatorKind };
export type LocatorIntent = "mark" | "history" | "progress";

export type LocateOptions = {
  /** 片段没找到 / 解析失败时的降级比例（0~1），仅打开书恢复进度时传 */
  fallbackFraction?: number;
  /** 连解析都失败时是否也按百分比降级（仅进度恢复可用） */
  fallbackWhenUnresolved?: boolean;
  /** 提示文案意图 */
  intent?: LocatorIntent;
};

export type LocateOutcome = {
  ok: boolean;
  cfi: string;
  kind: LocatorKind;
  reason: string;
  message: string;
  chapter: string;
  snippet: string;
  /** 是否经过后端 locator.resolve（CFI 本端直跳为 false） */
  resolved: boolean;
};

const emptyOutcome = (kind: LocatorKind, reason: string, message = ""): LocateOutcome => ({
  ok: false, cfi: "", kind, reason, message, chapter: "", snippet: "", resolved: false,
});

/**
 * 拿一个 locator 跳到某处 —— 书签、历史、旧进度迁移都走这一个实现。
 *
 * 后端统一调 locator.resolve（kb: → 章节 + 正文片段；CFI → spine 映射），
 * 前端再把片段在已渲染 section 的 DOM 里反推 CFI。
 * ⚠️ 顺序不能反：必须先 goTo(section index) 渲染出 doc，才能找 range。
 */
export async function locateLocator(
  view: any,
  key: string,
  loc: string,
  opts: LocateOptions = {},
): Promise<LocateOutcome> {
  const kind = locatorKind(loc);
  if (kind === "cfi") {
    try {
      await view.goTo(loc);
      return { ...emptyOutcome("cfi", "native"), ok: true, cfi: loc };
    } catch (e) {
      console.warn("goTo locator failed", e);
      return emptyOutcome("cfi", "goTo-failed");
    }
  }
  if (kind === "kb") {
    try {
      const percent = opts.fallbackFraction == null
        ? undefined
        : Math.round(Math.min(0.999, Math.max(0, opts.fallbackFraction)) * 1000) / 10;
      const info = await api.locatorResolve(key, loc, percent);
      const dom = await resolveSnippetToCfi(view, info, opts);
      return {
        ok: dom.ok,
        cfi: dom.cfi,
        kind,
        reason: dom.reason || info?.reason || "",
        message: dom.message || info?.message || "",
        chapter: dom.chapter || info?.chapter || "",
        snippet: dom.snippet || info?.snippet || "",
        resolved: true,
      };
    } catch (e) {
      console.warn("resolve locator failed", e);
      return { ...emptyOutcome("kb", "failed"), resolved: true };
    }
  }
  // 未知/空串：只有打开书恢复进度允许按百分比降级
  if (opts.fallbackWhenUnresolved) {
    const frac = Math.min(0.999, Math.max(0, opts.fallbackFraction ?? 0));
    await view.goToFraction(frac);
    const idx = view.renderer.getContents()?.[0]?.index ?? 0;
    return { ...emptyOutcome("none", "none"), cfi: sectionCfi(view, idx) || "" };
  }
  return emptyOutcome("none", "none");
}

/** 用户提示的唯一映射：文案按意图与失败原因区分，不静默、不夸大精度。 */
export function noticeForLocator(out: LocateOutcome, intent: LocatorIntent = "mark"): string {
  if (out.kind === "cfi") {
    if (!out.ok) {
      return intent === "history" ? "这个位置的定位已失效" : "这个书签的定位已失效";
    }
    return intent === "history" ? "已回到该位置" : "";
  }
  if (out.ok) return intent === "progress" ? "" : "已定位到文中相同段落";
  if (intent === "progress") return "";
  // unsupported = Tk 版对纯文本书写的 kb: 串，Tauri 侧无法反推 EPUB 章节
  if (out.reason === "unsupported") {
    return "此进度由桌面版记录，但该书是纯文本，无法按位置恢复";
  }
  return intent === "history"
    ? "此位置由 Tk 版创建，可能因书籍重排失效"
    : "此书签由 Tk 版创建，可能因书籍重排失效";
}

/** 书签/历史等 hook 的统一跳转入口。 */
export function useLocator(
  key: string,
  viewRef: MutableRefObject<any>,
  onNotice: (msg: string) => void,
) {
  const locate = useCallback(
    (loc: string, opts: LocateOptions = {}) => {
      const view = viewRef.current;
      if (!view) return Promise.resolve(emptyOutcome(locatorKind(loc), "no-view"));
      return locateLocator(view, key, loc, opts);
    },
    [key, viewRef],
  );

  const jumpTo = useCallback(
    async (loc: string, intent: LocatorIntent = "mark") => {
      if (!loc) return;
      const out = await locate(loc, { intent });
      const msg = noticeForLocator(out, intent);
      if (msg) onNotice(msg);
    },
    [locate, onNotice],
  );

  return { locate, jumpTo };
}
