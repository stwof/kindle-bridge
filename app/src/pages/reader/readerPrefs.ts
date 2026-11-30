// 阅读器显示配置：阅读模式 / 字号 / 行高 / 字色 / 背景色 / 字体 / 段距 / 对齐。
// 持久化用 localStorage（与 kb-smtp 一致），改动即时回传给 foliate：
//   - flow / max-column-count → renderer.setAttribute（分页 / 滚动 / 双页）
//   - 正文字体 / 颜色 / 间距 → renderer.setStyles([before, style]) 后置样式
// 所有格式（EPUB/TXT/PDF/MOBI/FB2）共用同一套，保证视觉一致。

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
};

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
