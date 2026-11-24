# -*- coding: utf-8 -*-
"""统一视觉体系：字体、间距、圆角 token + ttkbootstrap 语义样式。

设计原则
--------
1. 所有字号 / 字重 / 间距 / 圆角都从这里取，界面代码不散落魔法数字；
2. 控件本体用 ttkbootstrap 的 ``bootstyle``，圆角、hover、禁用态由主题统一接管；
3. 需要自由着色的容器用 tk.Frame，但颜色只从色板取；卡片改用带圆角的 ttk.Frame；
4. 阅读器字体支持「自动 / 系统 / 宋体 / 黑体 / 楷体 / 等宽」，并按正文语言自动选族。

框架选型见 README「UI 框架选型」：ttkbootstrap（MIT）是 tkinter 的样式层，
保留原生 Treeview / Text，与 PyInstaller 单文件打包兼容。

视觉语言另参考 Sun Valley ttk theme（MIT，Fluent/Sun Valley 圆角控件、
分段选择器、浅色层叠卡片与明确的 hover/focus 态），只借鉴设计原则，
不引入其源码或运行时依赖。缩放体系同时管理「点字号」与「像素几何」：
tk scaling 负责前者，px()/SPACE/RADIUS 负责后者，避免只放大文字不放大容器。
"""
from __future__ import annotations

import re
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

try:  # 缺失时仍可运行（退回原生 clam 主题），但正式发布应安装 ttkbootstrap
    import ttkbootstrap as _ttkb
    from ttkbootstrap import Style as _BootstrapStyle
except ImportError:  # pragma: no cover - 仅降级路径
    _ttkb = None
    _BootstrapStyle = None

# ---------------------------------------------------------------------------
# 色板：深石墨导航 + 暖灰工作区 + 纯白卡片 + 靛蓝主操作。
# 相比早期的高饱和蓝，这套更克制、层次更清楚，长时间使用不刺眼。
# ---------------------------------------------------------------------------
BG = "#F7F8FC"
SIDEBAR = "#101827"
SIDEBAR_HOVER = "#1E293B"
SIDEBAR_ACTIVE = "#312E81"
SIDEBAR_LINE = "#25304A"
CARD = "#FFFFFF"
BORDER = "#E7EAF3"
TEXT = "#0F172A"
MUTED = "#64748B"
PRIMARY = "#4F46E5"
PRIMARY_HOVER = "#4338CA"
ACCENT = "#06B6D4"
SUCCESS = "#059669"
WARNING = "#D97706"
DANGER = "#DC2626"
WHITE = "#FFFFFF"
STRIPE = "#FAFBFE"
# 由主色派生的浅底，集中在这里避免页面里散落硬编码色值
SOFT_PRIMARY = "#EEF2FF"
SOFT_PRIMARY_TEXT = "#3730A3"

# ---------------------------------------------------------------------------
# 字体系统：UI 用无衬线，中文优先微软雅黑；阅读器可按书切换字体族
# ---------------------------------------------------------------------------
FONT_UI = "Segoe UI"
FONT_CN = "Microsoft YaHei UI"
FONT_MONO = "Consolas"

FAMILY_CHOICES = ("auto", "ui", "serif", "sans", "kai", "mono")
FONT_STACKS = {
    "auto": "自动（按正文语言）",
    "ui": "系统界面字体",
    "serif": "宋体 / Serif",
    "sans": "黑体 / Sans",
    "kai": "楷体 / Kai",
    "mono": "等宽 / Mono",
}
# 各语义族按优先级探测，跨平台缺字体时自动回落
_FAMILY_CANDIDATES = {
    "ui": (FONT_UI, FONT_CN, "Arial", "Helvetica"),
    "serif": ("SimSun", "Songti SC", "Noto Serif CJK SC", "Georgia", "Times New Roman"),
    "sans": ("Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC",
             "Noto Sans CJK SC", "Segoe UI", "Arial"),
    "kai": ("KaiTi", "STKaiti", "Kaiti SC", "Noto Serif CJK SC", "SimSun"),
    "mono": (FONT_MONO, "Cascadia Mono", "Menlo", "Courier New"),
}
_CJK_RE = re.compile(r"[\u3400-\u9fff\uf900-\ufaff\u3040-\u30ff]")

