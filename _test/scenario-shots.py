# -*- coding: utf-8 -*-
"""多场景界面截图（可复跑）。

    .venv\\Scripts\\python.exe _test/scenario-shots.py

输出 _test/acceptance/scenarios/*.png，覆盖：
  * 桌面全景（4K 整屏，应用最大化，含壁纸与任务栏）/ 笔记本 / 平板比例
  * 手机比例竖屏窄窗：普通模式（响应式边界）+ 沉浸阅读（正文独占）
  * 高 DPI 缩放 125% / 150%
  * 添加书籍弹窗、总览 / 书库 / 笔记 / 指南 / 公版书页面、深色 + 最低亮度
  * 一张把所有场景拼起来的总览图，便于一次看全

说明：本产品是 Windows 原生 Tk 桌面程序，没有手机原生版本。
S03~S05、S13~S14 是把桌面窗口强制拉到手机/平板尺寸后的**真实渲染**，
用来展示极窄宽度下的响应式表现与竖屏阅读体验，不代表存在手机 App。
截图前把窗口置顶，避免被其他常驻窗口遮挡。进度/偏好/任务历史
全部重定向到临时目录。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from desktop import services as svc          # noqa: E402
from desktop import theme                     # noqa: E402
from desktop import ui as ui_mod              # noqa: E402
from desktop.ui import DesktopApp             # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SHOT_DIR = os.path.join(HERE, "acceptance", "scenarios")


def pump(app, n: int = 25, delay: float = 0.012):
    for _ in range(n):
        app.update()
        time.sleep(delay)
        app.update()


def main() -> int:
    os.makedirs(SHOT_DIR, exist_ok=True)
    td = tempfile.mkdtemp(prefix="kb-scenario-")
    ui_mod.PREFS_PATH = os.path.join(td, "prefs.json")
    svc.save_progress = lambda *a, **k: None
    svc.add_bookmark = lambda *a, **k: {}
    svc.add_annotation = lambda *a, **k: {}
    svc.book_meta = lambda k: {"last": {}, "bookmarks": []}
    svc.add_reading_time = lambda *a, **k: {"ok": True}

    errors: list[str] = []
    report: dict = {"scenes": [], "errors": errors, "shots": []}
    app = DesktopApp(section="reader")
    app.tasks.path = os.path.join(td, "tasks.json")
    app.report_callback_exception = lambda exc, val, tb: errors.append(str(val))
    reader = app.sections["reader"]

    try:
        from PIL import ImageGrab, Image
    except Exception as e:  # pragma: no cover
        print(f"Pillow 不可用：{e}")
        app.destroy()
        return 1

    def grab(name: str, *, full: bool = False, out_size=None, label: str = ""):
        """置顶后抓图。full=True 抓整屏桌面；否则按窗口真实位置裁剪。"""
        # 窗口必须完整落在可见屏幕内：apply_ui_scale 会按比例放大窗口，
        # 若右/下越界，裁剪就会把屏幕外的黑边一起截进来。
        # 整屏取景（最大化）时不改位置，否则会退出最大化状态。
        if not full:
            try:
                sw, sh = app.winfo_screenwidth(), app.winfo_screenheight()
                rx, ry = app.winfo_rootx(), app.winfo_rooty()
                w, h = app.winfo_width(), app.winfo_height()
                nx = max(0, min(rx, sw - w))
                ny = max(0, min(ry, sh - h))
                if (nx, ny) != (rx, ry):
                    app.geometry(f"{w}x{h}+{nx}+{ny}")
                    pump(app, 10)
            except Exception:
                pass
        app.attributes("-topmost", True)
        app.lift()
        app.focus_force()
        pump(app, 8)
        img = ImageGrab.grab(all_screens=True)
        if not full:
            app.update_idletasks()
            x, y = app.winfo_rootx(), app.winfo_rooty()
            w, h = app.winfo_width(), app.winfo_height()
            img = img.crop((x, y, x + w, y + h))
        if out_size:
            img = img.resize(out_size, Image.LANCZOS)
        path = os.path.join(SHOT_DIR, name)
        img.save(path)
        report["shots"].append(name)
        report["scenes"].append({
            "file": name, "label": label or name,
            "window": f"{app.winfo_width()}x{app.winfo_height()}",
            "ui_scale": getattr(app, "ui_scale", 1.0),
            "page": app.current_key, "full_desktop": full,
            "size": list(img.size),
        })
        print(f"  [OK] {name}  {img.size[0]}x{img.size[1]}  "
              f"win={app.winfo_width()}x{app.winfo_height()}  "
              f"scale={getattr(app, 'ui_scale', 1.0)}")

    def scene(label: str, fn):
        try:
            fn()
        except Exception as e:  # 单个场景失败不影响其余
            errors.append(f"{label}: {type(e).__name__}: {e}")
            traceback.print_exc()
            print(f"  [FAIL] {label}: {e}")

    def set_theme(name: str, brightness: float = 1.0, layout: str = "scroll"):
        reader.theme_var.set(name)
        reader.brightness = brightness
        reader._theme_changed()
        reader.layout_var.set(layout)
        reader._layout_changed()
        pump(app, 12)

    def set_size(w: int, h: int, x: int = 2180, y: int = 140, *,
                 relax_min: bool = False, clamp: bool = True):
        if relax_min:
            app.minsize(1, 1)
        else:
            app.minsize(theme.px(960), theme.px(620))
        if clamp:
            # 窗口必须完整落在单块屏幕内：否则裁剪会把屏幕外的黑边或
            # 别的窗口一起截进来（4K 缩到 150% 时尤其容易越界）。
            try:
                sw, sh = app.winfo_screenwidth(), app.winfo_screenheight()
            except Exception:
                sw, sh = 3840, 2160
            x = max(0, min(x, sw - w))
            y = max(0, min(y, sh - h))
        app.geometry(f"{w}x{h}+{x}+{y}")
        pump(app, 18)

    # ---------- 准备：打开一本真实 EPUB，等封面异步贴完 ----------
    app.geometry("1280x820+2180+140")
    pump(app, 10)
    shelf = svc.shelf()
    epub = next((b for b in shelf if b.get("ext") == ".epub"), None)
    if epub:
        reader._render_shelf(shelf)
        pump(app, 12)
        reader.open_book(epub["key"])
        pump(app, 55)
        for _ in range(120):
            if not getattr(reader, "_cover_pending", set()):
                break
            app.update()
            time.sleep(0.05)
    pump(app, 12)
    report["book"] = {"title": reader.doc.title if reader.doc else None,
                      "shelf_total": len(shelf)}

    # ---------- A. 屏幕尺寸 / 设备比例 ----------
    def s_desktop():
        set_theme("light")
        # 最大化后应用铺满工作区，盖住桌面上其它常驻窗口；整屏抓图仍
        # 保留 Windows 任务栏与壁纸，呈现真实的 4K 桌面使用场景。
        try:
            app.state("zoomed")
        except Exception:
            set_size(3600, 2000, 100, 60)
        pump(app, 25)
        grab("S01-desktop-4k-overview.png", full=True,
             out_size=(1920, 1080), label="4K 桌面全景（应用最大化）")
        try:
            app.state("normal")
        except Exception:
            pass
        pump(app, 12)
    scene("桌面全景", s_desktop)

    def s_laptop():
        set_size(1366, 768, 2180, 140)
        grab("S02-laptop-1366x768.png", label="笔记本 1366x768")
    scene("笔记本尺寸", s_laptop)

    def s_phone_light():
        set_theme("light")
        set_size(430, 932, 2180, 140, relax_min=True)
        grab("S03-phone-430x932.png", label="手机比例竖屏（窄窗模拟·浅色）")
    scene("手机比例浅色", s_phone_light)

    def s_phone_dark():
        set_theme("dark")
        set_size(430, 932, 2180, 140, relax_min=True)
        grab("S04-phone-430x932-dark.png", label="手机比例竖屏（窄窗模拟·深色）")
    scene("手机比例深色", s_phone_dark)

    def s_tablet():
        set_theme("light")
        set_size(768, 1024, 2180, 140, relax_min=True)
        grab("S05-tablet-768x1024.png", label="平板竖屏 768x1024")
    scene("平板比例", s_tablet)

    def s_phone_immersive(name: str, theme_name: str, label: str):
        set_theme(theme_name)
        set_size(430, 932, 2180, 140, relax_min=True)
        if not getattr(reader, "_immersive", False):
            reader.toggle_immersive()
        pump(app, 18)
        grab(name, label=label)
        if getattr(reader, "_immersive", False):
            reader.toggle_immersive()
        pump(app, 12)

    scene("竖屏沉浸阅读·浅色", lambda: s_phone_immersive(
        "S13-phone-immersive.png", "light", "手机比例竖屏 + 沉浸阅读（浅色）"))
    scene("竖屏沉浸阅读·深色", lambda: s_phone_immersive(
        "S14-phone-immersive-dark.png", "dark", "手机比例竖屏 + 沉浸阅读（深色）"))

    # ---------- B. 高 DPI 缩放 ----------
    set_size(1280, 820, 2180, 140, relax_min=True)

    def s_125():
        set_theme("light")
        app.apply_ui_scale(1.25, save=False)
        pump(app, 25)
        grab("S06-ui-scale-125.png", label="界面缩放 125%（浅色）")
    scene("缩放 125%", s_125)

    def s_150():
        set_theme("dark")
        app.apply_ui_scale(1.5, save=False)
        pump(app, 25)
        grab("S07-ui-scale-150.png", label="界面缩放 150%（深色）")
    scene("缩放 150%", s_150)

    # 恢复 100%，后面的页面场景按基线尺寸出图
    app.apply_ui_scale(1.0, save=False)
    set_size(1280, 820, 2180, 140, relax_min=True)

    # ---------- C. 功能场景 ----------
    def s_addbook():
        set_theme("light")
        reader.open_add_book()
        pump(app, 20)
        dlg = getattr(reader, "_add_dialog", None)
        if dlg is not None and dlg.winfo_exists():
            dlg.attributes("-topmost", True)
            dlg.lift()
            pump(app, 8)
        grab("S08-add-book-dialog.png", label="产品内「添加书籍」录入弹窗")
        if dlg is not None:
            try:
                dlg.destroy()
            except Exception:
                pass
            reader._add_dialog = None
        pump(app, 8)
    scene("添加书籍弹窗", s_addbook)

    def s_dashboard():
        app.show("dashboard")
        pump(app, 45)
        grab("S09-page-dashboard.png", label="总览页")
    scene("总览页", s_dashboard)

    def s_library():
        app.show("library")
        pump(app, 55)
        grab("S10-page-library.png", label="书库页")
    scene("书库页", s_library)

    def s_notes():
        app.show("notes")
        pump(app, 50)
        grab("S11-page-notes.png", label="笔记与生词页")
    scene("笔记页", s_notes)

    def s_guide():
        app.show("guide")
        pump(app, 45)
        grab("S15-page-guide.png", label="使用说明页")
    scene("使用说明页", s_guide)

    def s_freebooks():
        app.show("freebooks")
        pump(app, 40)
        grab("S16-page-freebooks.png", label="公版书库页")
    scene("公版书库页", s_freebooks)

    def s_dark_dim():
        app.show("reader")
        pump(app, 15)
        set_theme("dark", brightness=0.55)
        grab("S12-dark-low-brightness.png", label="深色主题 + 最低亮度 0.55")
    scene("深色低亮度", s_dark_dim)

    # ---------- D. 设备尺寸对比拼图 ----------
    def make_collage():
        """把四种屏幕尺寸的真实截图缩到同一高度并排，加设备标签。"""
        from PIL import ImageDraw, ImageFont
        tiles = [
            ("S01-desktop-4k-overview.png", "4K DESKTOP", "3840x2160 / maximized"),
            ("S02-laptop-1366x768.png", "LAPTOP", "1366x768"),
            ("S05-tablet-768x1024.png", "TABLET", "768x1024"),
            ("S13-phone-immersive.png", "PHONE-LIKE", "430x932 / immersive"),
        ]
        font_path = r"C:\Windows\Fonts\msyh.ttc"
        try:
            f_big = ImageFont.truetype(font_path, 22)
            f_small = ImageFont.truetype(font_path, 15)
            f_note = ImageFont.truetype(font_path, 16)
        except Exception:
            f_big = f_small = f_note = ImageFont.load_default()
        card_h, pad, gap, label_h = 620, 24, 18, 76
        scaled = []
        for fn, _t, _s in tiles:
            im = Image.open(os.path.join(SHOT_DIR, fn)).convert("RGB")
            r = card_h / im.height
            im = im.resize((max(1, int(im.width * r)), card_h), Image.LANCZOS)
            scaled.append(im)
        widths = [im.width for im in scaled]
        total_w = pad * 2 + sum(widths) + gap * (len(scaled) - 1)
        total_h = pad * 2 + label_h + card_h + 34
        out = Image.new("RGB", (total_w, total_h), "#0F172A")
        d = ImageDraw.Draw(out)
        d.text((pad, 14), "Kindle Bridge  /  多屏幕尺寸适配实拍", font=f_big,
               fill="#F8FAFC")
        x = pad
        y = pad + label_h
        for im, (_fn, title, sub) in zip(scaled, tiles):
            d.text((x, y - 46), title, font=f_big, fill="#93C5FD")
            d.text((x, y - 20), sub, font=f_small, fill="#94A3B8")
            out.paste(im, (x, y))
            d.rectangle((x, y, x + im.width - 1, y + card_h - 1),
                        outline="#334155", width=1)
            x += im.width + gap
        d.text((pad, total_h - 30),
               "Windows 原生桌面程序；手机/平板尺寸为窗口缩放后的真实渲染，非独立移动客户端",
               font=f_note, fill="#CBD5E1")
        out.save(os.path.join(SHOT_DIR, "S00-device-collage.png"))
        report["shots"].append("S00-device-collage.png")
        print(f"  [OK] S00-device-collage.png  {total_w}x{total_h}")
    scene("设备对比拼图", make_collage)

    app.destroy()
    report["shots"] = sorted(report["shots"])
    with open(os.path.join(SHOT_DIR, "report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f"\n共 {len(report['shots'])} 张，异常 {len(errors)} 条 → {SHOT_DIR}")
    for e in errors:
        print("  !", e)
    return 0 if not errors else 2


if __name__ == "__main__":
    raise SystemExit(main())
