# -*- coding: utf-8 -*-
"""阅读器按职责拆出的 mixin。

每个 mixin 只平移 ReaderSection 的一组方法，逻辑不变；通过多继承挂回去。
这样 reader.py 不再堆积所有交互代码，同时对外仍是同一个 ReaderSection。
"""
from .dictmix import DictionaryMixin
from .settingsmix import SettingsMixin
from .shelfmix import ShelfMixin
from .thememix import ThemeMixin
from .viewmix import ViewFeaturesMixin

__all__ = ["DictionaryMixin", "SettingsMixin", "ShelfMixin", "ThemeMixin",
           "ViewFeaturesMixin"]