# 字号 token（px 仅作相对层级，Tk 用 point）
SIZE = {"2xs": 8, "xs": 9, "sm": 10, "md": 11, "lg": 13, "xl": 16, "2xl": 21}
# 间距 token
SPACE = {"xs": 2, "sm": 4, "md": 8, "lg": 12, "xl": 18, "2xl": 24}
# 圆角 token（ttkbootstrap 的单位是像素）
RADIUS = {"sm": 5, "md": 9, "lg": 13, "xl": 18}
WEIGHT = {"regular": "normal", "medium": "normal", "bold": "bold"}

# 几何 token 的基准值。apply_scale() 会从这里重算，而不是在已缩放的值上
# 反复相乘；这样 100% → 150% → 100% 往返后尺寸完全一致。
_SPACE_BASE = dict(SPACE)
_RADIUS_BASE = dict(RADIUS)
_ACTIVE_SCALE = 1.0
_SYSTEM_SCALE: float | None = None

READER_THEMES = {
    "light": {"bg": "#FFFFFF", "fg": "#1E293B", "heading": "#0F172A",
              "muted": "#64748B", "sel": "#E0E7FF", "line": "#E7EAF3",
              "panel": "#FFFFFF", "border": "#E7EAF3"},
    "sepia": {"bg": "#F7F1E3", "fg": "#3F3426", "heading": "#2C2418",
              "muted": "#8A7A62", "sel": "#E6D3A6", "line": "#E4D9BE",
              "panel": "#FBF6EA", "border": "#E4D9BE"},
    "gray": {"bg": "#EEF1F5", "fg": "#253041", "heading": "#111827",
             "muted": "#6B7280", "sel": "#C7D2FE", "line": "#D8DEE8",
             "panel": "#F8FAFC", "border": "#D8DEE8"},
    "green": {"bg": "#E3EFE4", "fg": "#20372A", "heading": "#14291C",
              "muted": "#5B7A64", "sel": "#A7D8B4", "line": "#C8DCCB",
              "panel": "#EEF6EF", "border": "#C8DCCB"},
    "dark": {"bg": "#111827", "fg": "#D6DEE9", "heading": "#F1F5F9",
             "muted": "#94A3B8", "sel": "#1E40AF", "line": "#1F2937",
             "panel": "#0B1220", "border": "#1F2937"},
    "black": {"bg": "#0A0A0A", "fg": "#C8CDD4", "heading": "#F3F4F6",
              "muted": "#7C8492", "sel": "#1D4ED8", "line": "#1F1F1F",
              "panel": "#121212", "border": "#1F1F1F"},
}
# 主题色预设：Koodo 式一键切换阅读背景/文字组合
THEME_PRESETS = {
    "light": ("纯白", "#FFFFFF", "#1E293B"),
    "sepia": ("米黄", "#F7F1E3", "#3F3426"),
    "gray": ("浅灰", "#EEF1F5", "#253041"),
    "green": ("护眼", "#E3EFE4", "#20372A"),
    "dark": ("夜间", "#111827", "#D6DEE9"),
    "black": ("纯黑", "#0A0A0A", "#C8CDD4"),
}


def register_theme(key: str, label: str, palette: dict) -> None:
    """插件注册阅读主题（P3-13）。

    未提供的语义色用 light 补齐，避免主题缺一个键就把界面染成黑块。
    同名 key 视为覆盖升级 —— 方便插件作者改配色后不必换 id。
    """
    if not key or not isinstance(palette, dict):
        raise ValueError("主题 key 与 palette 不能为空")
    base = dict(READER_THEMES["light"])
    for name, value in palette.items():
        if name in base and isinstance(value, str) and value.startswith("#"):
            base[name] = value
    READER_THEMES[key] = base
    THEME_PRESETS[key] = (label or key, base["bg"], base["fg"])


