// 阅读器显示配置：阅读模式 / 字号 / 行高 / 字色 / 背景色 / 字体 / 段距 / 对齐。
// 持久化用 localStorage（与 kb-smtp 一致），改动即时回传给 foliate：
//   - flow / max-column-count → renderer.setAttribute（分页 / 滚动 / 双页）
//   - 正文字体 / 颜色 / 间距 → renderer.setStyles([before, style]) 后置样式
// 所有格式（EPUB/TXT/PDF/MOBI/FB2）共用同一套，保证视觉一致。

import type { HighlightPaletteEntry, HighlightStyle } from "./types";

export type ReadMode = "page" | "scroll" | "dual";
export type ReaderThemeId = "paper" | "sepia" | "night" | "green" | "gray" | "custom";

export type ReaderPrefs = {
  mode: ReadMode;
  theme: ReaderThemeId;
  fontSize: number;   // px
  lineHeight: number; // 倍
  paragraphGap: number; // em
  fontFamily: string;
  align: "left" | "justify";
  // custom 主题下的自定义色；选预设主题时被忽略但保留以便切回
  textColor: string;
  bgColor: string;
  /** 划词高亮的绘制器（对应 foliate Overlayer 的静态方法名） */
  highlightStyle: HighlightStyle;
  /** 划词高亮的颜色：存色板 id，渲染时按当前主题取 light/dark 那一档 */
  highlightColor: string;
};

/** 高亮绘制器可选项。名字必须与 foliate Overlayer 的静态方法一致。 */
export const HIGHLIGHT_STYLES: { id: HighlightStyle; label: string }[] = [
  { id: "highlight", label: "填充" },
  { id: "underline", label: "下划线" },
  { id: "squiggly", label: "波浪线" },
  { id: "strikethrough", label: "删除线" },
  { id: "outline", label: "描边" },
];

/**
 * 高亮色板。同一色两档十六进制：
 * - light：浅色主题用。饱和且亮（白底上一条淡黄几乎看不见）。
 * - dark：深色主题用。亮度足够（深底上太暗的颜色糊进背景）。
 * 落库存 light 值；渲染时用 resolveHighlightColor 按主题换算，
 * 这样老标注在切到夜间主题时也不会变成一坨看不清的颜色。
 */
export const HIGHLIGHT_PALETTE: HighlightPaletteEntry[] = [
  { id: "yellow", label: "黄", light: "#fde047", dark: "#a16207" },
  { id: "green", label: "绿", light: "#86efac", dark: "#15803d" },
  { id: "blue", label: "蓝", light: "#93c5fd", dark: "#1d4ed8" },
  { id: "pink", label: "粉", light: "#f9a8d4", dark: "#be185d" },
  { id: "orange", label: "橙", light: "#fdba74", dark: "#c2410c" },
  { id: "purple", label: "紫", light: "#c4b5fd", dark: "#6d28d9" },
];

/**
 * WCAG 相对亮度：sRGB → 线性 → 加权。
 * 用它判断「当前背景是深是浅」，而不是按主题 id 硬判 ——
 * custom 主题的底色完全由用户自选，可能是深色。
 */
