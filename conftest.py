"""Общие настройки тестов."""
import tkinter

# На Windows tk_popup ждёт, пока меню закроют рукой, и тест зависает. Само меню тестам не нужно.
tkinter.Menu.tk_popup = lambda self, x, y, entry='': None


import pytest


@pytest.fixture(autouse=True)
def no_real_windows(monkeypatch):
    """Щелчок теперь выделяет окно под курсором — тесты не должны зависеть от того, что открыто на экране."""
    import dm_hotkey as m
    monkeypatch.setattr(m, "window_rects", lambda: [])


import os

if os.environ.get("DM_FAKE_SCREEN"):
    """Прогон на невидимом рабочем столе: настоящий экран там не снять — подставляем нарисованный."""
    import sys, types
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))
    import dm_hotkey as _m
    from PIL import Image as _I

    class _Screen(_m._MSS):
        def grab(self, mon):
            size = (mon["width"], mon["height"])
            raw = _I.linear_gradient("L").resize(size).convert("RGBA").tobytes("raw", "BGRA")
            return types.SimpleNamespace(size=size, width=size[0], height=size[1], bgra=raw, raw=bytearray(raw))
    _m._MSS = _Screen

import gc
import pytest as _pytest

gc.disable()


@_pytest.fixture(autouse=True)
def _collect_tk():
    """Тесты создают десятки окон Tk в одном процессе. Убирать их можно только в главном потоке: если сборщик мусора
    сработает в потоке горячих клавиш, Tcl роняет весь процесс (Tcl_AsyncDelete)."""
    yield
    gc.collect()