def resolve(mode: str = "light") -> dict:
    """把阅读主题解析成语义色，作为界面层统一的取色入口。

    键名固定，页面与组件只引用语义键，不再散落具体色值：
      app      页面底色
      surface  卡片/面板底色
      text     正文与主要文字
      muted    次要文字
      border   描边与分隔线
      accent   强调色
      heading  标题
      selected 选中态底色
    """
    pal = READER_THEMES.get(mode, READER_THEMES["light"])
    return {
        "app": pal["bg"],
        "surface": pal["panel"],
        "text": pal["fg"],
        "muted": pal["muted"],
        "border": pal["line"],
        "accent": PRIMARY,
        "heading": pal["heading"],
        "selected": pal["sel"],
    }


def readable_fg(bg: str) -> str:
    """在给定背景上返回可读的强调前景色。

    品牌靛蓝 PRIMARY 在浅底上对比度充足（~5:1），但压在深色选中底
    （如 dark 主题的 sel=#1E40AF）上只有 ~1.4:1，几乎看不清。这里按
    WCAG 相对亮度自动切换：深色底用亮靛蓝 #DBEAFE，浅色底沿用 PRIMARY。
    选 #DBEAFE 而非 #C7D2FE 是为了在纯黑主题的深蓝选中底 #1D4ED8 上也
    达到 5.5:1（#C7D2FE 只有 4.49:1，差一点不到 AA）。
    用于目录高亮行、标签页选中态、分段控件等「底色随主题变化」的场景。
    """
    try:
        r, g, b = (int(bg[i:i + 2], 16) for i in (1, 3, 5))

        def _lin(c: int) -> float:
            c = c / 255.0
            return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

        lum = 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)
        return "#DBEAFE" if lum < 0.35 else PRIMARY
    except Exception:  # noqa: BLE001 - 非 #RRGGBB 时退回品牌色
        return PRIMARY


def font(size: int = SIZE["sm"], bold: bool = False, family: str = FONT_UI) -> tuple:
    """统一字体构造：字号默认走 token，避免各处写死数字。"""
    return (family, int(size), "bold" if bold else "normal")


def resolve_family(key: str, sample: str = "") -> str:
    """把语义字体族解析为本机实际存在的字体名。

    ``auto`` 按正文是否含中日韩字符选无衬线中文字体或西文字体。
    """
    if key not in _FAMILY_CANDIDATES:
        key = "sans"
    if key == "auto":
        key = "sans" if _CJK_RE.search(sample or "") else "ui"
    available = set(tkfont.families()) if tkfont.families() else set()
    for name in _FAMILY_CANDIDATES[key]:
        if name in available:
            return name
    return _FAMILY_CANDIDATES[key][-1]


def is_cjk(text: str) -> bool:
    return bool(_CJK_RE.search(text or ""))


# 界面缩放：字体走 tk scaling（点 → 像素），几何走 px()/SPACE/RADIUS。
# 默认 1.0 保持视觉基线；"auto" 使用「窗口创建时」探测到的系统 DPI，
# 而不是 apply_scale 调用时的当前值（后者会被上一次 apply_scale 改写）。
SCALE_MIN = 0.9
SCALE_MAX = 1.5
SCALE_DEFAULT = 1.0


def _read_tk_scaling(root: tk.Tk) -> float:
    try:
        value = float(root.tk.call("tk", "scaling"))
        return value if value > 0 else SCALE_DEFAULT
    except (tk.TclError, ValueError, TypeError):  # pragma: no cover
        return SCALE_DEFAULT


def capture_system_scale(root: tk.Tk) -> float:
    """在主题初始化前记录系统 DPI，供后续 "auto" 使用。

    此前 setup() 把 scaling 重置为 1.0，导致 build_guide 里的「跟随系统 DPI」
    再读当前值永远是 1.0 —— 这是用户看到「自动缩放没生效」的直接原因。
    """
    global _SYSTEM_SCALE
    detected = _read_tk_scaling(root)
    root.kb_system_scale = detected
    _SYSTEM_SCALE = detected
    return detected


def px(value: float) -> int:
    """把设计稿里的逻辑像素换算成当前缩放下的真实像素（最小 1px）。"""
    return max(1, int(round(float(value) * _ACTIVE_SCALE)))


