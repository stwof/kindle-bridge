// 阅读页组装层：状态都在这里，逻辑在 reader/ 下的 hooks 里。
import { useEffect, useRef, useState } from "react";
import type { BookMeta } from "../lib/core";
import { useDict } from "./reader/useDict";
import { useMarks, type MarksTab } from "./reader/useMarks";
import { usePageTurn } from "./reader/usePageTurn";
import { useReaderRuntime } from "./reader/useReaderRuntime";
import { useSearch } from "./reader/useSearch";
import { useToc, type TocItem } from "./reader/useToc";
import { useReaderPrefs } from "./reader/useReaderPrefs";
import { useReaderViewport } from "./reader/useReaderViewport";
import { useHighlights } from "./reader/useHighlights";
import ReaderSettings from "./reader/ReaderSettings";
import type { Runtime } from "./reader/types";
import { DictCard } from "./reader/DictCard";
import SearchPanel from "./reader/SearchPanel";
import SelectionToolbar from "./reader/SelectionToolbar";
import { useSelectionToolbar } from "./reader/useSelectionToolbar";
import UnifiedMarks from "./reader/UnifiedMarks";
import { useFootnotes } from "./reader/useFootnotes";
import FootnoteOverlay from "./reader/FootnoteOverlay";
import { useImageZoom } from "./reader/useImageZoom";
import ImageZoomOverlay from "./reader/ImageZoomOverlay";
import { useReadHistory } from "./reader/useReadHistory";
import HistoryPanel from "./reader/HistoryPanel";
import { useReadingStats } from "./reader/useReadingStats";
import { useBookMap } from "./reader/useBookMap";
import BookMapPanel from "./reader/BookMapPanel";

type BookRef = { key: string; title: string };

function TocTree({
  items,
  level = 0,
  currentHref,
  collapsed,
  onToggle,
  onJump,
}: {
  items: TocItem[];
  level?: number;
  currentHref: string;
  collapsed: Set<string>;
  onToggle: (href: string) => void;
  onJump: (href: string) => void;
}) {
  return (
    <ul className={`toc-tree level-${level}`}>
      {items.map((it, i) => {
        const hasKids = !!(it.subitems && it.subitems.length);
        const isCollapsed = collapsed.has(it.href);
        const isCurrent = !!it.href && it.href === currentHref;
        return (
          <li key={`${it.href || "toc"}-${i}`}>
            <div className={`toc-row${isCurrent ? " current" : ""}`}>
              {hasKids && (
                <button
                  className="toc-fold"
                  onClick={() => onToggle(it.href)}
                  title={isCollapsed ? "展开" : "折叠"}
                >
                  {isCollapsed ? "▸" : "▾"}
                </button>
              )}
              <button
                className="toc-jump"
                onClick={() => onJump(it.href)}
                title={it.label}
              >
                {it.label}
              </button>
            </div>
            {hasKids && !isCollapsed && (
              <TocTree
                items={it.subitems!}
                level={level + 1}
                currentHref={currentHref}
                collapsed={collapsed}
                onToggle={onToggle}
                onJump={onJump}
              />
            )}
          </li>
        );
      })}
    </ul>
  );
}

