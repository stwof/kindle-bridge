// F-11 离屏缩略图渲染 + LRU 缓存层。
//
// 用离屏 <canvas> 按阅读主题绘制书页微缩图（真实页首文字 + 排版线条），
// 不创建任何 iframe、不栅格化跨域内容，单页渲染 <1ms。
// 缓存键含书籍、页序与主题签名；主题/字号变化自动失效。
// 配合 IntersectionObserver 做到「滚动到才渲染」，300 页书网格初始化 <100ms。

import type { BookPage } from "./bookmap";

export type ThumbTheme = {
  bg: string;
  fg: string;
  muted: string;
  accent: string;
  fontSize: number;
};

export const DEFAULT_THUMB_THEME: ThumbTheme = {
  bg: "#fbfaf6",
  fg: "#2b2b2b",
  muted: "#a8a49c",
  accent: "#4f46e5",
  fontSize: 16,
};

const W = 220;
const H = 300;
const LIMIT = 160;
const cache = new Map<string, string>();
let hits = 0;
let misses = 0;

export function thumbKey(bookKey: string, pageIndex: number, theme: ThumbTheme): string {
  return `${bookKey}|${pageIndex}|${theme.bg}|${theme.fg}|${theme.fontSize}`;
}

export function clearThumbCache(): void {
  cache.clear();
  hits = 0;
  misses = 0;
}

export function thumbCacheStats(): { size: number; hits: number; misses: number } {
  return { size: cache.size, hits, misses };
}

/** 把页首文本按缩略图宽度折行（CJK 按字宽，ASCII 约半宽）。 */
function wrapText(text: string, maxUnits: number, maxLines: number): string[] {
  const lines: string[] = [];
  let cur = "";
  let units = 0;
  for (const ch of Array.from(text)) {
    const w = /[\x00-\x7f]/.test(ch) ? 0.55 : 1;
    if (units + w > maxUnits) {
      lines.push(cur);
      cur = "";
      units = 0;
      if (lines.length >= maxLines) return lines;
    }
    cur += ch;
    units += w;
  }
  if (cur && lines.length < maxLines) lines.push(cur);
  return lines;
}

/** 生成（或取缓存）一页缩略图的 dataURL。 */
export function renderPageThumb(
  bookKey: string,
  page: BookPage,
  theme: ThumbTheme = DEFAULT_THUMB_THEME,
): string {
  const key = thumbKey(bookKey, page.index, theme);
  const cached = cache.get(key);
  if (cached) {
    hits++;
    cache.delete(key);
    cache.set(key, cached);
    return cached;
  }
  misses++;

  let canvas: HTMLCanvasElement | null = null;
  try {
    canvas = document.createElement("canvas");
  } catch {
    return "";
  }
  canvas.width = W;
  canvas.height = H;
  const ctx = canvas.getContext("2d");
  if (!ctx) return "";

  // 纸面 + 内容区
  ctx.fillStyle = theme.bg;
  ctx.fillRect(0, 0, W, H);
  ctx.strokeStyle = theme.muted;
  ctx.globalAlpha = 0.35;
  ctx.lineWidth = 1;
  ctx.strokeRect(0.5, 0.5, W - 1, H - 1);
  ctx.globalAlpha = 1;

  const padX = 18;
  const topY = 26;
  const bottomY = H - 22;
  const lineH = 12;

  // 页眉标题
  if (page.heading) {
    ctx.fillStyle = theme.muted;
    ctx.font = "600 8px system-ui, sans-serif";
    const head = page.heading.length > 18 ? page.heading.slice(0, 17) + "…" : page.heading;
    ctx.fillText(head, padX, 16);
  }

  // 字号影响缩略图文字密度（大字号 → 行距更大、每行字更少）
  const scale = Math.max(0.75, Math.min(1.5, theme.fontSize / 16));
  const maxUnits = Math.floor(24 / scale);
  const maxLines = Math.min(18, Math.floor((bottomY - topY - 10) / (lineH * scale)));
  const lines = wrapText(page.text || "", maxUnits, maxLines);

  ctx.fillStyle = theme.fg;
  ctx.globalAlpha = 0.82;
  ctx.font = `${Math.round(8 / Math.sqrt(scale))}px serif`;
  lines.forEach((line, i) => {
    ctx.fillText(line, padX, topY + i * lineH * scale + 7);
  });
  ctx.globalAlpha = 1;

  // 后续行用排版条纹示意密度（停留热力由面板的 CSS 覆盖层呈现，不污染缩略图缓存）
  const density = Math.max(2, Math.min(maxLines, Math.round(page.chars / 16)));
  ctx.fillStyle = theme.muted;
  ctx.globalAlpha = 0.28;
  for (let i = lines.length; i < density; i++) {
    const y = topY + i * lineH * scale + 3;
    if (y > bottomY - 4) break;
    const width = (i === density - 1 ? 0.55 : 0.92) * (W - padX * 2);
    ctx.fillRect(padX, y, width, 3);
  }
  ctx.globalAlpha = 1;

  // 页脚页码
  ctx.fillStyle = theme.muted;
  ctx.font = "8px system-ui, sans-serif";
  ctx.fillText(String(page.index + 1), padX, H - 10);

  const url = canvas.toDataURL("image/png");
  cache.set(key, url);
  if (cache.size > LIMIT) {
    const oldest = cache.keys().next().value;
    if (oldest !== undefined) cache.delete(oldest);
  }
  return url;
}