def refresh_scaled_styles(style=None) -> None:
    """缩放变化后同步那些以像素为单位的 ttk 样式项。

    字体不需要在这里改：Tk 的字体以点为单位，tk scaling 已即时影响已有控件。
    """
    if style is None:
        style = getattr(refresh_scaled_styles, "_style", None)
    if style is None:
        return
    configs = (
        ("Treeview", {"rowheight": px(34)}),
        ("Reader.Treeview", {"rowheight": px(34)}),
        ("Treeview.Heading", {"padding": (px(9), px(8))}),
        ("Reader.Treeview.Heading", {"padding": (px(9), px(8))}),
        ("TButton", {"padding": (px(12), px(7)), "borderradius": RADIUS["md"]}),
        ("Primary.TButton", {"padding": (px(14), px(8)), "borderradius": RADIUS["md"]}),
        ("Success.TButton", {"padding": (px(12), px(8)), "borderradius": RADIUS["md"]}),
        ("Danger.TButton", {"padding": (px(10), px(7)), "borderradius": RADIUS["md"]}),
        ("Ghost.TButton", {"padding": (px(8), px(6)), "borderradius": RADIUS["sm"]}),
        ("TEntry", {"padding": (px(10), px(8)), "borderradius": RADIUS["md"]}),
        ("TCombobox", {"padding": (px(9), px(7)), "borderradius": RADIUS["md"]}),
        ("TNotebook.Tab", {"padding": (px(15), px(8)), "borderradius": RADIUS["sm"]}),
        ("Card.TFrame", {"borderradius": RADIUS["lg"]}),
        ("Reader.Card.TFrame", {"borderradius": RADIUS["lg"]}),
        ("Horizontal.TProgressbar", {"thickness": px(7), "borderradius": RADIUS["sm"]}),
    )
    for name, options in configs:
        try:
            style.configure(name, **options)
        except (tk.TclError, ValueError):  # 缺主题元素时跳过
            pass


def apply_scale(root: tk.Tk, value) -> float:
    """设置缩放并让字体与像素几何同步生效，返回实际缩放值。

    value 可为 ``"auto"``（使用窗口创建时探测的系统 DPI）、数字，
    或 None/非法值（回退到 1.0）。本函数可反复调用，几何 token 始终从
    基准值重算，不会累积放大。
    """
    global _ACTIVE_SCALE
    scale = SCALE_DEFAULT
    if isinstance(value, str):
        if value.strip().lower() == "auto":
            detected = getattr(root, "kb_system_scale", None)
            if not detected or detected <= 0:
                detected = _read_tk_scaling(root)
            scale = detected
        else:
            try:
                scale = float(value)
            except ValueError:
                scale = SCALE_DEFAULT
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        scale = float(value)
    scale = max(SCALE_MIN, min(SCALE_MAX, scale))
    try:
        root.tk.call("tk", "scaling", scale)
    except tk.TclError:  # pragma: no cover
        pass
    scale = round(scale, 3)
    _ACTIVE_SCALE = scale
    root.kb_ui_scale = scale
    for name, base in _SPACE_BASE.items():
        SPACE[name] = max(1, int(round(base * scale)))
    for name, base in _RADIUS_BASE.items():
        RADIUS[name] = max(1, int(round(base * scale)))
    style = getattr(root, "kb_style", None)
    if style is not None:
        refresh_scaled_styles._style = style
    refresh_scaled_styles(style)
    return scale


