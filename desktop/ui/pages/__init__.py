# -*- coding: utf-8 -*-
"""页面注册表：新增页面时在 SECTION_CLASSES 里登记。"""
from __future__ import annotations

from desktop.ui.pages.dashboard import DashboardSection
from desktop.ui.pages.deliver import DeliverSection
from desktop.ui.pages.convert import ConvertSection
from desktop.ui.pages.export import ExportSection
from desktop.ui.pages.freebooks import FreeBooksSection
from desktop.ui.pages.guide import GuideSection
from desktop.ui.pages.library import LibrarySection
from desktop.ui.pages.notes import NotesSection
from desktop.ui.pages.reader import ReaderSection
from desktop.ui.pages.voice import VoiceSection

SECTION_CLASSES = {
    "dashboard": DashboardSection,
    "reader": ReaderSection,
    "library": LibrarySection,
    "deliver": DeliverSection,
    "convert": ConvertSection,
    "voice": VoiceSection,
    "freebooks": FreeBooksSection,
    "notes": NotesSection,
    "export": ExportSection,
    "guide": GuideSection,
}
