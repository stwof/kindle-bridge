// 阅读设置面板：阅读模式 / 主题 / 字号 / 行高 / 段距 / 字体 / 对齐 / 自定义色。
// 参数改动即时套用（经 patch → apply），并持久化到 localStorage。
import { useState } from "react";
import {
  HIGHLIGHT_PALETTE,
  HIGHLIGHT_STYLES,
  READER_THEMES,
  paletteSwatch,
  type ReaderPrefs,
  type ReaderThemeId,
} from "./readerPrefs";

type Props = {
  prefs: ReaderPrefs;
  patch: (p: Partial<ReaderPrefs>) => void;
  reset: () => void;
};

const MODES: { id: ReaderPrefs["mode"]; label: string; hint: string }[] = [
  { id: "page", label: "分页", hint: "单页翻页" },
  { id: "scroll", label: "滚动", hint: "连续滚动" },
  { id: "dual", label: "双页", hint: "并排两栏" },
];

const FONTS: { id: string; label: string }[] = [
  { id: "serif", label: "宋体" },
  { id: "sans", label: "黑体" },
  { id: "mono", label: "等宽" },
];

export default function ReaderSettings({ prefs, patch, reset }: Props) {
  const [open, setOpen] = useState(false);
  const [customOpen, setCustomOpen] = useState(prefs.theme === "custom");

  const pickTheme = (id: ReaderThemeId) => {
    patch({ theme: id });
    setCustomOpen(id === "custom");
  };

  return (
    <div className="reader-settings">
      <button
        className="toc-header settings-header"
        onClick={() => setOpen(!open)}
      >
        <span>{open ? "▾" : "▸"} 阅读设置</span>
        <span className="toc-count">
          {MODES.find((m) => m.id === prefs.mode)?.label} · {prefs.fontSize}px
        </span>
      </button>
      {open && (
        <div className="settings-body">
          <div className="settings-row">
            <span className="settings-label">阅读模式</span>
            <div className="seg">
              {MODES.map((m) => (
                <button
                  key={m.id}
                  className={prefs.mode === m.id ? "on" : ""}
                  onClick={() => patch({ mode: m.id })}
                  title={m.hint}
                >
                  {m.label}
                </button>
              ))}
            </div>
          </div>

          <div className="settings-row">
            <span className="settings-label">主题</span>
            <div className="theme-swatches">
              {(Object.keys(READER_THEMES) as Exclude<ReaderThemeId, "custom">[]).map(
                (id) => (
                  <button
                    key={id}
                    className={`swatch${prefs.theme === id ? " on" : ""}`}
                    style={{ background: READER_THEMES[id].bg, color: READER_THEMES[id].text }}
                    onClick={() => pickTheme(id)}
                    title={READER_THEMES[id].label}
                  >
                    A
                  </button>
                ),
              )}
              <button
                className={`swatch custom${prefs.theme === "custom" ? " on" : ""}`}
                onClick={() => pickTheme("custom")}
                title="自定义颜色"
              >
                +
              </button>
            </div>
          </div>

          <div className="settings-row">
            <span className="settings-label">字号</span>
            <input
              type="range" min={12} max={34} step={1}
              value={prefs.fontSize}
              onChange={(e) => patch({ fontSize: Number(e.target.value) })}
            />
            <span className="settings-val">{prefs.fontSize}px</span>
          </div>

          <div className="settings-row">
            <span className="settings-label">行高</span>
            <input
              type="range" min={1.2} max={2.6} step={0.05}
              value={prefs.lineHeight}
              onChange={(e) => patch({ lineHeight: Number(e.target.value) })}
            />
            <span className="settings-val">{prefs.lineHeight.toFixed(2)}</span>
          </div>

          <div className="settings-row">
            <span className="settings-label">段距</span>
            <input
              type="range" min={0} max={2.5} step={0.1}
              value={prefs.paragraphGap}
              onChange={(e) => patch({ paragraphGap: Number(e.target.value) })}
            />
            <span className="settings-val">{prefs.paragraphGap.toFixed(1)}em</span>
          </div>

          <div className="settings-row">
            <span className="settings-label">字体</span>
            <div className="seg">
              {FONTS.map((f) => (
                <button
                  key={f.id}
                  className={prefs.fontFamily === f.id ? "on" : ""}
                  onClick={() => patch({ fontFamily: f.id })}
                >
                  {f.label}
                </button>
              ))}
            </div>
          </div>

          <div className="settings-row">
            <span className="settings-label">对齐</span>
            <div className="seg">
              <button
                className={prefs.align === "justify" ? "on" : ""}
                onClick={() => patch({ align: "justify" })}
              >
                两端
              </button>
              <button
                className={prefs.align === "left" ? "on" : ""}
                onClick={() => patch({ align: "left" })}
              >
                左对齐
              </button>
            </div>
          </div>

          {customOpen && (
            <div className="settings-custom">
              <label>
                正文
                <input
                  type="color" value={prefs.textColor}
                  onChange={(e) => patch({ textColor: e.target.value, theme: "custom" })}
                />
              </label>
              <label>
                背景
                <input
                  type="color" value={prefs.bgColor}
                  onChange={(e) => patch({ bgColor: e.target.value, theme: "custom" })}
                />
              </label>
            </div>
          )}

          <div className="settings-row">
            <span className="settings-label">划词样式</span>
            <div className="seg">
              {HIGHLIGHT_STYLES.map((s) => (
                <button
                  key={s.id}
                  className={prefs.highlightStyle === s.id ? "on" : ""}
                  onClick={() => patch({ highlightStyle: s.id })}
                  title={s.label}
                >
                  {s.label}
                </button>
              ))}
            </div>
          </div>

          <div className="settings-row">
            <span className="settings-label">划词颜色</span>
            <div className="hl-swatches">
              {HIGHLIGHT_PALETTE.map((c) => {
                const sw = paletteSwatch(c.id, prefs.theme, prefs.bgColor);
                return (
                  <button
                    key={c.id}
                    className={prefs.highlightColor === c.id ? "swatch on" : "swatch"}
                    style={{ background: sw.hex, opacity: sw.alpha }}
                    onClick={() => patch({ highlightColor: c.id })}
                    title={c.label}
                    aria-label={`划词颜色 ${c.label}`}
                  >
                    {prefs.highlightColor === c.id ? "✓" : ""}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="settings-foot">
            <button className="reset" onClick={reset}>恢复默认</button>
            <span className="muted">设置自动保存</span>
          </div>
        </div>
      )}
    </div>
  );
}