def setup(root: tk.Tk) -> None:
    """在 ttkbootstrap 主题之上注册项目语义样式。"""
    # 必须在任何样式/控件创建前记录系统 DPI；此后再也不强制重置 scaling。
    capture_system_scale(root)
    if _BootstrapStyle is not None:
        # ttkbootstrap 会 monkeypatch tk 原生控件的构造器，把 bg/fg 强制刷成主题色。
        # 侧栏/卡片依赖自定义色板，因此构建界面前关闭这项自动着色；
        # ttk 控件仍由 bootstyle 与下面的语义样式统一接管。
        try:
            from ttkbootstrap.style import Bootstyle
            Bootstyle.update_tk_widget_style = lambda widget: None
        except Exception:  # pragma: no cover
            pass
        style = getattr(root, "style", None)
        if style is None:
            style = _BootstrapStyle(root, theme="litera")
            root.style = style
    else:  # pragma: no cover
        style = ttk.Style(root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

    root.configure(bg=BG)
    root.kb_style = style
    refresh_scaled_styles._style = style

    # ---- 容器与文字 ----
    style.configure("TFrame", background=BG)
    # relief=solid 才能激活 ttkbootstrap 的 Frame.border 元素，圆角才会真正画出来
    style.configure("Card.TFrame", background=CARD, relief="solid",
                    borderwidth=1, bordercolor=BORDER, borderradius=RADIUS["lg"])
    style.configure("TLabel", background=BG, foreground=TEXT,
                    font=font(SIZE["sm"]))
    style.configure("Card.TLabel", background=CARD, foreground=TEXT,
                    font=font(SIZE["sm"]))
    style.configure("Muted.TLabel", background=BG, foreground=MUTED,
                    font=font(SIZE["xs"]))
    style.configure("MutedCard.TLabel", background=CARD, foreground=MUTED,
                    font=font(SIZE["xs"]))
    style.configure("H1.TLabel", background=BG, foreground=TEXT,
                    font=font(SIZE["2xl"], True))
    style.configure("H2.TLabel", background=BG, foreground=TEXT,
                    font=font(SIZE["lg"], True))
    style.configure("CardH.TLabel", background=CARD, foreground=TEXT,
                    font=font(SIZE["md"], True))
    style.configure("Caption.TLabel", background=BG, foreground=MUTED,
                    font=font(SIZE["2xs"]))
    style.configure("Eyebrow.TLabel", background=BG, foreground=PRIMARY,
                    font=font(SIZE["2xs"], True))
    style.configure("Chip.TLabel", background=SOFT_PRIMARY, foreground=SOFT_PRIMARY_TEXT,
                    font=font(SIZE["xs"], True), padding=(px(9), px(3)))
    style.configure("Ok.TLabel", background="#D1FAE5", foreground=SUCCESS,
                    font=font(SIZE["xs"], True), padding=(px(9), px(3)))
    style.configure("Warn.TLabel", background="#FEF3C7", foreground=WARNING,
                    font=font(SIZE["xs"], True), padding=(px(9), px(3)))
    style.configure("Bad.TLabel", background="#FEE2E2", foreground=DANGER,
                    font=font(SIZE["xs"], True), padding=(px(9), px(3)))

    # ---- 按钮：更圆润的触控区域与明确的主次层级 ----
    style.configure("TButton", font=font(SIZE["sm"]), padding=(px(12), px(7)),
                    background=CARD, foreground=TEXT, borderwidth=1,
                    relief="flat", borderradius=RADIUS["md"])
    style.map("TButton", background=[("active", "#F1F5F9"), ("disabled", "#F1F5F9")],
              foreground=[("disabled", "#94A3B8")])
    style.configure("Primary.TButton", font=font(SIZE["sm"], True),
                    padding=(px(14), px(8)),
                    background=PRIMARY, foreground=WHITE, borderwidth=0,
                    relief="flat", borderradius=RADIUS["md"])
    style.map("Primary.TButton", background=[("active", PRIMARY_HOVER),
                                             ("disabled", "#93C5FD")])
    style.configure("Success.TButton", font=font(SIZE["sm"], True),
                    padding=(px(12), px(8)),
                    background=SUCCESS, foreground=WHITE, borderwidth=0,
                    borderradius=RADIUS["md"])
    style.configure("Danger.TButton", font=font(SIZE["sm"]), padding=(px(10), px(7)),
                    background="#FEE2E2", foreground=DANGER, borderwidth=0,
                    borderradius=RADIUS["md"])
    style.configure("Ghost.TButton", font=font(SIZE["sm"]), padding=(px(8), px(6)),
                    background=BG, foreground=MUTED, borderwidth=0,
                    borderradius=RADIUS["sm"])
    style.map("Ghost.TButton", background=[("active", "#E5E9F0")])

    # ---- 输入 ----
    style.configure("TEntry", padding=(px(10), px(8)), relief="flat",
                    fieldbackground=WHITE,
                    foreground=TEXT, borderwidth=1, borderradius=RADIUS["md"])
    style.configure("TCombobox", padding=(px(9), px(7)), fieldbackground=WHITE,
                    background=WHITE, foreground=TEXT, borderwidth=1,
                    borderradius=RADIUS["md"])
    style.configure("TCheckbutton", background=CARD, foreground=TEXT,
                    font=font(SIZE["sm"]))
    style.configure("TRadiobutton", background=CARD, foreground=TEXT,
                    font=font(SIZE["sm"]))
    style.configure("Vertical.TScale", background=CARD, troughcolor=BORDER)
    style.configure("Horizontal.TScale", background=CARD, troughcolor=BORDER)

    # ---- 表格 / 滚动条：更舒展的行高与柔和斑马纹 ----
    style.configure("Treeview", background=WHITE, fieldbackground=WHITE, foreground=TEXT,
                    rowheight=px(34), borderwidth=0, font=font(SIZE["sm"]))
    style.configure("Treeview.Heading", background="#F8FAFC", foreground=MUTED,
                    font=font(SIZE["xs"], True), borderwidth=0,
                    padding=(px(9), px(8)))
    style.map("Treeview", background=[("selected", SOFT_PRIMARY)],
              foreground=[("selected", SOFT_PRIMARY_TEXT)])
    style.configure("Vertical.TScrollbar", background="#DDE3EC", troughcolor=BG,
                    borderwidth=0, arrowcolor=MUTED, borderradius=RADIUS["sm"])
    style.configure("Horizontal.TScrollbar", background="#DDE3EC", troughcolor=BG,
                    borderwidth=0, arrowcolor=MUTED, borderradius=RADIUS["sm"])

    # ---- 标签页 / 进度 ----
    style.configure("TNotebook", background=BG, borderwidth=0)
    style.configure("TNotebook.Tab", background="#E8ECF3", foreground=MUTED,
                    padding=(px(15), px(8)), font=font(SIZE["sm"]), borderwidth=0,
                    borderradius=RADIUS["sm"])
    style.map("TNotebook.Tab", background=[("selected", CARD)],
              foreground=[("selected", PRIMARY)])
    style.configure("Horizontal.TProgressbar", background=PRIMARY,
                    troughcolor="#E5E9F0",
                    borderwidth=0, thickness=px(7), borderradius=RADIUS["sm"])
    style.configure("Stripe.Horizontal.TProgressbar", background="#60A5FA",
                    troughcolor="#E5E9F0", borderwidth=0, thickness=px(7),
                    borderradius=RADIUS["sm"])

    # ---- 键盘焦点可见：ttk 控件聚焦时描边/浅色边切主色 ----
    for name in ("TButton", "TEntry", "TCombobox", "Treeview", "TNotebook"):
        try:
            style.map(name, bordercolor=[("focus", PRIMARY)],
                      lightcolor=[("focus", PRIMARY)],
                      darkcolor=[("focus", PRIMARY)])
        except tk.TclError:  # 某些主题缺少这些元素时忽略
            pass


def card(parent, style: str = "Card.TFrame", **kw) -> tk.Frame:
    """统一的圆角卡片容器。

    用 ttk.Frame 让主题接管 1px 描边与圆角；tkinter 的 tk.Frame 不支持圆角。
    调用方仍可用 grid_propagate / configure(width=...) 等常规几何方法。
    ``style`` 允许阅读器使用独立的 Reader.Card.TFrame（跟随夜间主题）。
    """
    w = ttk.Frame(parent, style=style, **kw)
    # ttkbootstrap 会在构造时把 style 参数覆盖回默认的 "TFrame"，导致
    # Reader.Card.TFrame 这类专用样式完全不生效（实测 cget("style") == "TFrame"）。
    # 创建后显式改回，夜间主题的卡片底色/描边才真正落到控件上。
    try:
        w.configure(style=style)
    except Exception:  # noqa: BLE001 - 降级主题缺少该样式时保持默认
        pass
    return w


def ensure_reader_styles(style) -> None:
    """为阅读器克隆一套独立 style：切换夜间主题时不影响其他浅色页面。

    ttkbootstrap 的 Treeview/Card 样式是全局的，直接改会波及书库、导出等页；
    这里复制 layout 后注册 Reader.* 前缀，供阅读器专用控件引用。
    """
    pairs = (
        ("Treeview", "Reader.Treeview"),
        ("Treeview.Heading", "Reader.Treeview.Heading"),
        ("Card.TFrame", "Reader.Card.TFrame"),
        ("TNotebook", "Reader.TNotebook"),
        ("TNotebook.Tab", "Reader.TNotebook.Tab"),
    )
    for src, dst in pairs:
        try:
            layout = style.layout(src)
            if layout:
                style.layout(dst, layout)
        except Exception:  # noqa: BLE001 - 缺主题元素时退回全局样式
            pass


def mix(color: str, other: str, ratio: float) -> str:
    """把两个 #RRGGBB 按 ratio 混合，用于生成表格斑马纹与标签页底色。"""
    try:
        a = tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))
        b = tuple(int(other[i:i + 2], 16) for i in (1, 3, 5))
        return "#%02X%02X%02X" % tuple(int(x * (1 - ratio) + y * ratio)
                                       for x, y in zip(a, b))
    except Exception:  # noqa: BLE001
        return color