export default function Reader({ book }: { book: BookRef }) {
  const hostRef = useRef<HTMLDivElement>(null);
  const viewRef = useRef<any>(null);
  const [status, setStatus] = useState("准备中…");
  const [error, setError] = useState("");
  const [meta, setMeta] = useState<BookMeta | null>(null);
  const [rt, setRt] = useState<Runtime | null>(null);
  const [percent, setPercent] = useState(0);
  const [savedAt, setSavedAt] = useState("");
  const [tab, setTab] = useState<MarksTab>("all");
  const [marksMsg, setMarksMsg] = useState("");
  const [historyOpen, setHistoryOpen] = useState(true);
  const [currentCfi, setCurrentCfi] = useState("");

  const dict = useDict(viewRef, setMarksMsg);
  const toolbar = useSelectionToolbar(hostRef, viewRef, setMarksMsg);
  const readHistory = useReadHistory(book.key, viewRef, setMarksMsg);
  // 测试可用 ?statsTick=500 压缩心跳间隔，生产默认 30s
  const statsTick = Number(new URLSearchParams(location.search).get("statsTick")) || 30000;
  const readingStats = useReadingStats(book.key, statsTick);
  const imageZoom = useImageZoom();
  const search = useSearch(viewRef, setMarksMsg);
  const pager = usePageTurn(viewRef);
  const toc = useToc(viewRef);
  // 样式变化 → 高亮重放。
  // foliate 的 setStyles 不会 redraw overlay（改字号会让高亮与文字错位），
  // 所以 prefs 变化后要通知高亮层重放当前节。
  // 用 ref 承接：prefs hook 在 highlights hook 之前创建，
  // 直接互传会形成循环依赖。
  const highlightReplayRef = useRef<(() => void) | undefined>(undefined);
  const prefs = useReaderPrefs(viewRef, () => {
    highlightReplayRef.current?.();
  });
  const viewport = useReaderViewport(hostRef, viewRef);
  // F-11：Book Map 页索引 + 停留时长 + 跳转（首次打开面板时才构建索引）
  const bookMap = useBookMap(book.key, viewRef, prefs.prefs, setMarksMsg);
  // 高亮层：颜色/样式跟着阅读设置走
  const highlights = useHighlights(
    book.key,
    viewRef,
    prefs.prefs.theme,
    prefs.prefs.highlightColor,
    prefs.prefs.highlightStyle,
    setMarksMsg,
    prefs.prefs.bgColor,
  );
  // 把「重放当前节」交给 prefs 回调（ref 中转，避免两个 hook 循环依赖）
  highlightReplayRef.current = () => {
    // 防抖版：拖字号滑块会连续触发 setStyles
    highlights.scheduleReplay();
  };
  // 「✎ 笔记」复用高亮层：两个入口走同一条链，正文里都会出现高亮。
  // （原来笔记只落库不画，划词却会画 —— 用户会以为笔记功能坏了；
  //  且后端 add_annot 对已存在的 id 返回「新构造的 item」，
  //  前端拿它更新本地记录会把黄色高亮显示成默认色。）
  const marks = useMarks(
    book.key,
    viewRef,
    setTab,
    setMarksMsg,
    async (text, cfi, chapter) => {
      const rec = await highlights.highlight(
        text,
        cfi,
        chapter,
        prefs.prefs.highlightColor,
        prefs.prefs.highlightStyle,
      );
      return !!rec;
    },
  );

  // F11 切换全屏（浏览器/系统级 fullscreen，应用内按钮等价）
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "F11") {
        e.preventDefault();
        viewport.toggleFullscreen();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [viewport.toggleFullscreen]);

  // 书就绪后按当前容器尺寸重排一次，避免切书/首屏时沿用旧尺寸的分页。
  useEffect(() => {
    if (rt) viewport.scheduleRender();
    // rt 每次打开新书都会更换对象，依赖它即可；scheduleRender 稳定
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rt]);

  useReaderRuntime(book.key, hostRef, viewRef, {
    onStatus: setStatus,
    onError: setError,
    onMeta: setMeta,
    onPercent: (p) => {
      setPercent(p);
      bookMap.onRelocated(p / 100);
    },
    onSaved: setSavedAt,
    onRuntime: (r) => {
      setRt(r);
      setCurrentCfi(r.startCfi || "");
    },
    onCurrent: setCurrentCfi,
    onMoved: (cfi, percent, chapter) => {
      setCurrentCfi(cfi);
      readingStats.onMoved(cfi);
      void readHistory.record(cfi, percent, chapter);
    },
    onDoc: (doc) => {
      dict.onDocReady(doc);
      pager.onDocReady(doc);
      // 高亮层要绑 mouseup（划词即显色），doc 换了要重新绑
      highlights.onDocReady(doc);
      toolbar.onDocReady(doc);
      imageZoom.onDocReady(doc);
    },
    onToc: (items) => toc.load(items as TocItem[]),
    onStylesReady: prefs.applyReady,
  });
  // F-09：view 就绪后接 foliate FootnoteHandler，只拦脚注引用
  const footnotes = useFootnotes(viewRef, !!rt, setMarksMsg);

  const sel = toolbar.selection;
  const existingHighlight = sel
    ? [...highlights.records, ...highlights.pending].find((r) => r.cfi === sel.cfi)
    : undefined;

  return (
    <div className="reader-page">
      <div className="reader-stage">
        <div className="reader-host" ref={hostRef} />
        {sel && (
          <SelectionToolbar
            selection={sel}
            highlighted={!!existingHighlight}
            onLookup={(text) => { toolbar.hide(); void dict.doLookup(text); }}
            onToggleHighlight={() => {
              if (existingHighlight) {
                void highlights.remove(existingHighlight.id);
                setMarksMsg("已取消高亮");
              } else {
                void highlights.highlight(
                  sel.text, sel.cfi, sel.chapter,
                  prefs.prefs.highlightColor, prefs.prefs.highlightStyle,
                  sel.pre, sel.post,
                );
              }
              toolbar.hide();
            }}
            onSpeak={(text) => { toolbar.hide(); void toolbar.speak(text); }}
            onCopy={(text) => { toolbar.hide(); void toolbar.copy(text); }}
            onClose={toolbar.hide}
          />
        )}
        {rt && !error && (
          <div className="reader-pager">
            <button
              className="mini"
              onClick={(e) => { e.currentTarget.blur(); toolbar.hide(); pager.prev(); }}
              title="上一页（← / PageUp）"
            >
              ‹ 上一页
            </button>
            <span className="pager-hint">← → / PgUp PgDn / 空格 翻页</span>
            <button
              className="mini"
              onClick={(e) => { e.currentTarget.blur(); toolbar.hide(); pager.next(); }}
              title="下一页（→ / PageDown / 空格）"
            >
              下一页 ›
            </button>
            <button
              className="mini"
              onClick={(e) => { e.currentTarget.blur(); bookMap.toggleMap(); }}
              title="全书缩略图与停留时长（Book Map）"
            >
              ▦ 书页地图
            </button>
            <button
              className="mini"
              onClick={(e) => { e.currentTarget.blur(); viewport.toggleFullscreen(); }}
              title={viewport.fullscreen ? "退出全屏（F11 / Esc）" : "全屏阅读（F11）"}
            >
              {viewport.fullscreen ? "⤡ 退出" : "⤢ 全屏"}
            </button>
          </div>
        )}
        {!rt && !error && <div className="reader-loading">{status}</div>}
        {error && (
          <div className="reader-error">
            <b>打开失败</b>
            <pre>{error}</pre>
          </div>
        )}
      </div>

      <aside className="reader-panel">
        <p className="eyebrow">READER</p>
        <h2>{meta?.title || book.title}</h2>
        <p className="muted">{meta?.author || "未知作者"}</p>

        {rt ? (
          <dl>
            <dt>节数</dt>
            <dd>{rt.sections}</dd>
            <dt>当前页数</dt>
            <dd>{rt.pages}</dd>
            {rt.directMobi ? (
              <>
                <dt>格式解析</dt>
                <dd>MOBI 原生直读 · 免转换</dd>
              </>
            ) : rt.ensureMs > 0 ? (
              <>
                <dt>格式转换</dt>
                <dd>
                  {rt.ensureMs} ms{rt.cached ? " · 缓存" : ""}
                </dd>
              </>
            ) : null}
            <dt>解析</dt>
            <dd>{rt.openMs} ms</dd>
            <dt>首屏</dt>
            <dd>{rt.initMs} ms</dd>
            <dt>进度</dt>
            <dd>{percent.toFixed(1)}%</dd>
            <dt>恢复位置</dt>
            <dd>
              {rt.migrated
                ? rt.migrateKind === "exact"
                  ? "旧进度已迁移"
                  : "按百分比迁移"
                : rt.resumed
                  ? "已恢复"
                  : "从头开始"}
            </dd>
          </dl>
        ) : (
          <p className="muted">{status}</p>
        )}

        <p className="hint">
          {savedAt ? `进度已保存 ${savedAt}` : "翻页后自动保存进度"}
          <br />
          {rt?.migrateSnippet
            ? `迁移片段：${rt.migrateSnippet}`
            : rt?.startCfi
              ? `CFI ${rt.startCfi.slice(0, 28)}…`
              : "尚无 CFI"}
        </p>

        <ReaderSettings
          prefs={prefs.prefs}
          patch={prefs.patch}
          reset={prefs.reset}
        />

        {toc.total > 0 && (
          <div className="toc-block">
            <button
              className="toc-header"
              onClick={() => toc.setOpen(!toc.open)}
            >
              <span>{toc.open ? "▾" : "▸"} 目录</span>
              <span className="toc-count">
                {toc.total} 项{rt?.reflowed ? " · 已重排" : ""}
              </span>
            </button>
            {toc.open && (
              <div className="toc-scroll">
                <TocTree
                  items={toc.toc}
                  currentHref={toc.currentHref}
                  collapsed={toc.collapsed}
                  onToggle={toc.toggle}
                  onJump={toc.jump}
                />
              </div>
            )}
          </div>
        )}

        <HistoryPanel
          open={historyOpen}
          onToggle={() => setHistoryOpen(!historyOpen)}
          history={readHistory.history}
          pin={readHistory.pin}
          pins={readHistory.pins}
          currentCfi={currentCfi}
          onTogglePin={() => { void readHistory.togglePin(); }}
          onJump={(item) => { void readHistory.jumpTo(item); }}
        />

        <div className="marks">
          <div className="marks-actions">
            <button onClick={marks.addBookmark}>☆ 书签</button>
            <button onClick={marks.addNote}>✎ 笔记</button>
            <button onClick={dict.lookupSelection}>⌕ 查词</button>
          </div>

          {dict.dictLoading && <p className="marks-msg">查词中…</p>}

          {dict.dict && (
            <DictCard
              dict={dict.dict}
              dictWord={dict.dictWord}
              onClose={dict.closeDict}
              onLookup={dict.doLookup}
            />
          )}

          <div className="marks-tabs">
            <button
              className={tab === "all" ? "on" : ""}
              onClick={() => setTab("all")}
            >
              标注 {marks.bookmarks.length + highlights.records.length}
            </button>
            <button
              className={tab === "search" ? "on" : ""}
              onClick={() => setTab("search")}
            >
              搜索
            </button>
          </div>

          {marksMsg && <p className="marks-msg">{marksMsg}</p>}

          {tab === "search" ? (
            <SearchPanel
              query={search.query}
              onQueryChange={search.setQuery}
              onSearchLocal={() => search.searchLocal(search.query)}
              onSearchBook={() => search.searchBook(search.query)}
              onCancel={search.cancel}
              onJump={search.jumpTo}
              scope={search.scope}
              localHits={search.localHits}
              bookGroups={search.bookGroups}
              searching={search.searching}
              cancelled={search.cancelled}
              error={search.error}
              hitCount={search.hitCount}
              truncated={search.truncated}
              progress={search.progress}
            />
          ) : (
            <UnifiedMarks
              bookmarks={marks.bookmarks}
              annots={highlights.records}
              onJump={marks.jumpTo}
              onRemoveBookmark={marks.removeBookmark}
              onRemoveAnnot={highlights.remove}
            />
          )}
        </div>
      </aside>
      {footnotes.footnote && (
        <FootnoteOverlay data={footnotes.footnote} onClose={footnotes.close} />
      )}
      {imageZoom.image && (
        <ImageZoomOverlay
          image={imageZoom.image}
          zoom={imageZoom.zoom}
          setZoom={imageZoom.setZoom}
          onClose={imageZoom.close}
        />
      )}
      {bookMap.open && (
        <BookMapPanel
          bookKey={book.key}
          map={bookMap.map}
          dwell={bookMap.dwell}
          currentPage={bookMap.currentPage}
          theme={bookMap.theme}
          building={bookMap.building}
          onJump={(p) => { void bookMap.jumpTo(p); }}
          onClose={bookMap.closeMap}
        />
      )}
    </div>
  );
}