export function relLuminance(hex: string): number {
  const h = (hex || "").trim().replace(/^#/, "");
  if (!h) return 1;
  const full = h.length === 3 ? h.split("").map((c) => c + c).join("") : h;
  if (full.length < 6) return 1;
  const lin = (c: number) =>
    c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  const [r, g, b] = [0, 2, 4].map((i) => lin(parseInt(full.slice(i, i + 2), 16) / 255));
  if ([r, g, b].some((v) => Number.isNaN(v))) return 1;
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/**
 * 当前背景是否偏深。决定高亮取色板的哪一档，以及不透明度。
 * 判据用「实际生效的背景色亮度」而不是主题 id：
 * 预设主题里只有夜间是深底，但 custom 的底色由用户自选，
 * 按主题 id 判断会在「用户选了深色底」时用错档 —— 深底配亮色块，
 * 正文压在块上几乎看不清（对比度 1.07~1.93）。
 */
export function isDarkTheme(theme: ReaderThemeId, bgColor?: string): boolean {
  if (theme === "custom") {
    return relLuminance(bgColor || "") < 0.5;
  }
  return theme === "night";
}

/**
 * 把落库的高亮色换算成当前主题该用的**十六进制色值**。
 *
 * 落库存的是色板 id（如 "yellow"）—— 这样设置面板换主题时，
 * 同一条标注能自动切到对应档位，而不用改历史数据。
 * 但也兼容直接存十六进制的老数据/用户自选色。
 *
 * ⚠️ 这里必须按 id 查，不能只按 hex 查：色板 id 是 "yellow" 这种单词，
 * 既不等于 light 也不等于 dark 的十六进制值，早先只按 hex 查会漏掉，
 * 结果把 id 原样丢给 Overlayer —— 画出来的是 CSS 关键字色
 * （"yellow" 是纯黄 #ffff00，"green" 是 #008000），
 * 与色板精心挑的柔和色完全不同，夜间主题更是完全没生效。
 */
export function resolveHighlightColor(
  stored: string | undefined,
  theme: ReaderThemeId,
  bgColor?: string,
): string {
  const s = (stored || "").trim().toLowerCase();
  if (!s) return "";
  // 1) 按色板 id 查（落库的正常形态）
  const byId = HIGHLIGHT_PALETTE.find((p) => p.id.toLowerCase() === s);
  if (byId) return pickHighlightShade(byId, theme, bgColor);
  // 2) 按十六进制查（老数据：曾经直接存 light/dark 那一档）
  const byHex = HIGHLIGHT_PALETTE.find(
    (p) => p.light.toLowerCase() === s || p.dark.toLowerCase() === s,
  );
  if (byHex) return pickHighlightShade(byHex, theme, bgColor);
  // 3) 用户自选色 / 认不出来的值：原样返回（前提是它本身是合法颜色）
  return s;
}

/**
 * 取色板条目的哪一档。
 *
 * 深底（夜间）用 dark 档 —— 深底上浅色块太刺眼且会盖住浅色正文。
 * 浅底也用 dark 档 + 半透明 —— **亮色档在白纸上分不开**：
 * 亮黄 `#fde047` 半透明压在纸白 `#fbfaf7` 上，可辨识度只有 1.11:1，
 * 肉眼几乎看不出高亮在哪（而文字对比度 11.8 是够的 —— 也就是说
 * 「看得清字、看不见高亮」）。改用 dark 档配 0.40 不透明度后，
 * 可辨识度升到 1.73~2.02，文字对比度仍有 7.35~8.60。
 *
 * 参数保留是为了将来若要按主题细分档位时不用改调用方。
 */
// eslint-disable-next-line @typescript-eslint/no-unused-vars
function pickHighlightShade(
  entry: HighlightPaletteEntry,
  _theme: ReaderThemeId,
  _bgColor?: string,
): string {
  return entry.dark;
}

/** 取色板条目的显示色（给设置面板的色块用）。 */
export function paletteSwatch(
  id: string,
  theme: ReaderThemeId,
  bgColor?: string,
): string {
  const entry = HIGHLIGHT_PALETTE.find((p) => p.id === id);
  if (!entry) return "";
  // 与实际渲染取同一档，否则面板上的色块与正文里的高亮不是一个颜色
  return pickHighlightShade(entry, theme, bgColor);
}

export const DEFAULT_PREFS: ReaderPrefs = {
  mode: "page",
  theme: "paper",
  fontSize: 17,
  lineHeight: 1.75,
  paragraphGap: 0.6,
  fontFamily: "serif",
  align: "justify",
  textColor: "#1f2430",
  bgColor: "#fbfaf7",
  highlightStyle: "highlight",
  highlightColor: "yellow",
};

// 预设主题：背景 / 正文 / 弱化（作者、注释）/ 链接。切主题只改这三个色，
// 字号行高字体等独立参数继续生效。
export const READER_THEMES: Record<
  Exclude<ReaderThemeId, "custom">,
  { label: string; bg: string; text: string; soft: string; link: string }
> = {
  paper: { label: "纸张", bg: "#fbfaf7", text: "#1f2430", soft: "#6b7280", link: "#4f46e5" },
  sepia: { label: "旧书", bg: "#f3e9d2", text: "#4b3b25", soft: "#8b7355", link: "#8a5a2b" },
  night: { label: "夜间", bg: "#151821", text: "#d6d9e0", soft: "#8b93a7", link: "#93c5fd" },
  green: { label: "护眼", bg: "#e3efe4", text: "#24382a", soft: "#5b7a63", link: "#2f6f8f" },
  gray:  { label: "灰底", bg: "#eceff1", text: "#263238", soft: "#607d8b", link: "#1565c0" },
};

const STORAGE_KEY = "kb-reader-prefs";

const FONT_STACKS: Record<string, string> = {
  serif: 'Georgia, "Noto Serif SC", "Songti SC", "SimSun", serif',
  sans: '"Noto Sans SC", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif',
  mono: '"SFMono-Regular", Consolas, "Liberation Mono", monospace',
};

const clamp = (n: number, lo: number, hi: number) =>
  Math.min(hi, Math.max(lo, Number.isFinite(n) ? n : lo));

export function loadPrefs(): ReaderPrefs {
  let raw: Partial<ReaderPrefs> = {};
  try {
    raw = JSON.parse(localStorage.getItem(STORAGE_KEY) || "{}") as Partial<ReaderPrefs>;
  } catch {
    raw = {};
  }
  const theme = (raw.theme && (raw.theme in READER_THEMES || raw.theme === "custom")
    ? raw.theme
    : DEFAULT_PREFS.theme) as ReaderThemeId;
  // 样式与色板要校验：老版本 localStorage 里没有这两个字段，
  // 存了脏值也不能让渲染层拿到不存在的绘制器名。
  const style = raw.highlightStyle;
  const safeStyle: HighlightStyle = HIGHLIGHT_STYLES.some((s) => s.id === style)
    ? (style as HighlightStyle)
    : DEFAULT_PREFS.highlightStyle;
  const color = raw.highlightColor;
  const safeColor =
    typeof color === "string" &&
    (HIGHLIGHT_PALETTE.some((p) => p.id === color) || /^#[0-9a-f]{3,8}$/i.test(color))
      ? color
      : DEFAULT_PREFS.highlightColor;
  return {
    mode: raw.mode === "scroll" || raw.mode === "dual" ? raw.mode : DEFAULT_PREFS.mode,
    theme,
    fontSize: clamp(Number(raw.fontSize ?? DEFAULT_PREFS.fontSize), 12, 34),
    lineHeight: clamp(Number(raw.lineHeight ?? DEFAULT_PREFS.lineHeight), 1.2, 2.6),
    paragraphGap: clamp(Number(raw.paragraphGap ?? DEFAULT_PREFS.paragraphGap), 0, 2.5),
    fontFamily: raw.fontFamily && raw.fontFamily in FONT_STACKS ? raw.fontFamily : DEFAULT_PREFS.fontFamily,
    align: raw.align === "left" || raw.align === "justify" ? raw.align : DEFAULT_PREFS.align,
    textColor: typeof raw.textColor === "string" ? raw.textColor : DEFAULT_PREFS.textColor,
    bgColor: typeof raw.bgColor === "string" ? raw.bgColor : DEFAULT_PREFS.bgColor,
    highlightStyle: safeStyle,
    highlightColor: safeColor,
  };
}

export function savePrefs(p: ReaderPrefs): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(p));
  } catch {
    /* 隐私模式下写不进去也不影响阅读 */
  }
}