def divider(parent, color: str = BORDER) -> tk.Frame:
    return tk.Frame(parent, bg=color, height=1, bd=0)


def button(parent, text: str, command=None, bootstyle: str = "secondary", **kw):
    """优先使用 ttkbootstrap 的语义按钮；未安装库时退化为自定义 ttk 按钮。"""
    if _ttkb is not None:
        return _ttkb.Button(parent, text=text, command=command,
                            bootstyle=bootstyle, **kw)
    mapping = {"primary": "Primary.TButton", "success": "Success.TButton",
               "danger": "Danger.TButton"}
    return ttk.Button(parent, text=text, command=command,
                      style=mapping.get(bootstyle, "TButton"), **kw)


def empty(parent, title: str, hint: str = "", action: str = "", command=None,
          glyph: str = "◇", **kw) -> tk.Frame:
    """统一的空状态：图形符号 + 标题 + 说明 + 可选动作。"""
    box = tk.Frame(parent, bg=CARD, **kw)
    inner = tk.Frame(box, bg=CARD)
    inner.place(relx=0.5, rely=0.5, anchor="center")
    tk.Label(inner, text=glyph, bg=CARD, fg="#CBD5E1",
             font=font(SIZE["2xl"])).pack(pady=(0, SPACE["sm"]))
    tk.Label(inner, text=title, bg=CARD, fg=TEXT,
             font=font(SIZE["lg"], True)).pack()
    if hint:
        tk.Label(inner, text=hint, bg=CARD, fg=MUTED,
                 font=font(SIZE["xs"]), wraplength=px(320),
                 justify="center").pack(pady=(SPACE["md"], 0))
    if action and command:
        button(inner, action, command, bootstyle="primary outline").pack(
            pady=(SPACE["lg"], 0))
    return box


class Busy:
    """局部加载遮罩：不阻塞主线程，覆盖在容器中央。"""

    def __init__(self, parent, text: str = "正在加载…") -> None:
        self.parent = parent
        self.frame = tk.Frame(parent, bg=CARD, highlightbackground=BORDER,
                              highlightthickness=1, bd=0)
        inner = tk.Frame(self.frame, bg=CARD)
        inner.pack(padx=22, pady=18)
        self.label = tk.Label(inner, text=text, bg=CARD, fg=MUTED,
                              font=font(SIZE["sm"]))
        self.label.pack(pady=(0, SPACE["md"]))
        self.bar = ttk.Progressbar(inner, mode="indeterminate", length=px(170),
                                   style="Stripe.Horizontal.TProgressbar")
        self.bar.pack()
        self._shown = False

    def show(self, text: str | None = None) -> None:
        if text:
            self.label.configure(text=text)
        try:
            self.frame.place(relx=0.5, rely=0.5, anchor="center")
            self.bar.start(12)
            self.frame.lift()
            self._shown = True
        except tk.TclError:
            pass

    def hide(self) -> None:
        if not self._shown:
            return
        try:
            self.bar.stop()
            self.frame.place_forget()
        except tk.TclError:
            pass
        self._shown = False

    def set_text(self, text: str) -> None:
        try:
            self.label.configure(text=text)
        except tk.TclError:
            pass