/** 当前生效的配色（custom 用用户自定义色，其余取预设）。 */
export function resolvedColors(p: ReaderPrefs) {
  if (p.theme === "custom") {
    return { bg: p.bgColor, text: p.textColor, soft: p.textColor, link: "#4f46e5" };
  }
  return READER_THEMES[p.theme];
}

/** 生成注入正文 iframe 的后置样式表。setStyles([before, style]) 的第二段。 */
export function buildStyle(p: ReaderPrefs): string {
  const c = resolvedColors(p);
  const font = FONT_STACKS[p.fontFamily] || FONT_STACKS.serif;
  return `
    /* 阅读配置（由 Kindle Bridge 注入，优先级高于书内 CSS） */
    html {
      -webkit-hyphens: auto; hyphens: auto;
      /* foliate paginator 读这两个变量给整页背景/文字着色 */
      --theme-bg-color: ${c.bg};
      --theme-fg-color: ${c.text};
    }
    body {
      font-family: ${font} !important;
      font-size: ${p.fontSize}px !important;
      line-height: ${p.lineHeight} !important;
      color: ${c.text} !important;
      background: ${c.bg} !important;
      text-align: ${p.align} !important;
      padding-left: 6px !important; padding-right: 6px !important;
    }
    p, li, blockquote {
      line-height: ${p.lineHeight} !important;
      margin: 0 0 ${p.paragraphGap}em !important;
    }
    /* 标题层级：居中、上留白大于下留白，避免标题与正文黏在一起 */
    h1, h2, h3, h4, h5, h6 {
      font-family: ${font}; line-height: 1.4; font-weight: 700;
      color: ${c.text} !important; text-align: center; break-after: avoid;
      page-break-after: avoid;
    }
    h1 { font-size: 1.7em !important; margin: 1.6em 0 1.2em !important; }
    h2 { font-size: 1.35em !important; margin: 1.5em 0 1em !important; }
    h3 { font-size: 1.15em !important; margin: 1.2em 0 0.6em !important; }
    h4, h5, h6 { font-size: 1.05em !important; margin: 1em 0 0.5em !important; }
    /* 中文章节首段：首行缩进两字；诗歌/列表/引用不缩进 */
    p { text-indent: ${p.align === "justify" ? "2em" : "0"} !important; }
    li p, blockquote p, .poem p, .author, .subtitle, .caption, figcaption,
    .footnote, .note, p[class*="title"], p[class*="author"] { text-indent: 0 !important; }
    blockquote {
      margin-left: 1.5em !important; margin-right: 1.5em !important;
      padding-left: 0.8em; border-left: 3px solid ${c.soft};
      color: ${c.soft} !important; font-style: italic;
    }
    ul, ol { margin: 0 0 ${p.paragraphGap}em 1.6em !important; padding-left: 1em; }
    li { margin-bottom: 0.25em !important; }
    hr { border: 0; border-top: 1px solid ${c.soft}; opacity: 0.4;
         margin: 1.6em auto; width: 60%; }
    img, svg, video { max-width: 100%; height: auto; display: block;
                      margin: 1em auto; break-inside: avoid; }
    pre, code { font-family: ${FONT_STACKS.mono}; font-size: 0.9em;
                white-space: pre-wrap; word-break: break-word; }
    /* 诗词合集结构化产物：卷标题 / 诗题 / 作者 / 每首之间的分隔 */
    .poem { margin-bottom: 1.6em !important; break-inside: avoid; }
    .poem p { margin: 0 !important; text-indent: 0 !important; }
    .poem .author, .author { color: ${c.soft} !important; font-size: 0.92em;
                             margin-bottom: 0.6em !important; text-align: center; }
    .volume-title { border-bottom: 1px solid ${c.soft}; padding-bottom: 0.4em; }
    a:link, a:visited { color: ${c.link} !important; }
  `;
}

/** 模式 → foliate renderer 属性。返回需要 setAttribute 的键值对。 */
export function modeAttributes(p: ReaderPrefs): Record<string, string> {
  if (p.mode === "scroll") return { flow: "scrolled" };
  return { flow: "paginated", "max-column-count": p.mode === "dual" ? "2" : "1" };
}
