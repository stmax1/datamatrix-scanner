# -*- coding: utf-8 -*-
"""
Сканер DataMatrix по горячей клавише.

  Ctrl+Alt+D  — выделить область мышью → код распознаётся и копируется в буфер
  Ctrl+Alt+F  — распознать весь экран (монитор под курсором)
  Esc / правая кнопка — отменить выделение

Результаты показываются в окне (как в веб-версии): картинка, проверка GS1,
код с разделителями GS, разбор полей. Значок в трее: открыть окно, сканировать, выход.
Движок распознавания: ZXing (zxing-cpp). Всё работает локально.
"""

# ======================= НАСТРОЙКИ =======================
HOTKEY_SELECT = "ctrl+alt+d"     # выделить область
HOTKEY_SCREEN = "ctrl+alt+f"     # весь экран под курсором
HOTKEY_OCR = "win+shift+t"       # распознать текст в выделенной области (как «Извлечение текста» в PowerToys)
SCAN_FORMATS = "all"             # "all" — DataMatrix, QR и штрихкоды (EAN, UPC, Code128, Code39, ITF…); "dm" — только DataMatrix
OCR_LANG = "auto"                # язык распознавания текста: "auto" — языки Windows, или тег, например "ru", "en-US"
OCR_ENGINE = "new"               # распознавание текста: "new" — точный движок из комплекта, "system" — встроенный в Windows
HOTKEY_SHOT = "f1"               # скриншот области: копировать / закрепить поверх окон / сохранить
SHOT_DIR = ""                    # папка скриншотов ("" — «Изображения\Скриншоты сканера»)
PANEL_POS = []                    # место панелей скриншота: [правый край, верх] в долях экрана; [] — сверху по центру
THEME = "dark"                    # оформление: "dark" — тёмное, "light" — светлое, "hacker" — чёрное с зелёным
SHOT_SEARCH = False               # поиск по тексту на скриншотах: читать их в фоне (текст хранится рядом с настройками)
SHOT_AUTOSAVE = False            # сохранять каждый скриншот в папку автоматически
SHOT_SHAPE_BG = "auto"           # фон вокруг овала и контура от руки: "auto" — контрастный, "black" — чёрный, "white" — белый
DATED_FOLDERS = True             # раскладывать скриншоты и записи по папкам: «2026-11 Ноябрь\2026-11-01»
RUN_AS_ADMIN = False             # работать с правами администратора — горячие клавиши срабатывают и поверх окон администратора
HOTKEY_REC = "ctrl+alt+r"        # запись экрана (выделить область); повторное нажатие — остановить
REC_FORMAT = "mp4"               # "mp4" — видео, "gif" — анимация
REC_FPS = 30                     # кадров в секунду (GIF — не больше 15)
REC_CURSOR = True                # рисовать курсор и щелчки мыши
REC_DIR = ""                     # папка записей ("" — «Видео\Записи сканера»)
OCR_KEEP_LINES = True            # True — копировать текст с переносами строк, False — одной строкой
GS_MODE = "char"                 # как класть разделитель GS в буфер:
                                 #   "char" — сам символ 0x1D (для API Честного знака, ТСД)
                                 #   "tag"  — текст <GS>
                                 #   "esc"  — текст \u001d
                                 #   "none" — убрать
COPY_KI_ONLY = False             # True — копировать только 01+GTIN+21+серийник (без криптохвоста)
WARN_NOT_GS1 = True              # предупреждать, если текст как у кода маркировки, но символ не GS1 (нет FNC1)
SHOW_WINDOW = True               # показывать окно с результатом после каждого сканирования
SHOW_TOAST = False               # всплывающее уведомление в углу (удобно, если окно выключено)
UPDATE_CHECK = True              # раз в несколько часов узнавать на GitHub, вышла ли новая версия (ничего не отправляется)
UPDATE_SEEN = ""                 # о какой версии уже сообщили
BEEP = True                      # звук при успехе/ошибке (Windows)
TOAST_SECONDS = 4                # сколько висит уведомление
MAX_CARDS = 30                   # сколько последних сканирований держать в окне
HISTORY_FILE = "dm_history.txt"  # журнал распознанных кодов рядом со скриптом ("" — не вести)
# =========================================================

import os, sys, re, math, json, queue, threading, datetime, ctypes, shutil, subprocess, io, time, types

IS_WIN = sys.platform.startswith("win")
if IS_WIN:
    try:  # чтобы координаты мыши совпадали с пикселями скриншота при масштабе 125–150 %
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try: ctypes.windll.user32.SetProcessDPIAware()
        except Exception: pass

import tkinter as tk
from PIL import Image, ImageTk, ImageEnhance, ImageDraw, ImageOps, ImageFilter, ImageStat, ImageChops, ImageFont
import mss
_MSS = getattr(mss, "MSS", None) or mss.mss  # mss 10.2+: MSS, раньше — mss.mss
import zxingcpp

GS = "\x1d"
HERE = os.path.dirname(os.path.abspath(__file__))
APP_VERSION = "1.16.1"
RUNTIME = 2                      # набор библиотек установщика; сменился — обновление только новым установщиком
REPO = "stmax1/datamatrix-scanner"

# Установленная версия (через Setup) хранит настройки и журнал в %APPDATA%, чтобы они переживали
# обновления и удаление программы; переносная (zip) — рядом со скриптом.
INSTALLED = os.path.exists(os.path.join(HERE, "installed.flag"))
if INSTALLED:
    DATA_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "DataMatrixScanner")
    try: os.makedirs(DATA_DIR, exist_ok=True)
    except Exception: DATA_DIR = HERE
else:
    DATA_DIR = HERE

# Tcl/Tk из комплекта: подсказываем путь к библиотекам (раскладка conda: Library\lib\tcl8.6)
for _env, _sub in (("TCL_LIBRARY", "tcl8.6"), ("TK_LIBRARY", "tk8.6")):
    _p = os.path.join(sys.prefix, "Library", "lib", _sub)
    if os.path.isdir(_p) and not os.environ.get(_env):
        os.environ[_env] = _p

# Настройки из окна «Настройки» хранятся в settings.json и перекрывают значения выше
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
SETTING_KEYS = ["HOTKEY_SELECT", "HOTKEY_SCREEN", "HOTKEY_OCR", "HOTKEY_SHOT", "HOTKEY_REC", "REC_FORMAT", "REC_FPS",
                "REC_CURSOR", "REC_DIR", "SHOT_DIR", "SHOT_AUTOSAVE", "SHOT_SEARCH", "SHOT_SHAPE_BG", "PANEL_POS", "THEME", "DATED_FOLDERS", "RUN_AS_ADMIN", "SCAN_FORMATS", "GS_MODE", "COPY_KI_ONLY",
                "WARN_NOT_GS1", "SHOW_WINDOW", "SHOW_TOAST", "BEEP", "UPDATE_CHECK", "UPDATE_SEEN", "OCR_ENGINE", "OCR_LANG", "OCR_KEEP_LINES"]
DEFAULTS = {k: globals()[k] for k in SETTING_KEYS}

def load_settings():
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        for k, v in data.items():
            if k in DEFAULTS and type(v) is type(DEFAULTS[k]):
                globals()[k] = v
    except FileNotFoundError:
        pass
    except Exception:
        pass  # повреждённый файл — работаем на значениях по умолчанию

def save_settings(values):
    globals().update(values)
    with open(SETTINGS_FILE, "w", encoding="utf-8") as fh:
        json.dump({k: globals()[k] for k in SETTING_KEYS}, fh, ensure_ascii=False, indent=2)
APP_TITLE = "Сканер DataMatrix"
events = queue.Queue()
REC_STATE = {"on": False}   # идёт запись экрана (для меню трея)

# Палитры окна (C) и панелей (UI). Словари меняются на месте — весь код берёт цвета из них в момент рисования
THEMES = {
    "dark": dict(title="Тёмная", dark=True, mono=False,
        C=dict(bg="#141a26", side="#101521", surf="#1c2434", ink="#e9eef8", muted="#8c9ab3", line="#2a3448", accent="#4f8bff",
               accent_soft="#22345c", acc_hover="#6a9cff", on_acc="#ffffff", ok="#3ddc97", ok_soft="#143529", bad="#ff8a8f",
               bad_soft="#3d1d24", gs="#ffcf6e", gs_soft="#3a2f14", raw="#101624"),
        UI=dict(tile_hover="#263148", tile_on="#4f8bff", icon="#cdd7ea", icon_off="#46536b", divider="#2a3448",
                bar="#1a2130", bar2="#1a2130")),
    "light": dict(title="Светлая", dark=False, mono=False,
        C=dict(bg="#f6f8fc", side="#eaf0fa", surf="#ffffff", ink="#1a2233", muted="#5f6c84", line="#dde4ef", accent="#5b5bf0",
               accent_soft="#e6e6fd", acc_hover="#4a4adb", on_acc="#ffffff", ok="#12805a", ok_soft="#dcf5ea", bad="#b4232c",
               bad_soft="#fbe6e7", gs="#8a5a00", gs_soft="#fff1d6", raw="#f1f4fa"),
        UI=dict(tile_hover="#eceffa", tile_on="#5b5bf0", icon="#3b4350", icon_off="#b3bac5", divider="#dde4ef",
                bar="#ffffff", bar2="#f7f8fa")),
    "hacker": dict(title="Хакерская", dark=True, mono=True,
        C=dict(bg="#07100b", side="#050c08", surf="#0b1811", ink="#c9ffdf", muted="#5fa67f", line="#1b4a30", accent="#25e07c",
               accent_soft="#0c2e1c", acc_hover="#5af0a0", on_acc="#03140a", ok="#25e07c", ok_soft="#0c2e1c", bad="#ff7b72",
               bad_soft="#33120f", gs="#f2cc60", gs_soft="#33290b", raw="#040906"),
        UI=dict(tile_hover="#10291b", tile_on="#25e07c", icon="#9ff0c0", icon_off="#28543c", divider="#1b4a30",
                bar="#07140d", bar2="#07140d")),
}
C, UI = dict(THEMES["dark"]["C"]), dict(THEMES["dark"]["UI"])
CUR = {"theme": "dark"}
F_UI = "Segoe UI" if IS_WIN else "DejaVu Sans"
F_MONO = "Consolas" if IS_WIN else "DejaVu Sans Mono"
F_BASE = F_UI

def apply_theme(root=None):
    """Включить тему THEME: палитры, шрифт и цвета виджетов по умолчанию."""
    global F_UI
    name = THEME if THEME in THEMES else "dark"
    th = THEMES[name]
    C.update(th["C"]); UI.update(th["UI"]); CUR["theme"] = name
    F_UI = F_MONO if th["mono"] else F_BASE
    if root:
        for k, v in (("insertBackground", "ink"), ("activeForeground", "ink"), ("Menu.background", "surf"),
                     ("Menu.foreground", "ink"), ("Menu.activeBackground", "accent"), ("Menu.activeForeground", "on_acc"),
                     ("Menu.disabledForeground", "muted"), ("selectBackground", "accent"), ("selectForeground", "on_acc")):
            root.option_add("*" + k, C[v])

def title_theme(win):
    """Заголовок окна Windows — тёмный в тёмных темах."""
    if not IS_WIN: return
    try:
        win.update_idletasks()
        h = ctypes.windll.user32.GetParent(win.winfo_id())
        v = ctypes.c_int(1 if THEMES[CUR["theme"]]["dark"] else 0)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(h), 20, ctypes.byref(v), 4)
    except Exception: pass

def popup(widget, items):
    """Меню под кнопкой: (подпись, клавиша, действие) или None — черта."""
    m_ = tk.Menu(widget, tearoff=0, font=(F_UI, 10))
    for it in items:
        if it is None: m_.add_separator()
        else: m_.add_command(label=it[0], accelerator=it[1], command=it[2])
    try: m_.tk_popup(widget.winfo_rootx(), widget.winfo_rooty() + widget.winfo_height() + 4)
    finally: m_.grab_release()


# ---------------------- один экземпляр ----------------------
_lock_handle = None

def already_running():
    """True, если сканер уже запущен (второй запуск просто сообщит об этом и закроется)."""
    global _lock_handle
    if IS_WIN:
        k = ctypes.windll.kernel32
        _lock_handle = k.CreateMutexW(None, False, "Local\\DataMatrixHotkeyScanner")
        err = k.GetLastError()
        # 5 — мьютекс создан экземпляром с правами администратора, обычному к нему нет доступа: он тоже «запущен»
        return err == 183 or (not _lock_handle and err == 5)  # 183 = ERROR_ALREADY_EXISTS
    import fcntl, tempfile
    _lock_handle = open(os.path.join(tempfile.gettempdir(), "dm_hotkey.lock"), "w")
    try:
        fcntl.flock(_lock_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return False
    except OSError:
        return True


COMMAND_FILE = os.path.join(DATA_DIR, "command.txt")

def send_command(cmd):
    """Повторный запуск передаёт команду уже работающему сканеру (показать окно / открыть настройки)."""
    try:
        with open(COMMAND_FILE, "w", encoding="utf-8") as fh: fh.write(cmd)
        return True
    except Exception:
        return False

def take_command(max_age=None):
    """Команда от повторного запуска. max_age (сек) — старше считаем устаревшей и выбрасываем."""
    try:
        if not os.path.exists(COMMAND_FILE): return None
        fresh = max_age is None or time.time() - os.path.getmtime(COMMAND_FILE) <= max_age
        with open(COMMAND_FILE, encoding="utf-8") as fh: cmd = fh.read().strip()
        os.remove(COMMAND_FILE)
        return cmd if fresh else None
    except Exception:
        return None


# ---------------------- права администратора ----------------------
# Windows (UIPI) не передаёт нажатия из окон, запущенных от администратора (cmd/PowerShell «Администратор»,
# диспетчер задач, «Управление компьютером»), в программы с обычными правами: хук клавиатуры их не видит.
# Режим «поверх окон администратора»: сканер работает с повышенными правами. Чтобы не спрашивать UAC при каждом
# запуске, заводим задание Планировщика с наивысшими правами — его можно запускать без запроса (как это делают
# PowerToys и ShareX). Автозапуск при входе в Windows в этом режиме тоже идёт через задание.
TASK_NAME = "DataMatrixScanner"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "DataMatrixScanner"
NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW
AUTOSTART_MARK = os.path.join(DATA_DIR, "autostart_in_task")  # автозапуск перенесён из реестра в задание

def is_admin():
    if not IS_WIN: return False
    try: return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception: return False

def self_command():
    """(exe, аргументы) для запуска этой же программы."""
    return sys.executable, f'"{os.path.abspath(__file__)}"'

def task_xml(exe, args, logon, user=None):
    """XML задания Планировщика: наивысшие права, без лимита времени, работает и от батареи."""
    from xml.sax.saxutils import escape
    trig = ""
    if logon:
        u = f"<UserId>{escape(user)}</UserId>" if user else ""
        trig = f"<Triggers><LogonTrigger><Enabled>true</Enabled>{u}<Delay>PT5S</Delay></LogonTrigger></Triggers>"
    return ('<?xml version="1.0" encoding="UTF-16"?>\n'
            '<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">'
            f'<RegistrationInfo><Description>{escape(APP_TITLE)}: горячие клавиши работают и поверх окон администратора'
            '</Description></RegistrationInfo>'
            f'{trig}'
            '<Principals><Principal id="Author"><LogonType>InteractiveToken</LogonType>'
            '<RunLevel>HighestAvailable</RunLevel></Principal></Principals>'
            '<Settings><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>'
            '<DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>'
            '<StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>'
            '<ExecutionTimeLimit>PT0S</ExecutionTimeLimit><Priority>5</Priority>'
            '<StartWhenAvailable>false</StartWhenAvailable><AllowHardTerminate>true</AllowHardTerminate></Settings>'
            '<Actions Context="Author"><Exec>'
            f'<Command>{escape(exe)}</Command><Arguments>{escape(args)} --autostart</Arguments>'
            f'<WorkingDirectory>{escape(os.path.dirname(exe))}</WorkingDirectory>'
            '</Exec></Actions></Task>')

def _schtasks(*args):
    import subprocess
    try:
        r = subprocess.run(["schtasks", *args], capture_output=True, creationflags=NO_WINDOW, timeout=20)
        return r.returncode == 0
    except Exception:
        return False

def task_exists():
    return IS_WIN and _schtasks("/Query", "/TN", TASK_NAME)

def run_key_get():
    if not IS_WIN: return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k: return winreg.QueryValueEx(k, RUN_VALUE)[0]
    except OSError: return None

def run_key_set(value):
    """value=None — удалить автозапуск через реестр."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if value is None: winreg.DeleteValue(k, RUN_VALUE)
            else: winreg.SetValueEx(k, RUN_VALUE, 0, winreg.REG_SZ, value)
        return True
    except OSError:
        return value is None

def admin_task_install():
    """Создаёт/обновляет задание (нужны права администратора). Автозапуск из реестра переносится в задание."""
    import tempfile
    exe, args = self_command()
    logon = run_key_get() is not None or _task_has_logon()
    user = os.environ.get("USERDOMAIN", "") + "\\" + os.environ.get("USERNAME", "") if os.environ.get("USERNAME") else None
    path = os.path.join(tempfile.gettempdir(), "dm_scanner_task.xml")
    try:
        with open(path, "w", encoding="utf-16") as fh: fh.write(task_xml(exe, args, logon, user))
        ok = _schtasks("/Create", "/F", "/TN", TASK_NAME, "/XML", path)
    finally:
        try: os.remove(path)
        except Exception: pass
    if ok and logon:
        run_key_set(None)  # иначе при входе запустятся два сканера, и обычный может опередить
        try: open(AUTOSTART_MARK, "w").close()
        except Exception: pass
    return ok

def _task_has_logon():
    import subprocess
    try:
        r = subprocess.run(["schtasks", "/Query", "/TN", TASK_NAME, "/XML"], capture_output=True,
                           creationflags=NO_WINDOW, timeout=20)
        return r.returncode == 0 and b"LogonTrigger" in r.stdout.replace(b"\x00", b"")
    except Exception:
        return False

def admin_task_remove():
    """Убирает задание; автозапуск возвращается в реестр, если был в задании."""
    exe, args = self_command()
    logon = os.path.exists(AUTOSTART_MARK) or _task_has_logon()
    ok = _schtasks("/Delete", "/F", "/TN", TASK_NAME) or not task_exists()
    if not ok:  # задание создано с повышенными правами — удаляем через UAC
        ok = shell_runas("schtasks.exe", f'/Delete /F /TN "{TASK_NAME}"', wait=True) and not task_exists()
    if ok and logon:
        run_key_set(f'"{exe}" {args} --autostart')
        try: os.remove(AUTOSTART_MARK)
        except Exception: pass
    return ok

def shell_runas(exe, params, wait=False):
    """Запуск с запросом UAC. False — пользователь отказался или ошибка."""
    from ctypes import wintypes
    class SEI(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
                    ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                    ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                    ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                    ("dwHotKey", wintypes.DWORD), ("hIcon", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]
    sei = SEI(); sei.cbSize = ctypes.sizeof(SEI)
    sei.fMask = 0x40 | 0x400  # SEE_MASK_NOCLOSEPROCESS | SEE_MASK_FLAG_NO_UI
    sei.lpVerb, sei.lpFile, sei.lpParameters, sei.nShow = "runas", exe, params, 0
    try:
        if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(sei)): return False
        if sei.hProcess:
            if wait: ctypes.windll.kernel32.WaitForSingleObject(sei.hProcess, 30000)
            ctypes.windll.kernel32.CloseHandle(sei.hProcess)
        return True
    except Exception:
        return False

def release_lock():
    global _lock_handle
    if IS_WIN and _lock_handle:
        ctypes.windll.kernel32.CloseHandle(_lock_handle)
    elif not IS_WIN and _lock_handle:
        try: _lock_handle.close()
        except Exception: pass
    _lock_handle = None

def wait_previous(secs=15):
    """Новый (повышенный) экземпляр ждёт, пока старый закроется и освободит горячие клавиши."""
    end = time.time() + secs
    while time.time() < end:
        if not already_running(): return True
        release_lock()
        time.sleep(0.3)
    return not already_running()


# ---------------------- обновление с GitHub ----------------------
# Выпуск на GitHub содержит сам dm_hotkey.py. Скачиваем его, сверяем SHA-256 с тем, что сообщает GitHub, и отдаём
# сторожу — копии ТЕКУЩЕЙ версии (dm_hotkey.prev.py --update-watch). Сторож ждёт закрытия сканера, подменяет файл,
# запускает новую версию и ждёт от неё отметку «запустилась». Нет отметки — возвращает прежнюю.
UPDATE_FILE = "dm_hotkey.py"
UPDATE_API = f"https://api.github.com/repos/{REPO}/releases/latest"
UPDATE_PAGE = f"https://github.com/{REPO}/releases"
UPDATE_MAX = 5_000_000
TARGET = os.path.join(HERE, UPDATE_FILE)
PREV = os.path.join(HERE, "dm_hotkey.prev.py")
NEW = os.path.join(HERE, "dm_hotkey.new.py")
UPD_WAIT, UPD_OK, UPD_FAILED = (os.path.join(DATA_DIR, n) for n in ("update_wait.txt", "update_ok.txt", "update_failed.txt"))

class UpdateError(Exception): pass

def ver_tuple(s):
    m_ = re.fullmatch(r"v?(\d+(?:\.\d+)*)", (s or "").strip())
    return tuple(int(x) for x in m_.group(1).split(".")) if m_ else ()

def _fetch(url, limit):
    import urllib.request
    rq = urllib.request.Request(url, headers={"User-Agent": "DataMatrixScanner", "Accept": "*/*"})
    with urllib.request.urlopen(rq, timeout=20) as resp:
        data = resp.read(limit + 1)
    if len(data) > limit: raise UpdateError("файл обновления слишком большой")
    return data

def find_update():
    """Новая версия на GitHub: {"ver", "url", "sha"} или None, если свежее нет."""
    rel = json.loads(_fetch(UPDATE_API, 2_000_000))
    ver = ver_tuple(rel.get("tag_name"))
    if not ver or ver <= ver_tuple(APP_VERSION): return None
    for a in rel.get("assets") or []:
        if a.get("name") == UPDATE_FILE:
            url, dig = a.get("browser_download_url") or "", a.get("digest") or ""
            if url.startswith(UPDATE_PAGE + "/download/") and re.fullmatch(r"sha256:[0-9a-f]{64}", dig):
                return {"ver": ".".join(map(str, ver)), "url": url, "sha": dig[7:]}
    return None                                              # выпуск без файла или без контрольной суммы — не предлагаем

def check_update_file(data, ver=None):
    """Это целый файл сканера нужной версии? Возвращает версию, иначе UpdateError."""
    try:
        text = data.decode("utf-8"); compile(text, UPDATE_FILE, "exec")
    except Exception: raise UpdateError("файл повреждён")
    if text.split()[-1:] != ["main()"]: raise UpdateError("файл неполный")   # обрезанный по границе строки тоже компилируется
    v = re.search(r'^APP_VERSION = "([\d.]+)"', text, re.M); rt = re.search(r"^RUNTIME = (\d+)", text, re.M)
    if not v or not rt or "def update_watch(" not in text: raise UpdateError("это не файл сканера")
    if ver and v.group(1) != ver: raise UpdateError("версия в файле не та, что в выпуске")
    if int(rt.group(1)) != RUNTIME: raise UpdateError("нужен новый установщик — откройте страницу программы")
    return v.group(1)

def download_update(info):
    import hashlib
    data = _fetch(info["url"], UPDATE_MAX)
    if hashlib.sha256(data).hexdigest() != info["sha"]: raise UpdateError("контрольная сумма не сошлась")
    check_update_file(data, info["ver"])
    return data

def start_update(data):
    """Подготовить файлы и запустить сторожа; после этого сканер должен закрыться."""
    if os.path.exists(os.path.join(os.path.dirname(HERE), ".git")): raise UpdateError("запущено из исходников — обновите через git")
    for p in (UPD_OK, UPD_FAILED):
        if os.path.exists(p): os.remove(p)
    shutil.copy2(TARGET, PREV)
    with open(NEW, "wb") as fh: fh.write(data)
    subprocess.Popen([sys.executable, PREV, "--update-watch"], cwd=HERE, creationflags=NO_WINDOW if IS_WIN else 0)

def update_watch(secs=45):
    """Сторож: подменить файл, убедиться, что новая версия запустилась, иначе вернуть прежнюю."""
    if not os.path.exists(NEW): return False
    run = lambda *a: subprocess.Popen([sys.executable, TARGET, *a], cwd=HERE)
    if not wait_previous(30):                                # сканер не закрылся — ничего не трогаем
        release_lock(); os.remove(NEW); return False
    release_lock()
    with open(UPD_WAIT, "w") as fh: fh.write("1")
    os.replace(NEW, TARGET)
    ok = False
    try:
        p = run(); end = time.time() + secs
        while time.time() < end and not ok:
            time.sleep(0.3); ok = os.path.exists(UPD_OK)
            if p.poll() not in (None, 0): break              # упала; 0 — передала запуск заданию Планировщика
    except OSError: p = None
    if not ok:
        send_command("quit"); time.sleep(1)
        if p and p.poll() is None: p.kill()
        wait_previous(10); release_lock(); take_command()
        shutil.copy2(PREV, TARGET)
        with open(UPD_FAILED, "w") as fh: fh.write("1")
    for f in (UPD_WAIT, UPD_OK):
        try: os.remove(f)
        except OSError: pass
    if not ok: run("--autostart")
    elif INSTALLED and IS_WIN:
        try:                                                 # номер версии в «Параметры → Приложения»
            import winreg
            v = re.search(r'^APP_VERSION = "([\d.]+)"', open(TARGET, encoding="utf-8").read(), re.M).group(1)
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall\DataMatrixScanner",
                                0, winreg.KEY_SET_VALUE) as k: winreg.SetValueEx(k, "DisplayVersion", 0, winreg.REG_SZ, v)
        except Exception: pass
    return ok


# ---------------------- распознавание ----------------------
def decode(img):
    """Несколько попыток: как есть → увеличение (мелкие коды на экране) → другой бинаризатор.
    Возвращает (коды, масштаб) — масштаб нужен, чтобы обвести код на исходной картинке."""
    fmt = zxingcpp.BarcodeFormat.DataMatrix if SCAN_FORMATS == "dm" else None
    kw = dict(text_mode=zxingcpp.TextMode.Plain, try_rotate=True, try_invert=True)
    if fmt is not None:  # без параметра formats читаются все форматы
        kw["formats"] = fmt
    gray = img.convert("L")
    tries = [(gray, 1)]
    w, h = gray.size
    for k in (2, 3):
        if max(w, h) * k <= 4000:
            tries.append((gray.resize((w * k, h * k), Image.NEAREST), k))
    tries.append((ImageOps.autocontrast(gray), 1))
    for im, k in tries:
        for binz in (zxingcpp.Binarizer.LocalAverage, zxingcpp.Binarizer.GlobalHistogram):
            res = [b for b in zxingcpp.read_barcodes(im, binarizer=binz, **kw) if b.valid]
            if res:
                return _uniq(res), k, False
    # Точечная маркировка (каплеструйный принтер, лазер, ударная): модули — отдельные точки,
    # которые не касаются друг друга. Размываем и «раздуваем» точки, чтобы они слились в модули.
    if fmt is None or fmt == zxingcpp.BarcodeFormat.DataMatrix:
        kw_dm = dict(kw, formats=zxingcpp.BarcodeFormat.DataMatrix)
        t0 = datetime.datetime.now()
        for im, k in dot_variants(gray):
            for binz in (zxingcpp.Binarizer.LocalAverage, zxingcpp.Binarizer.GlobalHistogram):
                res = [b for b in zxingcpp.read_barcodes(im, binarizer=binz, **kw_dm) if b.valid]
                if res:
                    return _uniq(res), k, True
            if (datetime.datetime.now() - t0).total_seconds() > 5:
                break
        # изогнутый код (мятая упаковка, банка): восстанавливаем сетку модулей по краям и «часам»
        try:
            res = grid_recover(gray)
        except Exception:
            res = []
        if res:
            return res, 1, False
    return [], 1, False

def _uniq(res):
    seen, out = set(), []
    for b in res:
        if b.text not in seen:
            seen.add(b.text); out.append(b)
    return out

DOT_RECIPES = [(2, None), (1, "max"), (1, "min"), (3, None), (2, "max"), (2, "min")]

def dot_variants(gray, max_side=1100):
    """Варианты изображения для точечных кодов на разных масштабах. Возвращает (картинка, масштаб к исходной)."""
    w, h = gray.size
    base = gray
    if max(w, h) > max_side:
        k = max_side / max(w, h)
        base = gray.resize((int(w * k), int(h * k)), Image.LANCZOS)
    scales = [1.0] + [s for s in (0.5, 0.33, 0.25, 2.0) if 90 <= max(base.size) * s <= 2200]
    for s in scales:
        g = base if s == 1 else base.resize((max(1, int(base.width * s)), max(1, int(base.height * s))), Image.LANCZOS)
        for blur, morph in DOT_RECIPES:
            x = g.filter(ImageFilter.GaussianBlur(blur))
            if morph == "max": x = x.filter(ImageFilter.MaxFilter(5))    # светлые точки на тёмном
            elif morph == "min": x = x.filter(ImageFilter.MinFilter(5))  # тёмные точки на светлом
            yield ImageOps.autocontrast(x, cutoff=1), g.width / gray.width


# ---------------------- изогнутый DataMatrix: восстановление сетки ----------------------
# Код на мятой упаковке, банке, изогнутой этикетке: модули «плывут», распознаватель не находит ровную сетку.
# Находим код, его четыре края (сплошные — слева и снизу, «часы» — сверху и справа), шаг модулей по «часам»
# и натягиваем между краями сетку (лоскут Кунса). Цвет каждого модуля — по его центру; из этого собираем
# чистый код и читаем его. Неверные модули исправляет коррекция ошибок самого DataMatrix.
DM_SQUARE_SIZES = (10, 12, 14, 16, 18, 20, 22, 24, 26, 32, 36, 40, 44, 48, 52, 64, 72, 80, 88, 96, 104, 120, 132, 144)

def _otsu_level(gray):
    h = gray.histogram()
    total = sum(h); s = sum(i * c for i, c in enumerate(h))
    sb = wb = 0; best, level = -1, 128
    for t in range(256):
        wb += h[t]
        if not wb: continue
        wf = total - wb
        if not wf: break
        sb += t * h[t]
        mb, mf = sb / wb, (s - sb) / wf
        v = wb * wf * (mb - mf) ** 2
        if v > best: best, level = v, t
    return level

def _polyfit(xs, ys, deg):
    """Наименьшие квадраты для многочлена степени deg (без numpy). Коэффициенты от старшего."""
    n = deg + 1
    if len(xs) < n: deg = max(0, len(xs) - 1); n = deg + 1
    cx = sum(xs) / len(xs); sc = max(1.0, max(abs(x - cx) for x in xs))     # центрируем — устойчивее
    us = [(x - cx) / sc for x in xs]
    A = [[sum(u ** (i + j) for u in us) for j in range(n)] for i in range(n)]
    B = [sum(y * u ** i for u, y in zip(us, ys)) for i in range(n)]
    for c in range(n):                                     # Гаусс с выбором главного элемента
        p = max(range(c, n), key=lambda r: abs(A[r][c]))
        A[c], A[p] = A[p], A[c]; B[c], B[p] = B[p], B[c]
        if abs(A[c][c]) < 1e-12: continue
        for r in range(n):
            if r != c:
                f = A[r][c] / A[c][c]
                A[r] = [a - f * b for a, b in zip(A[r], A[c])]; B[r] -= f * B[c]
    coef = [B[i] / A[i][i] if abs(A[i][i]) > 1e-12 else 0.0 for i in range(n)]
    return lambda x: sum(c * ((x - cx) / sc) ** i for i, c in enumerate(coef))

def _robust_fit(d, deg):
    ks = sorted(d); vs = [d[k] for k in ks]
    if len(ks) < 4: return None
    for _ in range(2):
        f = _polyfit(ks, vs, deg)
        res = [v - f(k) for k, v in zip(ks, vs)]
        sd = (sum(r * r for r in res) / len(res)) ** 0.5
        keep = [i for i, r in enumerate(res) if abs(r) < max(3.0, 2.5 * sd)]
        if len(keep) < 4: break
        ks = [ks[i] for i in keep]; vs = [vs[i] for i in keep]
    return _polyfit(ks, vs, deg)

def _envelope_fit(d, deg, inward, tol):
    """Край «часов»: тёмные модули лежат на краю, а под светлыми видна следующая строка — она «внутри».
    inward=+1 — внутрь значит больше (верхний край, y растёт вниз), -1 — меньше (правый край)."""
    ks = sorted(d); vs = [d[k] for k in ks]
    if len(ks) < 4: return None
    f = _polyfit(ks, vs, 0)
    lo = sorted(vs)[len(vs) // 4] if inward > 0 else sorted(vs)[3 * len(vs) // 4]
    keep = [i for i, v in enumerate(vs) if inward * (v - lo) <= tol * 2]      # сначала — у самого края
    for _ in range(4):
        if len(keep) < 4: return None
        f = _polyfit([ks[i] for i in keep], [vs[i] for i in keep], deg)
        keep = [i for i, (k, v) in enumerate(zip(ks, vs)) if inward * (v - f(k)) <= tol and inward * (f(k) - v) <= tol * 2]
    return f

def _find_symbol(gray):
    """Рамка самого крупного «квадратного» тёмного пятна (кандидат на код) на уменьшенной картинке."""
    w, h = gray.size
    k = min(1.0, 220 / max(w, h))
    small = gray.resize((max(8, int(w * k)), max(8, int(h * k))), Image.BILINEAR) if k < 1 else gray
    lvl = _otsu_level(small)
    dark = small.point(lambda v: 255 if v < lvl else 0).filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.MinFilter(3))
    sw, sh = dark.size
    px = dark.load()
    seen = bytearray(sw * sh)
    best = None
    for y0 in range(sh):
        for x0 in range(sw):
            if seen[y0 * sw + x0] or not px[x0, y0]: continue
            stack = [(x0, y0)]; seen[y0 * sw + x0] = 1
            l = r = x0; t = b = y0; n = 0
            while stack:
                x, y = stack.pop(); n += 1
                if x < l: l = x
                if x > r: r = x
                if y < t: t = y
                if y > b: b = y
                for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                    if 0 <= nx < sw and 0 <= ny < sh and not seen[ny * sw + nx] and px[nx, ny]:
                        seen[ny * sw + nx] = 1; stack.append((nx, ny))
            bw, bh = r - l + 1, b - t + 1
            if bw < 12 or bh < 12 or not (0.6 < bw / bh < 1.66): continue
            fill = n / (bw * bh)
            if fill < 0.5: continue
            if best is None or bw * bh > best[0]:
                best = (bw * bh, (l / k, t / k, (r + 1) / k, (b + 1) / k))
    return best[1] if best else None

def _grid_read(g, n_hint=None):
    """Код в стандартном положении (сплошные края — слева и снизу) на картинке g (оттенки серого).
    Возвращает (код zxing, углы на g) или None."""
    W, H = g.size
    lvl = _otsu_level(g)
    px = g.load()
    dark = lambda x, y: px[x, y] < lvl
    # грубые границы по проекциям
    col = [sum(1 for y in range(0, H, 2) if dark(x, y)) for x in range(W)]
    row = [sum(1 for x in range(0, W, 2) if dark(x, y)) for y in range(H)]
    xs = [x for x in range(W) if col[x] > H * 0.15]; ys = [y for y in range(H) if row[y] > W * 0.15]
    if len(xs) < 20 or len(ys) < 20: return None
    x0, x1, y0, y1 = xs[0], xs[-1], ys[0], ys[-1]
    m0 = max(3, (x1 - x0) // 40)
    def first(seq):
        for i, v in enumerate(seq):
            if v: return i
        return None
    L, B, T, R = {}, {}, {}, {}
    for y in range(y0, y1 + 1):
        a = max(0, x0 - 4 * m0); f = first(dark(x, y) for x in range(a, min(W, x0 + 6 * m0)))
        if f is not None: L[y] = a + f
        a = min(W - 1, x1 + 4 * m0); f = first(dark(x, y) for x in range(a, max(-1, x1 - 4 * m0), -1))
        if f is not None and abs((a - f) - x1) <= 3 * m0: R[y] = a - f
    for x in range(x0, x1 + 1):
        a = min(H - 1, y1 + 4 * m0); f = first(dark(x, y) for y in range(a, max(-1, y1 - 6 * m0), -1))
        if f is not None: B[x] = a - f
        a = max(0, y0 - 4 * m0); f = first(dark(x, y) for y in range(a, min(H, y0 + 4 * m0)))
        if f is not None and abs((a + f) - y0) <= 3 * m0: T[x] = a + f
    for deg in (1, 2):
        tol = max(3.0, (x1 - x0) / 60)
        fL, fB = _robust_fit(L, deg), _robust_fit(B, deg)
        fT, fR = _envelope_fit(T, deg, +1, tol), _envelope_fit(R, deg, -1, tol)
        if None in (fL, fB, fT, fR): return None
        def corner(fx_of_y, fy_of_x, y):
            for _ in range(25): x = fx_of_y(y); y = fy_of_x(x)
            return (x, y)
        P00, P01 = corner(fL, fT, y0), corner(fL, fB, y1)
        P10, P11 = corner(fR, fT, y0), corner(fR, fB, y1)
        lin_T = lambda u: (P00[0] + u * (P10[0] - P00[0]), fT(P00[0] + u * (P10[0] - P00[0])))
        lin_R = lambda v: (fR(P10[1] + v * (P11[1] - P10[1])), P10[1] + v * (P11[1] - P10[1]))
        def run_centers(curve, inset, steps=500):
            """Переходы светлое/тёмное вдоль «часов» → доли центров модулей (и их число)."""
            vals = []
            for i in range(steps):
                x, y = curve(i / (steps - 1)); x += inset[0]; y += inset[1]
                xi, yi = int(round(x)), int(round(y))
                vals.append(0 <= xi < W and 0 <= yi < H and dark(xi, yi))
            tr = [i + 0.5 for i in range(steps - 1) if vals[i] != vals[i + 1]]
            b_ = [0.0] + tr + [steps - 1.0]
            return [(b_[i] + b_[i + 1]) / 2 / (steps - 1) for i in range(len(b_) - 1)]
        mod = (P10[0] - P00[0]) / (n_hint or 20)
        cu_all = run_centers(lin_T, (0, mod / 2))
        n_top = len(cu_all) if cu_all else 0
        sizes = [n for n in DM_SQUARE_SIZES if abs(n - n_top) <= 2] or ([n_hint] if n_hint else [])
        for N in sizes:
            mod = (P10[0] - P00[0]) / N
            cu0 = run_centers(lin_T, (0, mod / 2)); cv0 = run_centers(lin_R, (-mod / 2, 0))
            cu0 = cu0 if len(cu0) == N else None
            cv0 = cv0 if len(cv0) == N else None
            U = [(i + 0.5) / N for i in range(N)]
            def remap(t, c):
                if c is None: return t
                xs_, ys_ = [0.0] + U + [1.0], [0.0] + c + [1.0]
                for i in range(len(xs_) - 1):
                    if xs_[i] <= t <= xs_[i + 1]:
                        k = (t - xs_[i]) / ((xs_[i + 1] - xs_[i]) or 1)
                        return ys_[i] + k * (ys_[i + 1] - ys_[i])
                return t
            # шаг модулей: по «часам» (изгиб) или равномерный — пробуем оба, коррекция ошибок подтвердит верный
            variants = [(cu0, cv0), (cu0, None), (None, cv0), (None, None)]
            seen_v = []
            for cu, cv in variants:
                if (cu, cv) in seen_v: continue
                seen_v.append((cu, cv))
                def Tc(u): return lin_T(remap(u, cu))
                def Rc(v): return lin_R(remap(v, cv))
                def Bc(u):
                    u = remap(u, cu); x = P01[0] + u * (P11[0] - P01[0]); return (x, fB(x))
                def Lc(v):
                    v = remap(v, cv); y = P00[1] + v * (P01[1] - P00[1]); return (fL(y), y)
                def coons(u, v):
                    t, b, l, r = Tc(u), Bc(u), Lc(v), Rc(v)
                    return tuple((1 - v) * t[i] + v * b[i] + (1 - u) * l[i] + u * r[i]
                                 - ((1 - u) * (1 - v) * P00[i] + u * (1 - v) * P10[i] + (1 - u) * v * P01[i]
                                    + u * v * P11[i]) for i in (0, 1))
                rr = max(1, int(mod / 7))
                vals = []
                for i in range(N):
                    rowv = []
                    for j in range(N):
                        x, y = coons((j + 0.5) / N, (i + 0.5) / N)
                        xi, yi = int(round(x)), int(round(y))
                        s_ = c_ = 0
                        for yy in range(max(0, yi - rr), min(H, yi + rr + 1)):
                            for xx in range(max(0, xi - rr), min(W, xi + rr + 1)):
                                s_ += px[xx, yy]; c_ += 1
                        rowv.append(s_ / c_ if c_ else 255)
                    vals.append(rowv)
                flat = sorted(v for r_ in vals for v in r_)
                lo, hi = flat[len(flat) // 5], flat[4 * len(flat) // 5]
                k_, q = 8, 4
                for step in range(18):
                    t = lvl if step == 0 else lo + (hi - lo) * (step - 1) / 16
                    clean = Image.new("L", ((N + 2 * q) * k_, (N + 2 * q) * k_), 255)
                    d = ImageDraw.Draw(clean)
                    for i in range(N):
                        for j in range(N):
                            if vals[i][j] < t:
                                d.rectangle(((j + q) * k_, (i + q) * k_, (j + q + 1) * k_ - 1, (i + q + 1) * k_ - 1), fill=0)
                    res = [b for b in zxingcpp.read_barcodes(clean, formats=zxingcpp.BarcodeFormat.DataMatrix,
                                                             text_mode=zxingcpp.TextMode.Plain) if b.valid]
                    if res:
                        return res[0], (P00, P10, P11, P01)
    return None


class RecoveredCode:
    """Код, прочитанный восстановлением сетки: всё как у обычного, но обводка — по углам на исходной картинке."""
    recovered = True

    def __init__(self, b, corners):
        self._b = b
        P = type("P", (), {})
        def pt(xy):
            p = P(); p.x, p.y = int(round(xy[0])), int(round(xy[1])); return p
        pos = P()
        pos.top_left, pos.top_right, pos.bottom_right, pos.bottom_left = (pt(c) for c in corners)
        self.position = pos

    def __getattr__(self, name):
        return getattr(self._b, name)


def grid_recover(gray, time_limit=4.0):
    """Изогнутый DataMatrix: найти код, повернуть в стандартное положение, восстановить сетку и прочитать.
    Возвращает [RecoveredCode] или []."""
    t_end = time.time() + time_limit
    w, h = gray.size
    k = min(1.0, 900 / max(w, h))
    g = gray.resize((int(w * k), int(h * k)), Image.LANCZOS) if k < 1 else gray
    box = _find_symbol(g)
    if not box: return []
    l, t, r, b = box
    pad = max(r - l, b - t) * 0.12
    l, t, r, b = max(0, int(l - pad)), max(0, int(t - pad)), min(g.width, int(r + pad)), min(g.height, int(b + pad))
    crop = g.crop((l, t, r, b))
    up = max(1.0, 420 / max(crop.size))                  # мелкий код — увеличиваем, чтобы края мерились точнее
    if up > 1: crop = crop.resize((int(crop.width * up), int(crop.height * up)), Image.LANCZOS)
    cw, ch = crop.size
    # четыре поворота: сплошные края кода должны оказаться слева и снизу
    for rot in (0, 90, 180, 270):
        if time.time() > t_end: break
        im = crop if rot == 0 else crop.rotate(rot, expand=True)
        got = _grid_read(im)
        if not got: continue
        bc, corners = got
        def back(xy):                                     # координаты повёрнутой картинки → исходной
            x, y = xy
            if rot == 90: x, y = cw - y, x
            elif rot == 180: x, y = cw - x, ch - y
            elif rot == 270: x, y = y, ch - x
            return ((x / up + l) / k, (y / up + t) / k)
        return [RecoveredCode(bc, [back(c) for c in corners])]
    return []


FMT_NAMES = {"DataMatrix": "DataMatrix", "QRCode": "QR", "MicroQRCode": "Micro QR", "RMQRCode": "rMQR",
             "EAN13": "EAN-13", "EAN8": "EAN-8", "UPCA": "UPC-A", "UPCE": "UPC-E", "Code128": "Code 128",
             "Code39": "Code 39", "Code93": "Code 93", "ITF": "ITF", "Codabar": "Codabar", "PDF417": "PDF417",
             "Aztec": "Aztec", "DataBar": "DataBar", "DataBarExpanded": "DataBar Expanded", "MaxiCode": "MaxiCode"}

def fmt_name(b):
    n = b.format.name if hasattr(b.format, "name") else str(b.format).split(".")[-1]
    return FMT_NAMES.get(n, n)

def fmt_raw(b):
    return b.format.name if hasattr(b.format, "name") else str(b.format).split(".")[-1]


# ---------------------- разбор GS1 / Честный знак ----------------------
FIXED = {"00": 18, "01": 14, "02": 14, "11": 6, "13": 6, "15": 6, "17": 6, "91": 4, "93": 4, "8005": 6, "7003": 10}
VAR = {"10", "21", "22", "240", "92"}
LABELS = {"00": "SSCC", "01": "GTIN", "02": "GTIN вложенных", "10": "Партия", "11": "Дата производства",
          "13": "Дата упаковки", "15": "Лучше до", "17": "Годен до", "21": "Серийный номер",
          "22": "Доп. данные", "240": "Доп. идентификатор", "91": "Ключ проверки", "92": "Код проверки",
          "93": "Код проверки", "8005": "МРЦ, коп.", "7003": "Срок, ГГММДДччмм"}
DATES = {"11", "13", "15", "17"}

def _ai_at(s, i):
    w4 = s[i:i + 4]
    if w4 in FIXED or (len(w4) == 4 and w4[:1] == "3" and w4[1] in "123456" and w4.isdigit()):
        return w4
    if s[i:i + 3] in VAR: return s[i:i + 3]
    if s[i:i + 2] in FIXED or s[i:i + 2] in VAR: return s[i:i + 2]
    return None

_NEXT = re.compile(r"^(91.{4}(92|$)|93.{4}($|\x1d)|8005\d{6}|17\d{6}|3[1-6]\d{8}|92)")

def parse_gs1(text):
    """Разбор по AI. Возвращает упорядоченный список [(ai, значение)] и неразобранный хвост."""
    if re.match(r"^\(\d{2,4}\)", text):  # текст вида (01)…(21)… — скобки записаны прямо в код
        out = re.findall(r"\((\d{2,4})\)([^(]*)", text)
        return [(a, v.replace(GS, "")) for a, v in out], ""
    s = text.lstrip(GS)
    if s.startswith("]d2"): s = s[3:].lstrip(GS)
    if not (s[:2] in ("01", "02") and s[2:16].isdigit() or s[:2] == "00" and s[2:20].isdigit()):
        return [], ""
    out, i = [], 0
    while i < len(s):
        if s[i] == GS: i += 1; continue
        ai = _ai_at(s, i)
        if not ai: break
        i += len(ai)
        n = FIXED.get(ai) or (6 if len(ai) == 4 and ai[0] == "3" else None)
        if n:
            v = s[i:i + n]; i += n
        else:
            j = s.find(GS, i)
            if j < 0 and ai == "21":  # разделителя нет — угадываем конец серийника по следующему AI
                rest = s[i:]
                L = next((L for L in (13, 6, 7, 20, 8, 11, 12, 14, 15, 16, 17, 18, 19, 9, 10, 5, 4) if _NEXT.match(rest[L:])), None)
                j = i + L if L is not None else len(s)
            elif j < 0:
                j = len(s)
            v = s[i:j]; i = j
        out.append((ai, v))
    return out, s[i:]

def fields_dict(text):
    return dict(parse_gs1(text)[0])

def ai_label(ai):
    if ai in LABELS: return LABELS[ai]
    if len(ai) == 4 and ai[0] == "3":
        base = {"310": "Масса нетто, кг", "330": "Масса брутто, кг"}.get(ai[:3], "Мера")
        return base + (f" ({ai[3]} зн. после запятой)" if ai[3] != "0" else "")
    return "?"

def gtin_ok(g):
    if not (len(g) == 14 and g.isdigit()): return False
    s = sum(int(c) * (3 if i % 2 == 0 else 1) for i, c in enumerate(g[:13]))
    return (10 - s % 10) % 10 == int(g[13])

def fmt_date(v):
    if not (len(v) == 6 and v.isdigit()): return v
    return f"{'··' if v[4:] == '00' else v[4:]}.{v[2:4]}.20{v[:2]}"

def ki_of(text):
    f = fields_dict(text)
    return "01" + f["01"] + "21" + f["21"] if "01" in f and "21" in f else None

# Настоящий GS1 определяется по символу, а не по тексту: FNC1 в первой позиции даёт
# идентификатор ]d2 (]d5 с ECI) у DataMatrix, ]Q3/]Q5 у QR, ]C1 у Code128 и т.д.
GS1_IDS = {"]d2", "]d5", "]Q3", "]Q5", "]C1", "]e0", "]J1"}

def is_gs1(b):
    try:
        if b.content_type == zxingcpp.ContentType.GS1: return True
    except Exception:
        pass
    return b.symbology_identifier in GS1_IDS

def for_clipboard(text):
    if COPY_KI_ONLY and ki_of(text):
        return ki_of(text)
    rep = {"char": GS, "tag": "<GS>", "esc": "\\u001d", "none": ""}.get(GS_MODE, GS)
    return text.replace(GS, rep)


# ---------------------- распознавание текста (OCR) ----------------------
class OcrError(Exception):
    pass

OCR_INSTALL_HINT = ("Установите язык распознавания: Параметры → Время и язык → Язык и регион → Русский → … → "
                    "Параметры языка → «Оптическое распознавание символов». Или в PowerShell от администратора:\n"
                    "Add-WindowsCapability -Online -Name \"Language.OCR~~~ru-RU~0.0.1.0\"")

def ocr_languages():
    """[(тег, название)] доступных языков распознавания."""
    if IS_WIN:
        try:
            from winrt.windows.media.ocr import OcrEngine
            return [(l.language_tag, l.display_name) for l in OcrEngine.available_recognizer_languages]
        except Exception:
            return []
    if shutil.which("tesseract"):
        try:
            out = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True, timeout=10).stdout
            return [(l.strip(), l.strip()) for l in out.splitlines()[1:] if l.strip() and l.strip() != "osd"]
        except Exception:
            return []
    return []

WEIRD = set("•«»„“”‘’|\\/{}[]~^_¦§©®°¬")

def _ns(s):
    return re.sub(r"\s", "", s)

def _sim(a, b):
    """Похожесть строк 0..1 без учёта пробелов и регистра."""
    from difflib import SequenceMatcher
    a, b = _ns(a).lower(), _ns(b).lower()
    return SequenceMatcher(None, a, b).ratio() if a and b else 0.0

def _bad_mixed(s):
    """Сколько символов в «словах», где кириллица перемешана с латиницей/цифрами (признак ошибки)."""
    return sum(len(tok) for tok in s.split()
               if re.search(r"[А-Яа-яЁё]", tok) and re.search(r"[A-Za-z0-9]", tok))

def _line_quality(s):
    return len(_ns(s)) - 2 * _bad_mixed(s) - 3 * sum(ch in WEIRD for ch in s)

def _alnum(s):
    return "".join(ch for ch in s.lower() if ch.isalnum())

def _covers(a, b):
    """a — та же строка, что b, но с буквами, которые в b потеряны (Windows на цветном фоне или мелком
    шрифте «съедает» буквы: «Холдер» → «олд», «триггер» → «игге»). Добавленный мусор (•, |) не считается."""
    from difflib import SequenceMatcher
    na, nb = _alnum(a), _alnum(b)
    if len(nb) < 4 or not (len(nb) + 1 <= len(na) <= 1.35 * len(nb) + 2): return False
    m = sum(bl.size for bl in SequenceMatcher(None, nb, na, autojunk=False).get_matching_blocks())
    return m >= len(nb) - max(1, int(0.12 * len(nb)))

def merge_ocr_passes(passes, primary=None):
    """Склейка нескольких прогонов OCR (разные языки, масштабы, «раздвинутые» строки).
    passes: список прогонов; прогон — список строк (y0, y1, x0, текст, слова), слова — [(x0, x1, текст)],
    координаты — в пикселях исходной картинки. primary: индексы прогонов основного языка.

    Принцип — ничего не портить:
      1) основа — самый чистый прогон основного языка;
      2) каждая строка — вариант, с которым больше всего согласны другие прогоны основного языка
         (участвуют только похожие по тексту строки: на наклонном фото соседняя строка не подмешается);
      3) строку, которую Windows оборвал, заменяем более полной версией той же строки;
      4) «каша» из алфавитов (больше половины строки) — заменяем чистым вариантом той же строки;
      5) пропущенные слова добираем только из той же строки, пропущенные строки — только если их
         подтверждают хотя бы два прогона."""
    from difflib import SequenceMatcher
    ns = _ns
    items = [(i, p) for i, p in enumerate(passes) if p]
    if not items: return []
    prim_items = [(i, p) for i, p in items if primary is None or i in primary] or items
    prim_ids = {id(p) for _, p in prim_items}
    base = max((p for _, p in prim_items), key=lambda p: sum(_line_quality(l[3]) for l in p))
    others = [p for _, p in items if p is not base]

    def same_line(a, b):
        ov = min(a[1], b[1]) - max(a[0], b[0])
        return ov > 0.5 * min(a[1] - a[0], b[1] - b[0])

    def junk_prefix(a, b):
        """Сколько мусорных символов в начале b (до 5) — по лучшему совпадению с началом a; None — не та строка."""
        a, b2 = ns(a), ns(b)
        if len(a) < 3: return None
        best = max(range(0, 6), key=lambda o: SequenceMatcher(None, a, b2[o:o + len(a)]).ratio())
        if SequenceMatcher(None, a, b2[best:best + len(a)]).ratio() < 0.85: return None
        cnt, i = 0, 0
        while i < len(b) and cnt < best:
            if not b[i].isspace(): cnt += 1
            i += 1
        return i

    def extends(a, b):  # b начинается так же, как a (возможно, после мусора), но заметно длиннее
        o = junk_prefix(a, b)
        return o is not None and len(ns(b[o:])) >= len(ns(a)) + 3

    def same_content(a, b):
        """Та же строка, а не соседняя: центры по высоте рядом и либо текст похож, либо слова стоят
        на тех же местах и примерно той же длины (так совпадает и чтение другим алфавитом)."""
        h = min(a[1] - a[0], b[1] - b[0])
        if abs((a[0] + a[1]) - (b[0] + b[1])) / 2 > 0.35 * h: return False
        if _sim(a[3], b[3]) >= 0.5: return True
        if not a[4] or not b[4]: return False
        ok = 0
        for x0, x1, tx in a[4]:
            for y0_, y1_, ty in b[4]:
                if min(x1, y1_) - max(x0, y0_) > 0.5 * min(x1 - x0, y1_ - y0_) and \
                        abs(len(tx) - len(ty)) <= max(1, 0.3 * len(tx)):
                    ok += 1; break
        return ok >= max(1, 0.6 * len(a[4]))

    out, taken = [], set()
    for bl in base:
        cands = [(id(p), li, l) for p in others for li, l in enumerate(p) if same_line(bl, l)]
        # (2) согласие прогонов основного языка: «медоида» среди похожих вариантов этой строки
        group = [bl[3]] + [l[3] for pid, li, l in cands if pid in prim_ids and _sim(bl[3], l[3]) >= 0.5]
        for pid, li, l in cands:
            if _sim(bl[3], l[3]) >= 0.5: taken.add((pid, li))
        # варианты, в которых потеряны буквы другого варианта, не голосуют за себя: полный вариант
        # побеждает, даже если «обглоданных» больше (а их больше — прогонов ×1 больше, чем ×2)
        full = [g for g in group if not any(h is not g and _covers(h, g) for h in group)] or group
        if len(group) > 2 or len(full) < len(group):
            text = max(full, key=lambda g: (sum(_sim(g, h) for h in group) - 0.05 * sum(ch in WEIRD for ch in g),
                                            len(ns(g))))
        else:
            text = bl[3]
        q0, n0 = _line_quality(text), len(ns(text))
        # (3) оборванная строка → её более полная версия из любого прогона (в т.ч. раздвинутого)
        ext = [l for _, _, l in cands if extends(text, l[3]) and _line_quality(l[3]) > q0]
        # (4) каша из алфавитов больше чем в половине строки → чистый вариант той же строки
        if _bad_mixed(text) > 0.5 * n0:
            ext += [l for _, _, l in cands
                    if _line_quality(l[3]) >= q0 + 4 and len(ns(l[3])) >= 0.8 * n0]
        if ext:
            best = max(ext, key=lambda l: _line_quality(l[3]))
            o = junk_prefix(text, best[3]) or 0
            out.append((bl[0], bl[1], bl[2], best[3][o:].strip())); continue
        # (5а) добор пропущенных слов — только из вариантов той же строки
        if text == bl[3] and bl[4]:
            words = list(bl[4]); added = False
            for _, _, l in cands:
                if not same_content(bl, l): continue
                for wx0, wx1, wt in l[4]:
                    wdt = max(1, wx1 - wx0)
                    if all(min(wx1, x1) - max(wx0, x0) < 0.3 * min(wdt, max(1, x1 - x0)) for x0, x1, _ in words):
                        words.append((wx0, wx1, wt)); added = True
            if added:
                words.sort(key=lambda w: w[0])
                text = " ".join(w[2] for w in words)
        out.append((bl[0], bl[1], bl[2], text))

    # (5б) строки, которых в основе нет: только из прогонов основного языка и только если их
    # подтверждает ещё хотя бы один прогон (одиночные — это обычно мусор с края кадра)
    extra = []
    prim_list = [p for _, p in prim_items if p is not base]
    for p in prim_list:
        for li, l in enumerate(p):
            if (id(p), li) in taken or len(ns(l[3])) < 2: continue
            if any(min(l[1], o[1]) - max(l[0], o[0]) > 0 for o in out): continue      # место уже занято
            if any(same_line(l, e) and _sim(l[3], e[3]) >= 0.6 for e in extra): continue
            support = sum(1 for q in prim_list if q is not p and
                          any(same_line(l, x) and _sim(l[3], x[3]) >= 0.6 for x in q))
            if support >= 1:
                extra.append(l[:4])
    out += extra
    # куски одной строки (Windows разрезал строку таблицы на две части на одной высоте) — в одну строку,
    # слева направо; строки, сдвинутые по высоте (подсказка поверх таблицы), остаются отдельными
    out = [l for l in out if l[3].strip()]
    out.sort(key=lambda l: (l[0] + l[1]) / 2)
    rows = []
    for l in out:
        c, h = (l[0] + l[1]) / 2, max(1, l[1] - l[0])
        r = rows[-1] if rows else None
        if r and abs(c - (r[0][0] + r[0][1]) / 2) <= 0.25 * min(h, max(1, r[0][1] - r[0][0])) \
                and all(abs(l[2] - o[2]) > 2 for o in r):
            r.append(l)
        else:
            rows.append([l])
    rows.sort(key=lambda r: ((r[0][0] + r[0][1]) / 2 // max(1, (r[0][1] - r[0][0]) * 0.7), min(x[2] for x in r)))
    return [" ".join(x[3].strip() for x in sorted(r, key=lambda x: x[2])) for r in rows]

def _pad(im, frac=0.35, minpad=16):
    """Поля вокруг выделения цветом фона: распознаватель Windows плохо читает текст, прижатый к краю."""
    g = im.convert("L")
    w, h = g.size
    border = [g.getpixel((x, 0)) for x in range(w)] + [g.getpixel((x, h - 1)) for x in range(w)] \
           + [g.getpixel((0, y)) for y in range(h)] + [g.getpixel((w - 1, y)) for y in range(h)]
    border.sort()
    bgv = border[len(border) // 2]
    pad = max(minpad, int(min(w, h) * frac))
    if im.mode == "RGB":
        cols = [im.getpixel((x, 0)) for x in range(0, w, max(1, w // 50))] + [im.getpixel((x, h - 1)) for x in range(0, w, max(1, w // 50))]
        cols.sort(key=sum); fill = cols[len(cols) // 2]
    else:
        fill = bgv
    out = Image.new(im.mode, (w + 2 * pad, h + 2 * pad), fill)
    out.paste(im, (pad, pad))
    return out, pad

def _otsu(g):
    hist = g.histogram()[:256]; total = sum(hist); sm = sum(i * c for i, c in enumerate(hist))
    wb = sb = 0; best = (0, 127)
    for i in range(256):
        wb += hist[i]
        if not wb or wb == total: continue
        sb += i * hist[i]
        mb, mf = sb / wb, (sm - sb) / (total - wb)
        v = wb * (total - wb) * (mb - mf) ** 2
        if v > best[0]: best = (v, i)
    return best[1]

def ocr_variants(im, mx=10000):
    """Варианты картинки для OCR: цвет / серый с контрастом / ч-б «тёмный текст на белом»,
    каждый — с полями и в нескольких масштабах. Возвращает (картинка, масштаб, название)."""
    w, h = im.size
    gray = ImageOps.autocontrast(im.convert("L"), cutoff=1)
    if ImageStat.Stat(gray).mean[0] < 110:  # тёмный фон — переворачиваем, чтобы текст был тёмным
        gray = ImageOps.invert(gray)
    th = _otsu(gray)
    bw = gray.point(lambda v: 255 if v > th else 0)
    forms = [("цвет", im.convert("RGB")), ("серый", gray), ("ч/б", bw)]
    # масштабы: мелкий экранный текст увеличиваем; одну строку — сильнее
    short = min(w, h)
    if short < 60: ks = [2, 3, 4]
    elif short < 160: ks = [1.5, 2, 3]
    elif max(w, h) < 1500: ks = [1, 2]
    else: ks = [1]
    out = []
    for k in ks:
        for name, f in forms:
            x = f if k == 1 else f.resize((int(w * k), int(h * k)), Image.LANCZOS if name != "ч/б" else Image.NEAREST)
            x, pad = _pad(x)
            if max(x.size) > mx:
                continue
            # координаты результата вернём к исходной картинке: (x_res - pad) / k
            out.append((x, k, f"{name} ×{k:g}", pad))
    if not out:
        x = im.convert("RGB").copy(); x.thumbnail((mx, mx), Image.LANCZOS)
        out.append((x, x.width / w, "цвет, уменьшено", 0))
    return out

# --- «раздвигание» строки ---
# Распознаватель Windows выбрасывает длинные «слова» без пробелов, в которых не уверен (например,
# 5TESTsn4xLZAO(93)VW8V). Поэтому строку раздвигаем: через каждые ~4 символа расширяем промежуток между
# символами, распознаём короткие куски и склеиваем обратно, оставляя только настоящие пробелы.
from collections import Counter, defaultdict

def _gray(im):
    g = ImageOps.autocontrast(im.convert("L"), cutoff=1)
    w, h = g.size
    if w * h and ImageStat.Stat(g).mean[0] < 110: g = ImageOps.invert(g)
    return g

def spaced_layout(crop, k=2):
    """Разметка одной строки в полосе crop: где строка по высоте, где вставлять промежутки, где настоящие пробелы.
    Всё — в пикселях crop (без масштаба)."""
    g = _gray(crop)
    w, h = g.size
    g = g.resize((w * k, h * k), Image.LANCZOS)
    th = _otsu(g)
    W, H = g.size
    px = g.load()
    ink = [[px[x, y] <= th for x in range(W)] for y in range(H)]
    colsum = [sum(ink[y][x] for y in range(H)) for x in range(W)]
    solid = [c > 0.85 * H for c in colsum]
    rows = [sum(1 for x in range(W) if ink[y][x] and not solid[x]) for y in range(H)]
    thr = max(2, int(0.004 * W))
    bands, y = [], 0
    while y < H:
        if rows[y] > thr:
            y0 = y
            while y < H and rows[y] > thr: y += 1
            bands.append([y0, y])
        y += 1
    merged = []
    for b in bands:
        if merged and b[0] - merged[-1][1] <= max(2, 0.15 * (b[1] - b[0])): merged[-1][1] = b[1]
        else: merged.append(b)
    if not merged: return None
    mid = H / 2
    y0, y1 = max(merged, key=lambda b: (b[1] - b[0]) * (1 if b[0] <= mid <= b[1] else 0.05))
    lh = y1 - y0
    cols = [any(ink[yy][x] for yy in range(y0, y1)) and not solid[x] for x in range(W)]
    gaps, x = [], 0
    while x < W:
        if not cols[x]:
            gx0 = x
            while x < W and not cols[x]: x += 1
            gaps.append((gx0, x))
        else: x += 1
    inked = [i for i, c in enumerate(cols) if c]
    if not inked: return None
    left, right = inked[0], inked[-1] + 1
    inner = sorted(b - a for a, b in gaps if a > left and b < right)
    med_gap = inner[len(inner) // 2] if inner else 1
    space_thr = max(0.22 * lh, 2.2 * med_gap)
    spaces = [((a + b) / 2) / k for a, b in gaps if a > left and b < right and b - a >= space_thr]
    ins, last = [], left
    for a, b in gaps:
        if a <= left or b >= right: continue
        if b - a >= space_thr: last = b; continue
        if a - last >= 2.2 * lh:
            ins.append(((a + b) / 2) / k); last = b
    cgaps = [((a + b) / 2) / k for a, b in gaps if a > left and b < right and b - a < space_thr]  # между символами
    return dict(y0=y0 / k, y1=y1 / k, lh=lh / k, left=left / k, right=right / k, ins=ins, spaces=spaces, cgaps=cgaps)

def spaced_render(crop, lay, k, form):
    """Строка с расширенными промежутками. Возвращает (картинка, функция x_картинки -> x_crop)."""
    g = _gray(crop)
    if form == "ч/б":
        t = _otsu(g); g = g.point(lambda v: 255 if v > t else 0)
    w, h = g.size
    g = g.resize((int(w * k), int(h * k)), Image.LANCZOS if form != "ч/б" else Image.NEAREST)
    lh = lay["lh"]
    py0, py1 = int(max(0, lay["y0"] - 0.25 * lh) * k), int(min(h, lay["y1"] + 0.25 * lh) * k)
    mg = lay.get("margin", lh)   # поле по краям строки; для куска по символам — 0, чтобы не захватить соседей
    bounds = [max(0, lay["left"] - mg)] + lay["ins"] + [min(w, lay["right"] + mg)]
    gapw = int(0.9 * lh * k)
    total = int((bounds[-1] - bounds[0]) * k) + gapw * len(lay["ins"]) + 4
    pad = int(0.6 * lh * k)
    line = Image.new("L", (total + 2 * pad, py1 - py0 + 2 * pad), 255)
    cmap, nx = [], pad
    for i in range(len(bounds) - 1):
        a, b = int(bounds[i] * k), int(bounds[i + 1] * k)
        line.paste(g.crop((a, py0, b, py1)), (nx, pad))
        cmap.append((nx, nx + (b - a), a))
        nx += (b - a) + (gapw if i < len(lay["ins"]) else 0)
    def to_orig(xn):
        for n0, n1, a in cmap:
            if xn < n1 + gapw / 2: return (a + min(max(0, xn - n0), n1 - n0)) / k
        n0, n1, a = cmap[-1]; return (a + (n1 - n0)) / k
    return line.convert("RGB"), to_orig

def _join(words, lh, spaces):
    words = sorted((x0, x1, t.strip()) for x0, x1, t in words if t.strip())
    tol = 0.3 * lh; s = ""
    for i, (x0, x1, t) in enumerate(words):
        if i and any(words[i - 1][1] - tol <= c <= x0 + tol for c in spaces): s += " "
        s += t
    return s

CYR = re.compile(r"[А-Яа-яЁё]")

def _vote(cands, latin_line=False):
    """cands: [(текст, язык)] — взвешенное голосование: сначала длина, потом каждый символ.
    latin_line: строка латинская (по обычным прогонам) — варианты с кириллицей почти не учитываем."""
    cands = [(t, l) for t, l in cands if t]
    if not cands: return ""
    cyr = not latin_line and sum(len(CYR.findall(t)) for t, _ in cands) > sum(len(t) for t, _ in cands) * 0.3
    pref = "ru" if cyr else "en"
    def wt(t, l):
        w = 1.25 if l.lower().startswith(pref) else 1.0
        if latin_line and CYR.search(t): w *= 0.2
        return w
    lens = Counter()
    for t, l in cands: lens[len(t)] += wt(t, l)
    L = max(lens, key=lambda n: (lens[n], n))
    same = [(t, l) for t, l in cands if len(t) == L]
    out = []
    for i in range(L):
        c = Counter()
        for t, l in same: c[t[i]] += wt(t, l)
        out.append(c.most_common(1)[0][0])
    return "".join(out)

def _read_chunks(crop, lay, engines, dbg, label=""):
    """Читает строку, раздвинутую по lay["ins"], во всех вариантах. Возвращает {номер куска: [(текст, язык)]}."""
    bounds = [-1e9] + lay["ins"] + [1e9]
    chunks = defaultdict(list)
    for k in (2, 3):
        for form in ("серый", "ч/б"):
            li, f = spaced_render(crop, lay, k, form)
            if dbg is not None: dbg.append(("img", f"{label}{form} ×{k}", li))
            for tag, fn in engines:
                try: words = fn(li)
                except Exception: continue
                per = defaultdict(list)
                for x0, x1, t in words:
                    ox0, ox1 = f(x0), f(x1)
                    c = (ox0 + ox1) / 2
                    ci = next(i for i in range(len(bounds) - 1) if bounds[i] <= c < bounds[i + 1])
                    per[ci].append((ox0, ox1, t))
                run = []
                for ci in range(len(bounds) - 1):
                    txt = _join(per.get(ci, []), lay["lh"], lay["spaces"])
                    chunks[ci].append((txt, tag)); run.append(txt)
                if dbg is not None: dbg.append(("run", f"{label}{form} ×{k}, {tag}", " · ".join(run)))
    return chunks, bounds

def spacing_needed(lay, band_lines):
    """Раздвигать строку стоит, только если Windows её оборвал: в полосе есть «чернила» заметно дальше
    прочитанных слов. И только если полоса — одна строка: на наклонном фото полоса захватывает соседнюю.
    lay — разметка spaced_layout в координатах картинки, band_lines — строки обычных прогонов в этой полосе."""
    wx = [w for l in band_lines for w in (l[4] or [(l[2], l[2], "")])]
    if not wx: return False
    lh_line = min(l[1] - l[0] for l in band_lines)
    if lay["y1"] - lay["y0"] > 1.7 * lh_line: return False
    right_gap = lay["right"] - max(w[1] for w in wx)
    left_gap = min(w[0] for w in wx) - lay["left"]
    return right_gap > 1.5 * lh_line or left_gap > 1.5 * lh_line

def spaced_read(img, y0, y1, engines, dbg=None, latin_line=False, need=None):
    """engines: [(язык, распознать(картинка) -> [(x0, x1, текст)])]. Возвращает (y0, y1, текст) или None.
    need(разметка) — нужно ли вообще раздвигать эту строку (разметка в координатах исходной картинки)."""
    hgt = y1 - y0
    a, b = max(0, int(y0 - 0.35 * hgt)), min(img.height, int(y1 + 0.35 * hgt))
    crop = img.crop((0, a, img.width, b)).convert("RGB")
    lay = spaced_layout(crop)
    if not lay or not lay["ins"]: return None
    if need is not None and not need(dict(lay, y0=a + lay["y0"], y1=a + lay["y1"])):
        if dbg is not None: dbg.append(("skip", "", ""))
        return None
    chunks, bounds = _read_chunks(crop, lay, engines, dbg)
    parts = []
    for ci in range(len(bounds) - 1):
        cands = chunks[ci]
        filled = sum(1 for tx, _ in cands if tx.strip())
        x0, x1 = max(bounds[ci], lay["left"]), min(bounds[ci + 1], lay["right"])
        inner = [g for g in lay["cgaps"] if x0 < g < x1]
        if filled * 2 < len(cands) and inner:
            # кусок пропал в большинстве прогонов (Windows не принимает смесь букв, цифр и скобок) —
            # раздвигаем его до отдельных символов и читаем ещё раз
            sub = dict(lay, left=x0, right=x1, ins=inner, margin=0,
                       spaces=[s for s in lay["spaces"] if x0 < s < x1])
            sch, sb = _read_chunks(crop, sub, engines, dbg, label=f"кусок {ci + 1} по символам, ")
            parts.append("".join(_vote(sch[i], latin_line) for i in range(len(sb) - 1)))
        else:
            parts.append(_vote(cands, latin_line))
    text = "".join(parts)
    text = text.strip().strip("|[]").strip()   # край рамки экрана
    return (a + lay["y0"], a + lay["y1"], text)

OCR_DEBUG_FILE = os.path.join(DATA_DIR, "ocr_debug.txt")

def ocr_debug(img, dbg, result):
    """Последнее распознавание текста — для разбора, если результат неполный."""
    try:
        img.save(os.path.join(DATA_DIR, "ocr_last.png"))
        with open(OCR_DEBUG_FILE, "w", encoding="utf-8") as fh:
            fh.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S}  выделение {img.width}x{img.height}\n\n")
            fh.write("ИТОГ:\n" + "\n".join("    " + l for l in result) + "\n\nПРОГОНЫ:\n" + "\n".join(dbg) + "\n")
    except Exception:
        pass

# --- основной движок: модели PP-OCRv5 (PaddleOCR) через onnxruntime ---
OCR_MODELS = next((p for p in (os.path.join(HERE, "ocr-models"), os.path.join(sys.prefix, "Lib", "ocr-models"))
                   if os.path.exists(os.path.join(p, "rec.onnx"))), None)

def ocr_chars(path):
    """Список символов из rec.yml (раздел character_dict)."""
    out, on = [], False
    for line in open(path, encoding="utf-8").read().split("\n"):
        if line.strip() == "character_dict:": on = True; continue
        if not on: continue
        m = re.match(r"\s*- (.*)$", line)
        if not m: break
        v = m.group(1)
        if len(v) >= 2 and v[0] == v[-1] == "'": v = v[1:-1].replace("''", "'")
        elif len(v) >= 2 and v[0] == v[-1] == '"': v = v[1:-1].encode().decode("unicode_escape") if "\\" in v else v[1:-1]
        out.append(v)
    return out

def ocr_components(mask):
    """Связные области маски: [[(y, x0, x1), …], …] — отрезки строк каждой области."""
    import numpy as np
    parent, runs, prev = [], [], []
    def find(a):
        while parent[a] != a: parent[a] = parent[parent[a]]; a = parent[a]
        return a
    for y in np.flatnonzero(mask.any(1)):
        d = np.diff(np.concatenate(([0], mask[y].astype(np.int8), [0])))
        cur = []
        for a, b in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)):
            i = len(parent); parent.append(i); runs.append((int(y), int(a), int(b))); cur.append(i)
            for j in prev:
                if runs[j][0] == y - 1 and runs[j][1] <= b and runs[j][2] >= a: parent[find(j)] = find(i)
        prev = cur
    g = {}
    for i in range(len(runs)): g.setdefault(find(i), []).append(runs[i])
    return list(g.values())

def ocr_tidy(s):
    """Поправки, которые видны из самого текста: 0x… и пути Windows (тонкую «\\» модель читает как скобку или черту)."""
    s = re.sub(r"(?<!\w)[0OoОо][xх](?=[0-9A-Fa-f]{2})", "0x", s.replace("…", "..."))
    s = re.sub(r"\.{4,}", "...", s)
    s = re.sub(r"(?<!\w)[ОO][0ОO]{2}(?= ?[«\"])", "ООО", s)
    s = re.sub(r"(?<!\w)[ОO](?=\d+(?!\w))", "0", s)          # «О1» → «01»
    def path(m):
        w = m.group(0)
        if not re.search(r"[\\|(){}]", w[2:]): return w
        w = w[:2] + re.sub(r"(?<=\w)[|(){}\\]{1,2}(?=\w)", r"\\", re.sub(r"^[|(){}\\]*", "", w[2:]))
        return w[:2] + "\\" + w[2:]
    return re.sub(r"(?<!\w)[A-Z]:(?!//)[\w|(){}\\][^\s:;,\"']*", path, s)

def ocr_rows(res):
    """Куски текста → строки: на одной высоте — вместе, слева направо."""
    rows = []
    for l in sorted(res, key=lambda l: (l[0] + l[1]) / 2):
        c, h = (l[0] + l[1]) / 2, l[1] - l[0]
        if rows and abs(c - sum((x[0] + x[1]) / 2 for x in rows[-1]) / len(rows[-1])) < 0.4 * h: rows[-1].append(l)
        else: rows.append([l])
    return [sorted(r, key=lambda l: l[2]) for r in rows]

def ocr_row_text(row):
    """Куски одной строки в текст: близкие — через пробел, далёкие (столбцы) — через два."""
    s = ""
    for n, l in enumerate(row):
        t = l[4]
        if n:
            gap = l[2] - row[n - 1][3]
            if gap < l[1] - l[0] and re.search(r"[—–_-]$", s) and re.match(r"[—–-] ", t):   # одно тире попало в оба куска
                s, t = re.sub(r"[—–_-]$", "—", s), t[2:]
            s += "  " if gap > 1.2 * (l[1] - l[0]) else " "
        s += t
    return s

class PaddleOcr:
    """Поиск строк (det) и чтение (rec) моделями PP-OCRv5. Работает на процессоре, без интернета."""
    def __init__(self, folder, fast=True, threads=2):
        os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")   # иначе numpy сразу берёт полгигабайта под потоки
        import numpy, onnxruntime as ort
        global np; np = numpy
        so = ort.SessionOptions(); so.log_severity_level = 3; so.intra_op_num_threads = threads   # остальное — потоками в lines()
        so.enable_cpu_mem_arena = so.enable_mem_pattern = fast   # быстрее на треть, но на снимке всего экрана — лишние 700 МБ
        so.add_session_config_entry("session.intra_op.allow_spinning", "0")                  # не жечь процессор в ожидании
        f = lambda n: ort.InferenceSession(os.path.join(folder, n), so, providers=["CPUExecutionProvider"])
        self.det, self.rec = f("det.onnx"), f("rec.onnx")
        self.chars = [""] + ocr_chars(os.path.join(folder, "rec.yml")) + [" "]
        cyr = np.array([bool(re.match(r"[\u0400-\u04FF]", c)) for c in self.chars])
        lat = np.array([c.isalpha() and not k for c, k in zip(self.chars, cyr)])
        no = np.array([c == "№" for c in self.chars])     # «№» внутри слова — это прочитанная латинская N
        self.cyr, self.lat, self.no = cyr, lat, no
        self.alien = np.array([bool(k) and not re.match(r"[А-Яа-яЁё]", c) for c, k in zip(self.chars, cyr)])   # «і», «ѕ»…
        # буквы, которые в другом алфавите ни на что не похожи: по ним язык слова виден сразу
        self.only_lat = np.array([bool(l) and c not in "aceopxykmnrtubhigABCEHKMOPTXY" for c, l in zip(self.chars, lat)])
        self.only_cyr = np.array([len(c) == 1 and c in "бджзйлфцчшщъыьэюяБГДЖИЙЛПФЦЧШЩЪЫЬЭЮЯ" for c in self.chars])

    def boxes(self, im, scale):
        """([(x0, y0, x1, y1)], наклон строк в градусах)"""
        W, H = im.size
        w, h = max(32, round(W * scale / 32) * 32), max(32, round(H * scale / 32) * 32)
        a = np.asarray(im.resize((w, h), Image.BICUBIC), np.float32)[:, :, ::-1] / 255
        a = (a - np.array([.485, .456, .406], np.float32)) / np.array([.229, .224, .225], np.float32)
        p = self.det.run(None, {"x": a.transpose(2, 0, 1)[None]})[0][0, 0]
        out, tilt = [], []
        for rs in ocr_components(p > 0.3):
            y0, y1 = rs[0][0], max(r[0] for r in rs) + 1
            x0, x1 = min(r[1] for r in rs), max(r[2] for r in rs)
            n = np.array([b - a for _, a, b in rs], np.float64); area = n.sum()
            if y1 - y0 < 3 or x1 - x0 < 3 or sum(float(p[y, a:b].sum()) for y, a, b in rs) / area < 0.6: continue
            if x1 - x0 > 4 * area / (x1 - x0):               # длинная строка — по ней виден наклон
                ys = np.array([r[0] for r in rs]); xs = np.array([(r[1] + r[2]) / 2 for r in rs])
                mx, my = (xs * n).sum() / area, (ys * n).sum() / area
                var = (((xs - mx) ** 2 + n ** 2 / 12) * n).sum()
                tilt.append((math.degrees(math.atan(((xs - mx) * (ys - my) * n).sum() / var * (H / h) / (W / w))), x1 - x0))
            d = area * 1.5 / (2 * (x1 - x0 + y1 - y0))       # расширение, как в DBPostProcess
            out.append((max(0, (x0 - d) * W / w), max(0, (y0 - d) * H / h), min(W, (x1 + d) * W / w), min(H, (y1 + d) * H / h)))
        tilt.sort(); half, acc, ang = sum(t[1] for t in tilt) / 2, 0, 0.0
        for g, wt in tilt:
            acc += wt
            if acc >= half: ang = g; break
        return out, ang

    def read(self, im, box):
        c = im.crop([round(v) for v in box])
        w = max(48, min(3200, round(c.width * 48 / max(1, c.height))))
        a = (np.asarray(c.resize((w, 48), Image.BICUBIC), np.float32)[:, :, ::-1] / 255 - .5) / .5
        p = self.rec.run(None, {"x": a.transpose(2, 0, 1)[None]})[0][0]
        k = self.one_script(p)
        v = p.max(1)
        keep = (k != 0) & (np.concatenate(([True], k[1:] != k[:-1])))
        return "".join(self.chars[i] for i in k[keep]), float(v[keep].mean()) if keep.any() else 0.0

    def one_script(self, p):
        """Лучшие символы по кадрам, но каждое слово — одним алфавитом: модель путает похожие буквы
        (Sеrvеr с русскими «е»). Слово со смесью читаем заново: только латиницей и только кириллицей —
        и берём более вероятный вариант; если буквы одинаковы на вид, решают соседние слова."""
        k = p.argmax(1); isl = self.cyr | self.lat | self.no
        at = np.flatnonzero(isl[k])
        if not len(at): return k
        # слово — буквы подряд, между которыми только пустые кадры
        words = [[at[0], at[0]]]
        for a in at[1:]:
            if (k[words[-1][1] + 1:a] == 0).all() or isl[k[words[-1][1] + 1:a]].all(): words[-1][1] = a
            else: words.append([a, a])
        lp = np.log(np.maximum(p, 1e-7)); res = []
        for a, b in words:
            q = lp[a:b + 1]; v = []
            for ban in (self.lat | self.alien | self.no, self.cyr | self.no):   # 0 — кириллица, 1 — латиница
                z = np.where(ban, -99.0, q); v.append((float(z.max(1).sum()), z.argmax(1)))
            seg, top = k[a:b + 1], q.max(1)
            own = float(np.exp(top[self.only_lat[seg]]).sum() - np.exp(top[self.only_cyr[seg]]).sum())
            res.append((a, b, 100 * own if abs(own) > 0.5 else v[1][0] - v[0][0], v))
        for n, (a, b, d, v) in enumerate(res):
            seg = k[a:b + 1]
            mixed = (self.cyr[seg].any() and self.lat[seg].any()) or self.alien[seg].any() or (self.no[seg].any() and (~self.no & isl)[seg].any())
            if abs(d) < 3:                               # не различить — как у ближайшего уверенного слова
                near = [(abs(m - n), x[2]) for m, x in enumerate(res) if abs(x[2]) >= 3]
                if mixed and near: d = min(near)[1]
                elif not mixed: continue
            elif not mixed: continue
            k[a:b + 1] = v[1 if d > 0 else 0][1]
        return k

    def lines(self, im, pad=16, workers=4, limit=2600):
        """[[(y0, y1, x0, x1, текст, уверенность), …], …] — строки сверху вниз, куски слева направо."""
        from concurrent.futures import ThreadPoolExecutor
        im = im.convert("RGB")
        q = Image.new("RGB", (im.width + 2 * pad, im.height + 2 * pad), im.getpixel((0, 0))); q.paste(im, (pad, pad))
        scale = max(0.4, min(1.5 if max(q.size) < 900 else 1.0, limit / max(q.size)))
        bs, ang = self.boxes(q, scale)
        if 0.7 < abs(ang) < 20:                              # фото под углом: выравниваем и ищем строки заново
            q = q.rotate(ang, Image.BICUBIC, expand=True, fillcolor=q.getpixel((0, 0))); bs, _ = self.boxes(q, scale)
        with ThreadPoolExecutor(workers) as ex: got = list(ex.map(lambda b: self.read(q, b), bs))
        res = [(b[1] - pad, b[3] - pad, b[0] - pad, b[2] - pad, ocr_tidy(t.strip()), c)
               for b, (t, c) in zip(bs, got) if t.strip() and c > 0.5]
        return ocr_rows(res)

_paddle = {"o": None, "t": None}
_paddle_lock = threading.Lock()

def _paddle_free():
    with _paddle_lock: _paddle["o"] = None

def run_paddle(img):
    """Строки текста. Модели держим в памяти минуту после последнего распознавания."""
    with _paddle_lock:
        if _paddle["t"]: _paddle["t"].cancel()
        if img.width * img.height > 1.5e6: rows = PaddleOcr(OCR_MODELS, fast=False).lines(img)     # большой снимок — бережём память
        else:
            o = _paddle["o"] = _paddle["o"] or PaddleOcr(OCR_MODELS)
            rows = o.lines(img)
        t = _paddle["t"] = threading.Timer(60, _paddle_free); t.daemon = True; t.start()
    out = [ocr_row_text(r) for r in rows]
    ocr_debug(img, [f"[новый движок] {x[5]:.2f}  {x[4]}" for r in rows for x in r], out)
    return out

def run_ocr(img):
    """Возвращает (строки, языки): новый движок, а если он выключен, не установлен или не сработал — встроенный."""
    if OCR_ENGINE == "new" and OCR_MODELS and OCR_LANG.lower().split("-")[0] in ("auto", "ru", "rus", "en", "eng"):
        try: return run_paddle(img), "ru+en"
        except Exception: pass                               # нет библиотек или модель не загрузилась
    return run_system_ocr(img)

def run_system_ocr(img):
    """Возвращает (строки, языки). Windows — встроенный Windows.Media.Ocr, Linux — tesseract."""
    im = img.convert("RGB")
    w, h = im.size
    if IS_WIN:
        try:
            ctypes.windll.combase.RoInitialize(1)  # этот поток — в MTA, иначе вызовы WinRT могут зависнуть
        except Exception:
            pass
        try:
            from winrt.windows.media.ocr import OcrEngine
            from winrt.windows.graphics.imaging import SoftwareBitmap, BitmapPixelFormat
            from winrt.windows.globalization import Language
        except Exception:
            raise OcrError("Не установлены модули распознавания текста Windows. Запустите install.bat ещё раз.")
        # Движки: выбранный язык (или языки профиля) + все остальные установленные — английский
        # движок надёжно читает коды из латиницы и цифр, которые русский пропускает.
        engines, tags = [], []
        def add(e):
            if e is not None and e.recognizer_language.language_tag not in tags:
                engines.append(e); tags.append(e.recognizer_language.language_tag)
        if OCR_LANG == "auto":
            add(OcrEngine.try_create_from_user_profile_languages())
        elif OcrEngine.is_language_supported(Language(OCR_LANG)):
            add(OcrEngine.try_create_from_language(Language(OCR_LANG)))
        # английский — обязательно: он надёжно читает коды из латиницы и цифр
        avail = list(OcrEngine.available_recognizer_languages)
        for l in sorted(avail, key=lambda l: (not l.language_tag.lower().startswith("en"), l.language_tag)):
            if len(engines) >= 2: break
            add(OcrEngine.try_create_from_language(l))
        if not engines:
            have = ", ".join(t for t, _ in ocr_languages()) or "нет ни одного"
            raise OcrError(f"Для языка «{OCR_LANG}» в Windows нет распознавания (установлены: {have}).\n" + OCR_INSTALL_HINT)
        mx = int(OcrEngine.max_image_dimension)

        variants = ocr_variants(im, mx)
        def to_bitmap(x):
            data = x.convert("RGBA").tobytes("raw", "BGRA")
            try:
                return SoftwareBitmap.create_copy_from_buffer(data, BitmapPixelFormat.BGRA8, x.width, x.height)
            except TypeError:
                from winrt.windows.storage.streams import Buffer
                buf = Buffer(len(data)); buf.length = len(data)
                memoryview(buf)[:] = data
                return SoftwareBitmap.create_copy_from_buffer(buf, BitmapPixelFormat.BGRA8, x.width, x.height)

        passes, primary, dbg = [], set(), []
        for x, sc, name, pad in variants:
            bmp = to_bitmap(x)
            for eng in engines:
                try:
                    res = eng.recognize_async(bmp).get()
                except Exception:
                    continue
                lines = []
                for ln in res.lines:
                    wds = [(wd.bounding_rect, wd.text) for wd in ln.words]
                    if not wds: continue
                    y0 = (min(r.y for r, _ in wds) - pad) / sc; y1 = (max(r.y + r.height for r, _ in wds) - pad) / sc
                    x0 = (min(r.x for r, _ in wds) - pad) / sc
                    words = [((r.x - pad) / sc, (r.x + r.width - pad) / sc, tx) for r, tx in wds]
                    lines.append((y0, y1, x0, ln.text, words))
                if eng is engines[0]: primary.add(len(passes))
                passes.append(lines)
                dbg.append(f"[{name}, {x.width}x{x.height}, {eng.recognizer_language.language_tag}]\n"
                           + ("\n".join("    " + l[3] for l in lines) or "    (пусто)"))
        # раздвинутые строки: полосы строк берём из обычных прогонов
        bands = []
        for ps in passes:
            for l in ps:
                for bnd in bands:
                    if min(bnd[1], l[1]) - max(bnd[0], l[0]) > 0.5 * min(bnd[1] - bnd[0], l[1] - l[0]):
                        bnd[0], bnd[1] = min(bnd[0], l[0]), max(bnd[1], l[1]); break
                else:
                    bands.append([l[0], l[1]])
        def make_reader(eng):
            def fn(li):
                res = eng.recognize_async(to_bitmap(li)).get()
                return [(wd.bounding_rect.x, wd.bounding_rect.x + wd.bounding_rect.width, wd.text)
                        for ln in res.lines for wd in ln.words]
            return fn
        readers = [(e.recognizer_language.language_tag, make_reader(e)) for e in engines]
        spaced_lines_out = []
        for bi, (y0, y1) in enumerate(sorted(bands)):
            # строка латинская, если в большинстве обычных прогонов в ней нет кириллицы
            texts = [l[3] for pi, ps in enumerate(passes) if pi in primary for l in ps
                     if min(y1, l[1]) - max(y0, l[0]) > 0.5 * min(y1 - y0, l[1] - l[0])]
            latin = bool(texts) and sum(bool(CYR.search(x)) for x in texts) <= len(texts) / 2
            # раздвигаем, только если Windows оборвал строку: в полосе есть «чернила» дальше прочитанных слов,
            # и полоса — одна строка (на наклонном фото полоса может захватить соседнюю — тогда не трогаем)
            band_lines = [l for pi, ps in enumerate(passes) if pi in primary for l in ps
                          if min(y1, l[1]) - max(y0, l[0]) > 0.5 * min(y1 - y0, l[1] - l[0])]
            need = lambda lay, bl=band_lines: spacing_needed(lay, bl)
            sdbg = []
            try:
                r = spaced_read(im, y0, y1, readers, sdbg, latin_line=latin, need=need)
            except Exception as ex:
                dbg.append(f"[раздвинуто, строка {bi + 1}: ошибка {ex}]"); continue
            if not r:
                if any(k == "skip" for k, _, _ in sdbg):
                    dbg.append(f"[раздвинуто, строка {bi + 1}: не нужно — строка прочитана целиком или их несколько]")
                continue
            for kind, name, v in sdbg:
                if kind == "img" and name == "серый ×2":
                    try: v.save(os.path.join(DATA_DIR, f"ocr_spaced_{bi}.png"))
                    except Exception: pass
            dbg.append(f"[раздвинуто, строка {bi + 1}{', латиница' if latin else ''}] → {r[2]}\n"
                       + "\n".join(f"    {n}: {v}" for kind, n, v in sdbg if kind == "run"))
            spaced_lines_out.append((r[0], r[1], 0, r[2], []))
        if spaced_lines_out:
            passes.append(spaced_lines_out)
        result = merge_ocr_passes(passes, primary)
        ocr_debug(img, dbg, result)
        return result, "+".join(tags)
    if max(w, h) < 1500:  # мелкий экранный текст читается заметно лучше после увеличения
        k = 2 if max(w, h) >= 600 else 3
        im = im.resize((w * k, h * k), Image.LANCZOS)
    if not shutil.which("tesseract"):
        raise OcrError("Распознавание текста на Linux использует tesseract: sudo apt install tesseract-ocr tesseract-ocr-rus")
    langs = [t for t, _ in ocr_languages()]
    lang = OCR_LANG if OCR_LANG != "auto" else "+".join(x for x in ("rus", "eng") if x in langs) or "eng"
    buf = io.BytesIO(); im.save(buf, "PNG")
    r = subprocess.run(["tesseract", "stdin", "stdout", "-l", lang, "--psm", "6"], input=buf.getvalue(),
                       capture_output=True, timeout=60)
    if r.returncode != 0:
        raise OcrError("tesseract: " + r.stderr.decode("utf-8", "replace").strip()[:300])
    lines = [l.rstrip() for l in r.stdout.decode("utf-8", "replace").splitlines()]
    return [l for l in lines if l.strip()], lang

def ocr_join(lines):
    return "\n".join(lines) if OCR_KEEP_LINES else " ".join(l.strip() for l in lines)


# ---------------------- скриншоты: буфер обмена и сохранение ----------------------
def shot_dir():
    return SHOT_DIR or default_shot_dir()

def default_shot_dir():
    home = os.path.expanduser("~")
    pics = os.path.join(home, "Pictures")
    if IS_WIN:
        try:  # настоящая папка «Изображения» (может быть перенесена, например в OneDrive)
            import ctypes.wintypes as wt
            buf = ctypes.create_unicode_buffer(260)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 0x27, None, 0, buf) == 0 and buf.value:  # CSIDL_MYPICTURES
                pics = buf.value
        except Exception:
            pass
    return os.path.join(pics, "Скриншоты сканера")

MONTHS = ["Январь", "Февраль", "Март", "Апрель", "Май", "Июнь", "Июль", "Август", "Сентябрь", "Октябрь",
          "Ноябрь", "Декабрь"]

MONTHS_OF = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"]
WEEKDAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]

def dated_dir(base, now=None):
    """Папка на сегодня: base\2026-11 Ноябрь\2026-11-01 (по порядку и в проводнике, и по имени)."""
    if not DATED_FOLDERS: return base
    now = now or datetime.datetime.now()
    return os.path.join(base, f"{now:%Y-%m} {MONTHS[now.month - 1]}", f"{now:%Y-%m-%d}")

def save_shot(img, folder=None):
    folder = folder or dated_dir(shot_dir())
    os.makedirs(folder, exist_ok=True)
    base = os.path.join(folder, f"Скриншот {datetime.datetime.now():%Y-%m-%d %H-%M-%S}")
    path, n = base + ".png", 2
    while os.path.exists(path):
        path, n = f"{base} ({n}).png", n + 1
    img.save(path, "PNG")
    SHOT_INDEX.kick()
    return path

def copy_image(img):
    """Картинка в буфер обмена Windows (CF_DIB + PNG). Возвращает True, если получилось."""
    if not IS_WIN:
        if shutil.which("xclip"):
            buf = io.BytesIO(); img.save(buf, "PNG")
            try:
                subprocess.run(["xclip", "-selection", "clipboard", "-t", "image/png", "-i"], input=buf.getvalue(), timeout=5)
                return True
            except Exception:
                return False
        return False
    from ctypes import wintypes
    u, k = ctypes.windll.user32, ctypes.windll.kernel32
    k.GlobalAlloc.restype = ctypes.c_void_p; k.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    k.GlobalLock.restype = ctypes.c_void_p; k.GlobalLock.argtypes = [ctypes.c_void_p]
    k.GlobalUnlock.argtypes = [ctypes.c_void_p]
    u.SetClipboardData.restype = ctypes.c_void_p; u.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
    u.OpenClipboard.argtypes = [ctypes.c_void_p]
    def put(fmt, data):
        h = k.GlobalAlloc(0x0002, len(data))  # GMEM_MOVEABLE
        p = k.GlobalLock(h); ctypes.memmove(p, data, len(data)); k.GlobalUnlock(h)
        u.SetClipboardData(fmt, h)
    bmp = io.BytesIO(); img.convert("RGB").save(bmp, "BMP")
    png = io.BytesIO(); img.save(png, "PNG")
    for _ in range(10):  # буфер может быть ненадолго занят другой программой
        if u.OpenClipboard(None): break
        time.sleep(0.05)
    else:
        return False
    try:
        u.EmptyClipboard()
        put(8, bmp.getvalue()[14:])                            # CF_DIB — без 14-байтного заголовка BMP-файла
        put(u.RegisterClipboardFormatW("PNG"), png.getvalue())  # для программ, которые берут PNG
        return True
    finally:
        u.CloseClipboard()

def open_folder(path):
    try:
        if IS_WIN: os.startfile(path)
        else: subprocess.Popen(["xdg-open", path])
    except Exception:
        pass


# ---------------------- запись экрана ----------------------
class RecError(Exception):
    pass

def ffmpeg_exe():
    """ffmpeg из комплекта (пакет imageio-ffmpeg) или установленный в системе."""
    try:
        import imageio_ffmpeg
        p = imageio_ffmpeg.get_ffmpeg_exe()
        if p and os.path.exists(p): return p
    except Exception:
        pass
    return shutil.which("ffmpeg")

def default_rec_dir():
    vids = os.path.join(os.path.expanduser("~"), "Videos")
    if IS_WIN:
        try:
            buf = ctypes.create_unicode_buffer(260)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 0x0E, None, 0, buf) == 0 and buf.value:  # CSIDL_MYVIDEO
                vids = buf.value
        except Exception:
            pass
    return os.path.join(vids, "Записи сканера")

def rec_dir():
    return REC_DIR or default_rec_dir()

def _no_window():
    return {"creationflags": 0x08000000} if IS_WIN else {}   # CREATE_NO_WINDOW: без чёрного окна консоли

def copy_files(paths):
    """Файлы в буфер обмена (CF_HDROP), как «Копировать» в проводнике: Ctrl+V вставит видео в мессенджер или папку."""
    if not IS_WIN: return False
    import struct
    from ctypes import wintypes
    u, k = ctypes.windll.user32, ctypes.windll.kernel32
    k.GlobalAlloc.restype = ctypes.c_void_p; k.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    k.GlobalLock.restype = ctypes.c_void_p; k.GlobalLock.argtypes = [ctypes.c_void_p]
    k.GlobalUnlock.argtypes = [ctypes.c_void_p]
    u.SetClipboardData.restype = ctypes.c_void_p; u.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
    u.OpenClipboard.argtypes = [ctypes.c_void_p]
    data = struct.pack("<IiiII", 20, 0, 0, 0, 1) + ("\0".join(paths) + "\0\0").encode("utf-16-le")  # DROPFILES, fWide
    for _ in range(10):
        if u.OpenClipboard(None): break
        time.sleep(0.05)
    else:
        return False
    try:
        u.EmptyClipboard()
        h = k.GlobalAlloc(0x0042, len(data))   # GMEM_MOVEABLE | GMEM_ZEROINIT
        p = k.GlobalLock(h); ctypes.memmove(p, data, len(data)); k.GlobalUnlock(h)
        return bool(u.SetClipboardData(15, h))   # CF_HDROP
    finally:
        u.CloseClipboard()

def reveal_file(path):
    """Открыть папку и выделить в ней файл."""
    try:
        if IS_WIN: subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')
        else: open_folder(os.path.dirname(path))
    except Exception:
        open_folder(os.path.dirname(path))

def fmt_duration(sec):
    sec = int(sec)
    return f"{sec // 3600}:{sec // 60 % 60:02d}:{sec % 60:02d}" if sec >= 3600 else f"{sec // 60}:{sec % 60:02d}"

def fmt_size(n):
    return f"{n / 1e6:.1f} МБ".replace(".", ",") if n >= 1e6 else f"{max(1, n // 1000)} КБ"

def _cursor_sprite():
    """Указатель мыши для кадра (mss снимает экран без курсора)."""
    k = 4
    pts = [(0, 0), (0, 17), (4.2, 13.2), (7, 19.5), (9.6, 18.4), (6.9, 12.3), (12.4, 12.3)]
    im = Image.new("RGBA", (16 * k, 23 * k), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    P = [(1.2 * k + x * k, 1.2 * k + y * k) for x, y in pts]
    d.polygon(P, fill=(0, 0, 0, 255))
    d.line(P + [P[0]], fill=(255, 255, 255, 255), width=int(1.4 * k), joint="curve")
    return im.resize((16, 23), Image.LANCZOS)

def _cursor_state():
    """(x, y, нажата левая кнопка) в координатах экрана или None."""
    if not IS_WIN: return None
    from ctypes import wintypes
    pt = wintypes.POINT()
    if not ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)): return None
    return pt.x, pt.y, bool(ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000)


class ScreenRecorder:
    """Запись области экрана: кадры mss → ffmpeg (H.264, MP4). GIF — перекодированием готового MP4 с палитрой,
    как в ShareX: так GIF получается чётким и небольшим. Пауза не попадает в запись."""
    GIF_MAX_W = 1280

    BG = (32, 34, 40)          # промежуток между областями в общем кадре

    def __init__(self, box, fps=30, fmt="mp4", cursor=True, out_dir=None, cursor_fn=None, layout="column"):
        """box — (l, t, r, b) или список таких: несколько областей пишутся в одно видео, склеенными
        столбиком или в ряд (layout)."""
        boxes = [box] if isinstance(box[0], (int, float)) else list(box)
        self.regions = [{"left": int(l), "top": int(t), "width": max(2, int(r - l)), "height": max(2, int(b - t))}
                        for l, t, r, b in boxes]
        if len(self.regions) == 1:
            m = self.regions[0]
            m["width"], m["height"] = max(16, m["width"] // 2 * 2), max(16, m["height"] // 2 * 2)   # H.264: чётные
            self.pos, self.W, self.H = [(0, 0)], m["width"], m["height"]
        else:
            self.pos, (W, H) = layout_regions([(m["width"], m["height"]) for m in self.regions], layout)
            self.W, self.H = max(16, (W + 1) // 2 * 2), max(16, (H + 1) // 2 * 2)
        self.mon = self.regions[0]
        self.fps, self.fmt, self.cursor = int(fps), fmt, cursor
        self.out_dir = out_dir or rec_dir()
        self.cursor_fn = cursor_fn or _cursor_state
        self.frames, self.paused, self.error = 0, False, None
        self.stop_ev = threading.Event()
        self.proc = self.thread = None
        self._sprite = _cursor_sprite() if cursor else None

    @property
    def duration(self):
        return self.frames / self.fps

    def start(self):
        exe = ffmpeg_exe()
        if not exe: raise RecError("Не найден ffmpeg — запись экрана недоступна (переустановите программу)")
        import tempfile
        self.tmp = os.path.join(tempfile.gettempdir(), f"dmrec-{os.getpid()}-{int(time.time() * 1000)}.mp4")
        w, h = self.W, self.H
        q = ["-preset", "ultrafast", "-crf", "16"] if self.fmt == "gif" else ["-preset", "superfast", "-crf", "23"]
        cmd = [exe, "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgra",
               "-s", f"{w}x{h}", "-r", str(self.fps), "-i", "-", "-c:v", "libx264", *q,
               "-pix_fmt", "yuv420p", "-movflags", "+faststart", self.tmp]
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                     **_no_window())
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def _draw_cursor(self, buf, w, h, mon=None):
        st = self.cursor_fn()
        if not st: return
        mon = mon or self.mon
        cx, cy, down = st[0] - mon["left"], st[1] - mon["top"], st[2]
        R = 18                                              # кружок щелчка
        x0, y0 = max(0, cx - R), max(0, cy - R)
        x1, y1 = min(w, cx + R + 1), min(h, cy + 24)
        if x1 <= x0 or y1 <= y0: return
        pw, stride = x1 - x0, w * 4
        rows = b"".join(bytes(buf[y * stride + x0 * 4: y * stride + x1 * 4]) for y in range(y0, y1))
        patch = Image.frombytes("RGBA", (pw, y1 - y0), rows, "raw", "BGRA")
        patch.putalpha(255)
        if down:
            ring = Image.new("RGBA", patch.size, (0, 0, 0, 0))
            ImageDraw.Draw(ring).ellipse((cx - x0 - 14, cy - y0 - 14, cx - x0 + 14, cy - y0 + 14),
                                         fill=(255, 214, 0, 110), outline=(255, 170, 0, 220), width=2)
            patch.alpha_composite(ring)
        layer = Image.new("RGBA", patch.size, (0, 0, 0, 0))
        layer.paste(self._sprite, (cx - x0 - 1, cy - y0 - 1))
        patch.alpha_composite(layer)
        out = patch.tobytes("raw", "BGRA")
        for i, y in enumerate(range(y0, y1)):
            buf[y * stride + x0 * 4: y * stride + x1 * 4] = out[i * pw * 4:(i + 1) * pw * 4]

    def _loop(self):
        period = 1.0 / self.fps
        w, h = self.W, self.H
        multi = len(self.regions) > 1
        blank = bytes((self.BG[2], self.BG[1], self.BG[0], 255)) * (w * h) if multi else b""
        try:
            with _MSS() as sct:
                nxt = time.perf_counter()
                while not self.stop_ev.is_set():
                    if self.paused:
                        time.sleep(0.05); nxt = time.perf_counter(); continue
                    now = time.perf_counter()
                    if now < nxt:
                        time.sleep(min(nxt - now, 0.05)); continue
                    if not multi:
                        buf = bytearray(sct.grab(self.mon).raw)
                        if self.cursor:
                            try: self._draw_cursor(buf, w, h)
                            except Exception: pass
                    else:                                   # несколько областей — в один кадр
                        buf = bytearray(blank)
                        for m, (px, py) in zip(self.regions, self.pos):
                            part = bytearray(sct.grab(m).raw)
                            mw, mh = m["width"], m["height"]
                            if self.cursor:
                                try: self._draw_cursor(part, mw, mh, m)
                                except Exception: pass
                            row = mw * 4
                            for y in range(mh):
                                o_ = ((py + y) * w + px) * 4
                                buf[o_:o_ + row] = part[y * row:(y + 1) * row]
                    # кадры, которые «положены» к этому моменту: если компьютер не успевает, кадр повторяется —
                    # длительность и скорость видео остаются настоящими
                    due = 1 + int((time.perf_counter() - nxt) / period)
                    due = min(due, self.fps)
                    data = bytes(buf)
                    for _ in range(due):
                        self.proc.stdin.write(data)
                    self.frames += due
                    nxt += due * period
        except Exception as ex:
            if not self.stop_ev.is_set():
                self.error = f"Запись прервалась: {ex}"

    def _ffmpeg_error(self):
        try: return self.proc.stderr.read().decode("utf-8", "replace").strip()[-400:]
        except Exception: return ""

    def stop(self, cancel=False):
        """Остановить и сохранить. Возвращает путь к файлу (или None при отмене). Долгое — вызывать не из окна."""
        self.stop_ev.set()
        if self.thread: self.thread.join(5)
        try: self.proc.stdin.close()
        except Exception: pass
        if cancel:
            try: self.proc.kill(); self.proc.wait(5)
            except Exception: pass
            self._cleanup(); return None
        try:
            rc = self.proc.wait(120)
        except subprocess.TimeoutExpired:
            self.proc.kill(); self._cleanup(); raise RecError("ffmpeg не ответил")
        if rc != 0 or not os.path.exists(self.tmp):
            msg = self._ffmpeg_error(); self._cleanup()
            raise RecError(self.error or f"ffmpeg: ошибка {rc}. {msg}")
        if self.frames == 0:
            self._cleanup(); raise RecError("Запись слишком короткая")
        out_dir = dated_dir(self.out_dir)
        os.makedirs(out_dir, exist_ok=True)
        base = os.path.join(out_dir, f"Запись {datetime.datetime.now():%Y-%m-%d %H-%M-%S}")
        ext = ".gif" if self.fmt == "gif" else ".mp4"
        path, n = base + ext, 2
        while os.path.exists(path):
            path, n = f"{base} ({n}){ext}", n + 1
        if self.fmt == "gif":
            fps = min(self.fps, 15)
            vf = (f"fps={fps},scale='min(iw,{self.GIF_MAX_W})':-1:flags=lanczos,split[a][b];"
                  "[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle")
            r = subprocess.run([ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-i", self.tmp, "-vf", vf,
                                "-loop", "0", path], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=600,
                               **_no_window())
            self._cleanup()
            if r.returncode != 0 or not os.path.exists(path):
                raise RecError("Не удалось сделать GIF: " + r.stderr.decode("utf-8", "replace").strip()[-300:])
        else:
            shutil.move(self.tmp, path)
        return path

    def _cleanup(self):
        try:
            if os.path.exists(self.tmp): os.remove(self.tmp)
        except Exception:
            pass


def exclude_from_capture(win):
    """Окно не попадает в снимки экрана (Windows 10 2004+): панель записи не видна в самом видео."""
    if not IS_WIN: return
    try:
        u = ctypes.windll.user32
        hwnd = u.GetAncestor(win.winfo_id(), 2)   # GA_ROOT
        u.SetWindowDisplayAffinity(hwnd, 0x11)    # WDA_EXCLUDEFROMCAPTURE
    except Exception:
        pass


class RecordingHud:
    """Рамка вокруг записываемой области и панель: время, пауза, стоп, отмена."""
    RED, AMBER = "#ff3b30", "#ffb020"

    def __init__(self, app, rec):
        self.app, self.rec = app, rec
        self.edges = []
        th, gap = 3, 2
        for m in rec.regions:                                 # рамка вокруг каждой записываемой области
            l, t, r, b = m["left"], m["top"], m["left"] + m["width"], m["top"] + m["height"]
            for x, y, w, h in ((l - gap - th, t - gap - th, r - l + 2 * (gap + th), th),
                               (l - gap - th, b + gap, r - l + 2 * (gap + th), th),
                               (l - gap - th, t - gap, th, b - t + 2 * gap),
                               (r + gap, t - gap, th, b - t + 2 * gap)):
                e = tk.Toplevel(app.root); e.overrideredirect(True); e.attributes("-topmost", True)
                e.configure(bg=self.RED); e.geometry(f"{w}x{h}{x:+d}{y:+d}")
                exclude_from_capture(e); self.edges.append(e)
        m = rec.mon
        l, t, r, b = m["left"], m["top"], m["left"] + m["width"], m["top"] + m["height"]

        p = self.panel = tk.Toplevel(app.root)
        p.overrideredirect(True); p.attributes("-topmost", True)
        bg = "#1f2530"
        fr = tk.Frame(p, bg=bg, padx=10, pady=6, highlightthickness=1, highlightbackground="#3a4352"); fr.pack()
        self.dot = tk.Label(fr, text="●", bg=bg, fg=self.RED, font=(F_UI, 12)); self.dot.pack(side="left")
        self.time = tk.Label(fr, text="0:00", bg=bg, fg="#ffffff", font=(F_MONO, 12, "bold"), width=6, anchor="w")
        self.time.pack(side="left", padx=(4, 6))
        n = len(rec.regions)
        tk.Label(fr, text=f"{rec.W}×{rec.H} · {rec.fmt.upper()}" + (f" · {n} обл." if n > 1 else ""), bg=bg, fg="#9aa4b2",
                 font=(F_UI, 9)).pack(side="left", padx=(0, 10))
        def button(text, cmd, fill="#2c3442", hover="#3a4456", fg="#ffffff"):
            b_ = tk.Label(fr, text=text, bg=fill, fg=fg, font=(F_UI, 9, "bold"), padx=10, pady=3, cursor="hand2")
            b_.pack(side="left", padx=(4, 0))
            b_.bind("<Enter>", lambda e: b_.configure(bg=hover)); b_.bind("<Leave>", lambda e: b_.configure(bg=fill))
            b_.bind("<ButtonRelease-1>", lambda e: cmd())
            return b_
        self.pause_btn = button("❚❚  Пауза", self.toggle_pause)
        self.stop_btn = button("■  Готово", lambda: app.rec_stop(), fill="#d92d20", hover="#b42318")
        button("✕", lambda: app.rec_stop(cancel=True))
        Tooltip(self.stop_btn, f"Остановить и сохранить   {hotkey_label(HOTKEY_REC)}")
        p.update_idletasks()
        pw, ph = p.winfo_reqwidth(), p.winfo_reqheight()
        with _MSS() as sct: allm = sct.monitors[0]
        sx0, sy0 = allm["left"], allm["top"]; sx1, sy1 = sx0 + allm["width"], sy0 + allm["height"]
        px = min(max(sx0 + 4, r - pw), sx1 - pw - 4)
        if b + gap + th + 8 + ph < sy1: py = b + gap + th + 8                # под областью
        elif t - gap - th - 8 - ph > sy0: py = t - gap - th - 8 - ph       # над областью
        else: py = b - ph - 12                                              # во весь экран — внутри (в кадр не попадёт)
        p.geometry(f"{px:+d}{py:+d}")
        exclude_from_capture(p)
        self.tick()

    def toggle_pause(self):
        self.rec.paused = not self.rec.paused
        col = self.AMBER if self.rec.paused else self.RED
        for e in self.edges: e.configure(bg=col)
        self.pause_btn.configure(text="▶  Продолжить" if self.rec.paused else "❚❚  Пауза")

    def tick(self):
        if not self.panel.winfo_exists(): return
        self.time.configure(text=fmt_duration(self.rec.duration))
        blink = int(time.time() * 2) % 2 == 0
        self.dot.configure(fg=self.AMBER if self.rec.paused else (self.RED if blink else "#1f2530"))
        if self.rec.error: self.app.rec_stop(); return
        self.panel.after(250, self.tick)

    def close(self):
        for w in self.edges + [self.panel]:
            try: w.destroy()
            except Exception: pass


# ---------------------- горячие клавиши ----------------------
def _parse_hotkey(spec):
    mods, key = 0, None
    for p in spec.lower().replace(" ", "").split("+"):
        if p in ("ctrl", "control"): mods |= 0x2
        elif p == "alt": mods |= 0x1
        elif p == "shift": mods |= 0x4
        elif p in ("win", "cmd", "super"): mods |= 0x8
        else: key = p
    if key is None: raise ValueError(spec)
    if len(key) == 1 and key.isalnum(): vk = ord(key.upper())
    elif key.startswith("f") and key[1:].isdigit(): vk = 0x6F + int(key[1:])
    elif key.startswith("num") and key[3:].isdigit(): vk = 0x60 + int(key[3:])
    else:
        vk = NAMED_VK[key]
    return mods, vk, key

NAMED_VK = {"space": 0x20, "insert": 0x2D, "delete": 0x2E, "home": 0x24, "end": 0x23, "pageup": 0x21,
            "pagedown": 0x22, "pause": 0x13, "printscreen": 0x2C, "scrolllock": 0x91, "`": 0xC0}
VK_NAME = {v: k for k, v in NAMED_VK.items()}
NO_MOD_OK = {"pause", "scrolllock", "insert"}  # эти клавиши можно назначать без Ctrl/Alt

def hotkey_label(spec):
    return "+".join(p.capitalize() if len(p) > 1 else p.upper() for p in spec.split("+"))

MOD_KEYSYMS = {"Control_L": "ctrl", "Control_R": "ctrl", "Alt_L": "alt", "Alt_R": "alt", "Shift_L": "shift",
               "Shift_R": "shift", "Win_L": "win", "Win_R": "win", "Super_L": "win", "Super_R": "win",
               "Meta_L": "alt", "Meta_R": "alt", "ISO_Level3_Shift": "alt"}

def key_from_event(e):
    """Имя основной клавиши из события tk. На Windows берём виртуальный код — не зависит от раскладки."""
    if IS_WIN:
        vk = e.keycode
        if 0x41 <= vk <= 0x5A or 0x30 <= vk <= 0x39: return chr(vk).lower()
        if 0x70 <= vk <= 0x87: return f"f{vk - 0x6F}"
        if 0x60 <= vk <= 0x69: return f"num{vk - 0x60}"
        return VK_NAME.get(vk)
    ks = e.keysym
    if len(ks) == 1 and ks.isascii() and ks.isalnum(): return ks.lower()
    if re.fullmatch(r"F\d{1,2}", ks): return ks.lower()
    if re.fullmatch(r"KP_\d", ks): return f"num{ks[3]}"
    return {"space": "space", "Insert": "insert", "Delete": "delete", "Home": "home", "End": "end",
            "Prior": "pageup", "Next": "pagedown", "Pause": "pause", "Scroll_Lock": "scrolllock", "grave": "`"}.get(ks)

def validate_hotkey(spec):
    """Возвращает текст ошибки или None."""
    if not spec: return "Сочетание не задано"
    mods, _, key = _parse_hotkey(spec)
    if not mods and not (key in NO_MOD_OK or key.startswith("f")):
        return f"{hotkey_label(spec)}: нужен Ctrl, Alt или Win — иначе клавиша перестанет работать в других программах"
    if mods == 0x4 and not key.startswith("f"):
        return f"{hotkey_label(spec)}: Shift с буквой мешает набору текста, добавьте Ctrl или Alt"
    return None

class HotkeyManager:
    """Глобальные горячие клавиши; можно перерегистрировать на лету (apply) и временно отключить (pause)."""
    ACTIONS = {1: "select", 2: "screen", 3: "ocr", 4: "shot", 5: "rec"}

    def __init__(self):
        self.req = queue.Queue(); self.resp = queue.Queue()
        self.listener = None
        if IS_WIN:
            self.ready = threading.Event()
            threading.Thread(target=self._win_loop, daemon=True).start()
            self.ready.wait(3)

    def _win_loop(self):
        # RegisterHotKey работает по коду клавиши — не зависит от раскладки (рус/англ).
        # Регистрировать и снимать сочетания можно только из этого потока, поэтому команды приходят через очередь.
        from ctypes import wintypes
        u, k = ctypes.windll.user32, ctypes.windll.kernel32
        msg = wintypes.MSG()
        u.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)  # создаёт очередь сообщений потока

        # Сочетания с Win часто заняты самой Windows (Win+Shift+T — листание панели задач) и через
        # RegisterHotKey не регистрируются. Для них ставим низкоуровневый хук клавиатуры, как PowerToys.
        LRESULT = ctypes.c_ssize_t
        HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        class KBD(ctypes.Structure):
            _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD), ("flags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]
        u.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
        u.CallNextHookEx.restype = LRESULT
        u.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, ctypes.c_void_p, wintypes.DWORD]
        u.SetWindowsHookExW.restype = ctypes.c_void_p
        u.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
        k.GetModuleHandleW.restype = ctypes.c_void_p
        gks = u.GetAsyncKeyState
        hook_combos = {}
        state = {"hook": None}

        def cur_mods():
            m = 0
            if gks(0x11) & 0x8000: m |= 0x2
            if gks(0x12) & 0x8000: m |= 0x1
            if gks(0x10) & 0x8000: m |= 0x4
            if gks(0x5B) & 0x8000 or gks(0x5C) & 0x8000: m |= 0x8
            return m

        def proc(n, wp, lp):
            try:
                if n == 0 and wp in (0x100, 0x104):  # WM_KEYDOWN / WM_SYSKEYDOWN
                    kb = ctypes.cast(lp, ctypes.POINTER(KBD)).contents
                    if not kb.flags & 0x10:  # не наши же синтетические нажатия
                        act = hook_combos.get((cur_mods(), kb.vkCode))
                        if act:
                            events.put((act, None))
                            u.keybd_event(0xE8, 0, 0, 0); u.keybd_event(0xE8, 0, 2, 0)  # чтобы не открылось меню «Пуск»
                            return 1
            except Exception:
                pass
            return u.CallNextHookEx(None, n, wp, lp)
        self._hookproc = HOOKPROC(proc)  # держим ссылку, иначе сборщик мусора удалит колбэк
        self.tid = k.GetCurrentThreadId()
        self.ready.set()
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            if msg.message == 0x0312:  # WM_HOTKEY
                events.put((self.ACTIONS.get(msg.wParam), None))
            elif msg.message == 0x8001:  # WM_APP+1 — новый набор сочетаний
                keys = self.req.get()
                for hid in self.ACTIONS: u.UnregisterHotKey(None, hid)
                hook_combos.clear()
                failed = []
                for hid, spec in keys.items():
                    mods, vk, _ = _parse_hotkey(spec)
                    if u.RegisterHotKey(None, hid, mods | 0x4000, vk):  # 0x4000 = MOD_NOREPEAT
                        continue
                    if mods & 0x8:  # сочетание с Win занято системой — перехватываем хуком
                        hook_combos[(mods, vk)] = self.ACTIONS[hid]
                    else:
                        failed.append(spec)
                if hook_combos and not state["hook"]:
                    state["hook"] = u.SetWindowsHookExW(13, self._hookproc, k.GetModuleHandleW(None), 0)  # WH_KEYBOARD_LL
                    if not state["hook"]:
                        failed += [s for s in keys.values() if s not in failed and _parse_hotkey(s)[0] & 0x8
                                   and (_parse_hotkey(s)[0], _parse_hotkey(s)[1]) in hook_combos]
                        hook_combos.clear()
                elif not hook_combos and state["hook"]:
                    u.UnhookWindowsHookEx(state["hook"]); state["hook"] = None
                self.resp.put(failed)

    def apply(self, keys):
        """keys = {1: "ctrl+alt+d", 2: "..."}; возвращает список сочетаний, которые занять не удалось."""
        if IS_WIN:
            self.req.put(keys)
            ctypes.windll.user32.PostThreadMessageW(self.tid, 0x8001, 0, 0)
            try: return self.resp.get(timeout=3)
            except queue.Empty: return list(keys.values())
        try:
            from pynput import keyboard
        except Exception:
            events.put(("error", "Нет pynput — горячие клавиши не работают")); return []
        if self.listener:
            try: self.listener.stop()
            except Exception: pass
            self.listener = None
        if not keys: return []
        def conv(spec):
            mods, vk, key = _parse_hotkey(spec)
            parts = [n for bit, n in ((0x2, "<ctrl>"), (0x1, "<alt>"), (0x4, "<shift>"), (0x8, "<cmd>")) if mods & bit]
            parts.append(f"<{key}>" if len(key) > 1 else key)
            return "+".join(parts)
        try:
            self.listener = keyboard.GlobalHotKeys({conv(s): (lambda a=self.ACTIONS[h]: events.put((a, None))) for h, s in keys.items()})
            self.listener.daemon = True
            self.listener.start()
            return []
        except Exception as ex:
            events.put(("error", f"Горячие клавиши недоступны: {ex}")); return list(keys.values())

    def apply_current(self):
        return self.apply({1: HOTKEY_SELECT, 2: HOTKEY_SCREEN, 3: HOTKEY_OCR, 4: HOTKEY_SHOT, 5: HOTKEY_REC})

    def pause(self):
        self.apply({})


# ---------------------- значок ----------------------
def make_icon(size=64, rec=False, small=None):
    """Уголок кода DataMatrix на бирюзовом. small — упрощённый рисунок для мелких размеров (трей, заголовок окна)."""
    if small is None: small = size <= 32
    n = max(256, size * 4); s = n / 1024
    box = lambda x, y, x1, y1: (x * s, y * s, x1 * s, y1 * s)
    ramp = Image.linear_gradient("L").resize((n * 2, n * 2)).rotate(35, Image.BICUBIC).crop((n // 2, n // 2, n // 2 + n, n // 2 + n))
    fill = Image.composite(Image.new("RGB", (n, n), "#0a7f8f"), Image.new("RGB", (n, n), "#00b894"), ramp)
    mask = Image.new("L", (n, n)); ImageDraw.Draw(mask).rounded_rectangle(box(24, 24, 1000, 1000), 230 * s, fill=255)
    ico = Image.new("RGBA", (n, n), (0, 0, 0, 0)); ico.paste(fill, (0, 0), mask); d = ImageDraw.Draw(ico)
    d.rounded_rectangle(box(230, 220, 350, 804), 40 * s, fill="white")
    d.rounded_rectangle(box(230, 684, 804, 804), 40 * s, fill="white")
    dots, a = ([(664, 240), (440, 464), (664, 464)], 140) if small else ([(430, 230), (680, 230), (555, 380), (430, 530), (680, 530)], 124)
    for x, y in dots: d.rounded_rectangle(box(x, y, x + a, y + a), 30 * s, fill="white")
    if rec:   # идёт запись — красная точка в углу
        d.ellipse(box(544, 544, 1008, 1008), fill=(255, 59, 48), outline="white", width=max(1, int(48 * s)))
    return ico.resize((size, size), Image.LANCZOS)


# ---------------------- окно результатов ----------------------
class ResultsWindow:
    """Главное окно: слева меню, сверху четыре действия, ниже — карточка на каждое сканирование, новые сверху."""

    def __init__(self, app):
        self.app = app
        self.shot_day = self.log_day = None                  # какой день открыт на страницах «Скриншоты» и «Журнал»
        self.settings_tab = "keys"
        self.shot_find = self.log_find = ""                                   # что ищут в журнале — не теряется при смене дня
        self.all_codes, self.cards, self.records = [], [], []   # records — чтобы собрать карточки заново в другой теме
        w = self.win = tk.Toplevel(app.root)
        w.title(APP_TITLE)
        w.minsize(760, 420)
        sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
        W, H = min(1120, sw - 80), min(760, sh - 120)
        w.geometry(f"{W}x{H}+{sw - W - 40}+{max(20, (sh - H) // 2 - 20)}")
        w.protocol("WM_DELETE_WINDOW", self.hide)  # крестик прячет окно, сканер остаётся в трее
        w.bind("<Escape>", lambda e: self.hide())
        try:
            self._icon = [ImageTk.PhotoImage(make_icon(z)) for z in (16, 24, 32, 48, 64)]   # заголовок окна, панель задач
            w.iconphoto(False, *self._icon)
        except Exception:
            pass
        w.bind_all("<MouseWheel>", self._wheel)
        w.bind_all("<Button-4>", lambda e: self.scroller and self.scroller.wheel(-3))
        w.bind_all("<Button-5>", lambda e: self.scroller and self.scroller.wheel(3))
        self.page = "results"
        self.build()
        w.withdraw()

    def build(self):
        w = self.win
        w.configure(bg=C["bg"])
        side = tk.Frame(w, bg=C["side"], width=196, padx=12, pady=16); side.pack(side="left", fill="y"); side.pack_propagate(False)
        tk.Frame(w, bg=C["line"], width=1).pack(side="left", fill="y")
        head = tk.Frame(side, bg=C["side"]); head.pack(fill="x", pady=(0, 14))
        self._logo = ImageTk.PhotoImage(make_icon(28))
        tk.Label(head, image=self._logo, bg=C["side"]).pack(side="left", padx=(4, 8))
        tk.Label(head, text="Сканер", bg=C["side"], fg=C["ink"], font=(F_UI, 14, "bold")).pack(side="left")
        self.navs = {}
        for key, icon, label in (("results", "ocr", "Результаты"), ("journal", "journal", "Журнал"), ("shots", "image", "Скриншоты"),
                                 ("settings", "gear", "Настройки")):
            b = Tile(side, lambda k=key: self.show_page(k), icon=icon, text=label, width=170, height=38, style="nav", font_size=10)
            b.pack(pady=2); self.navs[key] = b
        ver = tk.Label(side, text=f"Версия {APP_VERSION}  ▾", bg=C["side"], fg=C["muted"], font=(F_UI, 8), cursor="hand2")
        ver.pack(side="bottom", anchor="w", padx=8)
        ver.bind("<Button-1>", lambda e: popup(ver, [("Проверить обновления", "", lambda: self.app.check_updates(manual=True)),
                                                     ("Обновить из файла…", "", self.app.update_from_file), None,
                                                     ("Страница программы", "", open_update_page)]))
        self.upd_box = tk.Frame(side, bg=C["side"]); self.upd_box.pack(side="bottom", fill="x")
        self.refresh_update()
        Tile(side, lambda: events.put(("quit", None)), icon="exit", text="Выход", width=170, height=38, style="nav",
             font_size=10).pack(side="bottom", pady=(6, 8))
        row = tk.Frame(side, bg=C["side"]); row.pack(side="bottom", fill="x", padx=4)
        tk.Label(row, text="Тема", bg=C["side"], fg=C["muted"], font=(F_UI, 9)).pack(side="left", padx=(4, 8))
        for name, th in THEMES.items():
            col = {"dark": "#24304a", "light": "#ffffff", "hacker": "#0c7a42"}[name]
            b = Tile(row, lambda n=name: self.app.set_theme(n), width=30, height=30, tip=th["title"],
                     icon=lambda ic, on, cc=col, n=name: swatch_photo(cc, n == CUR["theme"]))
            b.pack(side="left")

        self.main = tk.Frame(w, bg=C["bg"], padx=20, pady=16); self.main.pack(side="left", fill="both", expand=True)
        self.pages = {k: tk.Frame(self.main, bg=C["bg"]) for k in self.navs}
        p = self.pages["results"]
        big = tk.Frame(p, bg=C["bg"]); big.pack(fill="x")
        self.acts = {}
        for i, (act, icon, title) in enumerate((("shot", "shot", "Скриншот"), ("ocr", "text", "Текст"), ("select", "code", "Код"),
                                                ("rec", "video", "Видео"))):
            c = ActionCard(big, lambda a=act: events.put((a, None)), icon, title, primary=act == "shot", mark=act == "select")
            c.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 10, 0)); big.columnconfigure(i, weight=1, uniform="a")
            self.acts[act] = c
        bar = tk.Frame(p, bg=C["bg"]); bar.pack(fill="x", pady=(12, 10))
        self.b_screen = self.btn(bar, "Весь экран", lambda: events.put(("screen", None)), small=True); self.b_screen.pack(side="left")
        self.btn(bar, "Очистить", self.clear, small=True).pack(side="right")
        self.btn(bar, "Копировать все коды", self.copy_all, small=True).pack(side="right", padx=(0, 6))
        self.feed_box = Scroller(p); self.feed_box.pack(fill="both", expand=True)
        self.cv, self.feed = self.feed_box.cv, self.feed_box.inner
        self.empty = tk.Label(self.feed, bg=C["bg"], fg=C["muted"], font=(F_UI, 10), justify="left")
        self.empty.pack(anchor="w", pady=20)
        self.refresh_labels()
        self.toast_lbl = tk.Label(w, bg=C["ink"], fg=C["bg"], font=(F_UI, 10), padx=12, pady=5)
        self.show_page(self.page)
        title_theme(w)

    def refresh_update(self):
        """Кнопка «Обновить до …» — видна, только когда вышла новая версия."""
        for ch in self.upd_box.winfo_children(): ch.destroy()
        info = self.app.update_info
        if info:
            busy = self.app.updating
            b = Tile(self.upd_box, self.app.install_update, text="Скачиваю…" if busy else f"Обновить до {info['ver']}",
                     width=170, height=38, style="primary", font_size=10)
            b.pack(pady=(0, 8)); b.set(enabled=not busy)
        else: tk.Frame(self.upd_box, bg=C["side"], height=1).pack()

    def rebuild(self):
        """Собрать окно заново (сменилась тема); карточки остаются."""
        if getattr(self, "_flash_job", None): self.win.after_cancel(self._flash_job); self._flash_job = None
        dlg, self.app.settings_dlg = self.app.settings_dlg, None
        typed = dlg.state() if dlg and dlg.dirty() else None
        if dlg: dlg.leave()
        for ch in self.win.winfo_children(): ch.destroy()
        self.cards = []
        self.build()
        if typed: self.open_page("settings"); self.app.settings_dlg.restore(typed)
        for rec in reversed(self.records): self._draw(rec)
        self.cv.yview_moveto(0)

    def show_page(self, key):
        self.page = key
        for k, b in self.navs.items(): b.set(selected=k == key)
        for k, fr in self.pages.items():
            if k != key: fr.pack_forget()
        dlg = self.app.settings_dlg
        if dlg and key != "settings": dlg.leave()
        self.open_page(key)
        self.pages[key].pack(fill="both", expand=True)

    def open_page(self, key):
        """Наполнить страницу. Настройки с несохранёнными изменениями остаются как были."""
        dlg = self.app.settings_dlg
        self.scroller = self.feed_box if key == "results" else None
        if key == "results": return
        if not (key == "settings" and dlg and dlg.dirty()):
            for ch in self.pages[key].winfo_children(): ch.destroy()
            if key == "settings": self.app.settings_dlg = SettingsPage(self.app, self.pages[key])
            else: (self.fill_journal if key == "journal" else self.fill_shots)(self.pages[key])
        if key == "settings": self.scroller = self.app.settings_dlg.scroller

    def _page_head(self, p, title, *buttons):
        top = tk.Frame(p, bg=C["bg"]); top.pack(fill="x", pady=(0, 12))
        tk.Label(top, text=title, bg=C["bg"], fg=C["ink"], font=(F_UI, 15, "bold")).pack(side="left")
        for text, cmd in buttons: self.btn(top, text, cmd, small=True).pack(side="right", padx=(6, 0))
        return top

    def fill_journal(self, p):
        """Журнал распознанных кодов: новые сверху, поиск по любому куску."""
        shown = {"rows": []}
        def excel():
            from tkinter import filedialog
            if not shown["rows"]: self.flash("Выгружать нечего"); return
            path = filedialog.asksaveasfilename(parent=self.win, title="Журнал в Excel", defaultextension=".xlsx", filetypes=[("Книга Excel", "*.xlsx")],
                                                initialfile=f"Коды {self.log_day or datetime.date.today()}.xlsx")
            if not path: return
            try: journal_xlsx(path, shown["rows"])
            except OSError as ex: self.flash(f"Не сохранено: {ex.strerror or ex}"); return      # например, книга открыта в Excel
            self.flash(f"Сохранено записей: {len(shown['rows'])}"); reveal_file(path)
        self._page_head(p, "Журнал", ("Открыть файлом", open_history), ("В Excel", excel), ("Обновить", lambda: self.show_page("journal")))
        lines = history_lines(); days, by_day = {}, {}
        for l in lines:
            k = l[:10]
            if k not in by_day:
                try: by_day[k] = datetime.date.fromisoformat(k)
                except ValueError: by_day[k] = None          # строку правили руками — видна в «Все даты»
            if by_day[k]: days[by_day[k]] = days.get(by_day[k], 0) + 1
        day = self.log_day = self.log_day if self.log_day in days else None
        def go(d): self.log_day = d; self.show_page("journal")
        if days: self.date_bar(p, dict(sorted(days.items(), reverse=True)), day, go)
        if day: lines = [l for l in lines if by_day[l[:10]] == day]
        find = tk.StringVar(value=self.log_find)
        ent = tk.Entry(p, textvariable=find, font=(F_UI, 11), relief="flat", bg=C["raw"], fg=C["ink"], highlightthickness=1,
                       highlightbackground=C["line"], highlightcolor=C["accent"])
        entry_clipboard(ent)
        note = tk.Label(p, bg=C["bg"], fg=C["muted"], font=(F_UI, 9), anchor="w"); note.pack(fill="x", pady=(0, 4))
        ent.pack(fill="x", ipady=6, pady=(0, 10))
        txt = tk.Text(p, bg=C["surf"], fg=C["ink"], font=(F_MONO, 10), relief="flat", wrap="char", padx=12, pady=10, spacing3=5,
                      highlightthickness=1, highlightbackground=C["line"])
        txt.pack(fill="both", expand=True); self.make_copyable(txt)
        def fill(*_):
            self.log_find = find.get(); q = self.log_find.strip().lower()
            rows = shown["rows"] = [l for l in lines if q in l.lower()]; total = len(rows); rows = rows[:1000]     # больше — окно задумается
            txt.configure(state="normal"); txt.delete("1.0", "end"); txt.insert("1.0", "\n".join(rows)); txt.configure(state="disabled")
            note.configure(text=("Поиск за этот день. " if day else "Поиск по всему журналу. ") + (
                f"Найдено записей: {total}" + (", показаны последние 1000" if total > 1000 else "")) if lines
                else "Журнал пока пуст: сюда попадают распознанные коды. Скриншоты и текст не пишутся.")
        find.trace_add("write", fill); fill()

    def date_bar(self, p, days, day, go, hint=""):
        """Стрелки по дням, кнопка с календарём и «Все даты». days: {дата: сколько}, новые первыми; day — открытый или None."""
        order = list(days); at = order.index(day) if day else -1
        bar = tk.Frame(p, bg=C["bg"]); bar.pack(fill="x", pady=(0, 10))
        older = self.btn(bar, "‹", lambda: go(order[at + 1]), small=True); older.pack(side="left"); older.set(enabled=at + 1 < len(order))
        pick = self.btn(bar, (f"{day_title(day)}  ·  {days[day]}" if day else "Все даты") + "  ▾", lambda: DayPicker(pick, days, day, go), small=True)
        pick.pack(side="left", padx=6)
        newer = self.btn(bar, "›", lambda: go(order[at - 1]), small=True); newer.pack(side="left"); newer.set(enabled=at > 0)
        if day: self.btn(bar, "Все даты", lambda: go(None), small=True).pack(side="left", padx=(6, 0))
        if hint: tk.Label(bar, text=hint, bg=C["bg"], fg=C["muted"], font=(F_UI, 9)).pack(side="right")

    def fill_shots(self, p):
        """Последние сохранённые скриншоты плиткой."""
        self._page_head(p, "Скриншоты", ("Открыть папку", lambda: (os.makedirs(shot_dir(), exist_ok=True), open_folder(shot_dir()))),
                        ("Обновить", lambda: self.show_page("shots")))
        if not SHOT_AUTOSAVE:
            row = tk.Frame(p, bg=C["accent_soft"], padx=12, pady=8); row.pack(fill="x", pady=(0, 10))
            tk.Label(row, text="Здесь видны только сохранённые скриншоты. Скопированные в папку не попадают.", bg=C["accent_soft"], fg=C["ink"],
                     font=(F_UI, 9)).pack(side="left")
            self.btn(row, "Сохранять все", lambda: (save_settings({"SHOT_AUTOSAVE": True}), self.show_page("shots")), small=True).pack(side="right")
        shots = saved_shots()
        if not shots:
            tk.Label(p, text="Пока пусто. Сделайте скриншот и нажмите «Сохранить».", bg=C["bg"], fg=C["muted"], font=(F_UI, 10)).pack(anchor="w", pady=20)
            return
        days = {}                                            # день → сколько снимков; новые дни первыми
        for when, _ in shots: days[when.date()] = days.get(when.date(), 0) + 1
        day = self.shot_day = self.shot_day if self.shot_day in days else None
        def go(d): self.shot_day = d; self.show_page("shots")
        self.date_bar(p, days, day, go, "Двойной щелчок — открыть файл, один — меню")
        mine = [f for when, f in shots if not day or when.date() == day]
        find = note = None
        if OCR_MODELS and SHOT_SEARCH:
            row = tk.Frame(p, bg=C["bg"]); row.pack(fill="x", pady=(0, 10))
            find = tk.StringVar(value=self.shot_find)
            ent = tk.Entry(row, textvariable=find, font=(F_UI, 11), relief="flat", bg=C["raw"], fg=C["ink"], highlightthickness=1,
                           highlightbackground=C["line"], highlightcolor=C["accent"])
            entry_clipboard(ent); ent.pack(side="left", fill="x", expand=True, ipady=5)
            note = tk.Label(row, bg=C["bg"], fg=C["muted"], font=(F_UI, 9), width=34, anchor="e"); note.pack(side="right")
        elif OCR_MODELS:
            row = tk.Frame(p, bg=C["accent_soft"], padx=12, pady=8); row.pack(fill="x", pady=(0, 10))
            tk.Label(row, text="Поиск по тексту на снимках: прочитаю их в фоне, на этом компьютере.", bg=C["accent_soft"],
                     fg=C["ink"], font=(F_UI, 9)).pack(side="left")
            self.btn(row, "Включить поиск", lambda: (save_settings({"SHOT_SEARCH": True}), SHOT_INDEX.kick(), self.show_page("shots")),
                     small=True).pack(side="right")
        self.scroller = box = Scroller(p); box.pack(fill="both", expand=True)
        for i in range(3): box.inner.columnconfigure(i, weight=1, uniform="s")
        st = {"run": 0, "files": None, "job": None}
        def look():
            """Показать найденное; вызывается при вводе и пока снимки ещё читаются."""
            if not box.winfo_exists(): return
            st["job"] = None; q = find.get().strip() if find else ""; self.shot_find = q; hits = 0
            if q:
                ok = SHOT_INDEX.search(q); files = [f for f in mine if f in ok]; hits = len(files); files = files[:60]
            else: files = mine if day else mine[:30]         # без выбора дня — только последние
            if note:
                left = SHOT_INDEX.left
                note.configure(text="  ·  ".join(([f"найдено: {hits}" + (", показаны 60" if hits > 60 else "")] if q else [])
                                                 + ([f"читаю снимки, осталось {left}"] if left else [] if q else ["слова со снимка"])))
                if left or SHOT_INDEX.thread: st["job"] = box.after(1500, look)
            if files == st["files"]: return
            st["files"] = files; st["run"] += 1
            for ch in box.inner.winfo_children(): ch.destroy()
            box.cv.yview_moveto(0); cell(0, st["run"], files)
        def typed(*_):
            if st["job"]: box.after_cancel(st["job"])
            st["job"] = box.after(250, look)
        def cell(i, run, files):
            if not box.winfo_exists() or run != st["run"] or i >= len(files): return
            path = files[i]
            try:
                with Image.open(path) as im: th = im.convert("RGB")
                size = th.size; th.thumbnail((250, 150))
            except Exception:
                box.after(1, lambda: cell(i + 1, run, files)); return
            c = tk.Frame(box.inner, bg=C["surf"], highlightthickness=1, highlightbackground=C["line"], cursor="hand2", padx=8, pady=8)
            c.grid(row=i // 3, column=i % 3, sticky="nsew", padx=(0, 10), pady=(0, 10))
            ph = ImageTk.PhotoImage(th); a = tk.Label(c, image=ph, bg=C["surf"], height=150); a.image = ph; a.pack(fill="x")
            when = datetime.datetime.fromtimestamp(os.path.getmtime(path))
            b = tk.Label(c, text=f"{when:%d.%m.%Y %H:%M}  ·  {size[0]}×{size[1]}", bg=C["surf"], fg=C["muted"], font=(F_UI, 8)); b.pack(pady=(6, 0))
            self.click_or_double((c, a, b), lambda: self.shot_menu(c, path), lambda: open_file(path))
            box.after(1, lambda: cell(i + 1, run, files))  # по одному — окно не замирает
        if find: find.trace_add("write", typed); SHOT_INDEX.kick()
        look()

    def click_or_double(self, widgets, one, two):
        """Один щелчок — one, двойной — two. Меню ждёт треть секунды: вдруг щелчок окажется двойным."""
        st = {"job": None, "skip": False}
        def stop():
            if st["job"]: self.win.after_cancel(st["job"]); st["job"] = None
        def fire():
            st["job"] = None
            if widgets[0].winfo_exists(): one()
        def up(_):
            if st["skip"]: st["skip"] = False; return        # это отпускание после двойного
            stop(); st["job"] = self.win.after(330, fire)
        def dbl(_): stop(); st["skip"] = True; two()
        for x in widgets:
            x.bind("<ButtonRelease-1>", up); x.bind("<Double-Button-1>", dbl); x.bind("<ButtonRelease-3>", lambda e: (stop(), one()))

    def shot_menu(self, widget, path):
        def load():
            with Image.open(path) as im: return im.convert("RGB")
        def run(fn):
            try: fn()
            except Exception as ex: self.flash(f"Не получилось: {ex}")
        popup(widget, [("Открыть", "двойной щелчок", lambda: run(lambda: open_file(path))),
                       ("Копировать", "", lambda: run(lambda: self.flash("Скопировано" if copy_image(load()) else "Не удалось скопировать"))),
                       ("Открыть в редакторе", "", lambda: run(lambda: ShotEditor(self.app, load()))),
                       ("Закрепить поверх окон", "", lambda: run(lambda: PinWindow(self.app, load(), widget.winfo_rootx(), widget.winfo_rooty()))),
                       None, ("Показать в папке", "", lambda: reveal_file(path))])

    def refresh_labels(self):
        for act, spec in (("shot", HOTKEY_SHOT), ("ocr", HOTKEY_OCR), ("select", HOTKEY_SELECT), ("rec", HOTKEY_REC)):
            self.acts[act].set_key(hotkey_label(spec))
        self.b_screen.set_text(f"Коды со всего экрана   {hotkey_label(HOTKEY_SCREEN)}")
        self.empty.configure(text=f"{hotkey_label(HOTKEY_SELECT)} — обведите мышью DataMatrix, QR или штрихкод: код сразу попадёт в буфер обмена.\n"
                                  f"{hotkey_label(HOTKEY_OCR)} — обведите любой текст на экране: он будет распознан и скопирован.\n"
                                  f"{hotkey_label(HOTKEY_SHOT)} — скриншот: закрепить поверх всех окон, скопировать или сохранить.\n"
                                  f"{hotkey_label(HOTKEY_REC)} — запись экрана: обведите область, запишется видео MP4 или GIF.\n"
                                  f"Здесь появится разбор. Сочетания клавиш меняются в «Настройках».")

    # --- служебное ---
    def btn(self, parent, text, cmd, primary=False, small=False):
        return Tile(parent, cmd, text=text, height=30 if small else 36, style="primary" if primary else "outline", font_size=9 if small else 10)

    def _wheel(self, e):
        if str(e.widget).startswith(str(self.win)):
            if self.scroller and not isinstance(e.widget, tk.Text): self.scroller.wheel(int(-e.delta / 40))
            elif self.scroller and self.page == "results": self.scroller.wheel(int(-e.delta / 40))

    def flash(self, text):
        t = self.toast_lbl
        t.configure(text=text)
        t.place(relx=0.5, rely=1.0, y=-18, anchor="s")
        t.lift()
        if getattr(self, "_flash_job", None): self.win.after_cancel(self._flash_job)
        self._flash_job = self.win.after(1500, t.place_forget)

    def copy(self, text, note="Скопировано"):
        self.app.set_clipboard(text)
        self.flash(note)

    def show(self):
        w = self.win
        if w.state() == "withdrawn": w.deiconify()
        w.lift()
        w.attributes("-topmost", True)
        w.after(300, lambda: w.attributes("-topmost", False))

    def hide(self):
        if self.app.settings_dlg: self.app.settings_dlg.leave()
        self.win.withdraw()

    def clear(self):
        for c in self.cards: c.destroy()
        self.cards.clear(); self.all_codes.clear(); self.records.clear()
        self.empty.pack(anchor="w", pady=20)

    def copy_all(self):
        if not self.all_codes:
            self.flash("Пока нечего копировать"); return
        self.copy("\n".join(for_clipboard(t) for t in self.all_codes), f"Скопировано кодов: {len(self.all_codes)}")

    # --- карточка ---
    def add(self, img, codes, scale, source, dotted=False, seen=None):
        # картинка с обводкой найденных кодов
        th = img.convert("RGB").copy()
        off = (0, 0)
        if codes:  # большой скриншот с маленьким кодом — показываем участок вокруг кода
            xs = [pt.x / scale for b in codes for pt in (b.position.top_left, b.position.top_right, b.position.bottom_right, b.position.bottom_left)]
            ys = [pt.y / scale for b in codes for pt in (b.position.top_left, b.position.top_right, b.position.bottom_right, b.position.bottom_left)]
            bw, bh = max(xs) - min(xs), max(ys) - min(ys)
            if bw * bh < 0.2 * th.width * th.height:
                m = max(bw, bh) * 0.5 + 10
                box = (int(max(0, min(xs) - m)), int(max(0, min(ys) - m)), int(min(th.width, max(xs) + m)), int(min(th.height, max(ys) + m)))
                th = th.crop(box); off = box[:2]
        if codes:
            d = ImageDraw.Draw(th)
            lw = max(2, th.width // 100)
            for i, b in enumerate(codes):
                p = b.position
                pts = [(pt.x / scale - off[0], pt.y / scale - off[1]) for pt in (p.top_left, p.top_right, p.bottom_right, p.bottom_left)]
                col = (23, 121, 74) if is_gs1(b) or not fields_dict(b.text) else (180, 35, 44)
                d.line(pts + [pts[0]], fill=col, width=lw)
        th.thumbnail((170, 200))
        self.all_codes.extend(b.text for b in codes)
        self._remember({"kind": "codes", "th": th, "size": img.size, "at": datetime.datetime.now(), "source": source, "codes": codes,
                        "dotted": dotted, "seen": seen or []})

    def _remember(self, rec):
        self.records.insert(0, rec); del self.records[MAX_CARDS:]
        if self.page != "results": self.show_page("results")
        self._draw(rec); self.cv.yview_moveto(0)

    def _draw(self, rec):
        card = self._new_card()
        left = tk.Frame(card, bg=C["raw"], padx=10, pady=10, width=190)
        left.pack(side="left", fill="y")
        ph = ImageTk.PhotoImage(rec["th"])
        lb = tk.Label(left, image=ph, bg=C["raw"]); lb.image = ph
        lb.pack()
        tk.Label(left, text=f"{rec['source']}\n{rec['at']:%H:%M:%S}  ·  {rec['size'][0]}×{rec['size'][1]}",
                 bg=C["raw"], fg=C["muted"], font=(F_MONO, 8), justify="center").pack(pady=(6, 0))
        body = tk.Frame(card, bg=C["surf"], padx=14, pady=12)
        body.pack(side="left", fill="both", expand=True)
        if rec["kind"] == "text": self._text_body(body, rec["lines"], rec["lang"], rec["err"])
        else: self._codes_body(body, rec["codes"], rec["dotted"], rec["seen"])

    def _codes_body(self, body, codes, dotted, seen=()):
        st = tk.Frame(body, bg=C["surf"]); st.pack(fill="x")
        if codes:
            self.pill(st, f"найдено: {len(codes)}", "ok")
            g = sum(is_gs1(b) for b in codes)
            ng = sum((not is_gs1(b)) and bool(fields_dict(b.text)) for b in codes)
            if g: self.pill(st, f"GS1: {g}", "ok")
            if ng: self.pill(st, f"не GS1: {ng}", "bad")
            if dotted: self.pill(st, "точечная маркировка", "acc")
            if any(getattr(b, "recovered", False) for b in codes): self.pill(st, "изогнутый код — сетка восстановлена", "acc")
        else:
            self.pill(st, "код не найден", "bad")
            tk.Label(body, bg=C["surf"], fg=C["muted"], font=(F_UI, 10), justify="left", anchor="w", wraplength=520,
                     text="Обведите код плотнее, без лишнего фона и бликов. "
                          + ("Сейчас читается только DataMatrix — для штрихкодов и QR включите «Все коды» в настройках." if SCAN_FORMATS == "dm" else "")
                     ).pack(fill="x", pady=(8, 0))

        old = [(b, x) for b, x in zip(codes, seen) if x]
        if old:
            self.pill(st, f"уже был: {len(old)}" if len(codes) > 1 else "уже был", "gs")
            for b, (n, at) in old[:5]:
                tk.Label(body, text=(f"…{b.text[-24:]}  " if len(codes) > 1 else "") + f"Этот код уже сканировали: последний раз {at[8:10]}.{at[5:7]}.{at[:4]} в {at[11:16]}, всего раз: {n}",
                         bg=C["surf"], fg=C["gs"], font=(F_UI, 10), anchor="w", justify="left", wraplength=560).pack(fill="x", pady=(8, 0))
        for n, b in enumerate(codes):
            self.code_block(body, b, first=(n == 0))

    def _new_card(self):
        self.empty.pack_forget()
        card = tk.Frame(self.feed, bg=C["surf"], highlightthickness=1, highlightbackground=C["line"])
        if self.cards: card.pack(fill="x", pady=(0, 12), before=self.cards[0])
        else: card.pack(fill="x", pady=(0, 12))
        self.cards.insert(0, card)
        while len(self.cards) > MAX_CARDS:
            self.cards.pop().destroy()
        return card

    def add_text(self, img, lines, lang, err, source):
        """Карточка распознанного текста: превью, текст (можно поправить перед копированием), кнопки."""
        th = img.convert("RGB").copy(); th.thumbnail((170, 200))
        self._remember({"kind": "text", "th": th, "size": img.size, "at": datetime.datetime.now(), "source": source, "lines": lines,
                        "lang": lang, "err": err})

    def _text_body(self, body, lines, lang, err):
        st = tk.Frame(body, bg=C["surf"]); st.pack(fill="x")
        self.pill(st, "текст", "acc")
        if err:
            self.pill(st, "ошибка", "bad")
            tk.Label(body, text=err, bg=C["surf"], fg=C["ink"], font=(F_UI, 9), justify="left", anchor="w",
                     wraplength=560).pack(fill="x", pady=(8, 0))
            return
        if not lines:
            self.pill(st, "текст не найден", "bad")
            tk.Label(body, text="Обведите область с текстом плотнее. Очень мелкий или стилизованный текст может не читаться.",
                     bg=C["surf"], fg=C["muted"], font=(F_UI, 10), justify="left", anchor="w", wraplength=560).pack(fill="x", pady=(8, 0))
            return
        self.pill(st, f"строк: {len(lines)}", "ok")
        if lang: self.pill(st, f"язык: {lang}", "")
        txt = tk.Text(body, bg=C["raw"], fg=C["ink"], font=(F_UI, 10), relief="flat", wrap="word", padx=9, pady=7,
                      height=min(len(lines), 14), highlightthickness=1, highlightbackground=C["raw"],
                      highlightcolor=C["accent"], insertbackground=C["ink"], undo=True)
        txt.insert("1.0", "\n".join(lines))
        txt.pack(fill="x", pady=(10, 8))
        def fit(_=None):
            try:
                n = txt.count("1.0", "end", "displaylines"); n = n[0] if isinstance(n, tuple) else n
                txt.configure(height=max(1, min(n or 1, 16)))
            except Exception: pass
        txt.bind("<Configure>", fit); txt.after_idle(fit)
        tk.Label(body, text="Выделите мышью нужную часть и нажмите Ctrl+C или «Копировать выделенное». "
                            "Правая кнопка — меню. Текст можно поправить перед копированием.",
                 bg=C["surf"], fg=C["muted"], font=(F_UI, 8), anchor="w", justify="left", wraplength=560).pack(fill="x")
        sel_text = self.make_copyable(txt, editable=True)
        act = tk.Frame(body, bg=C["surf"]); act.pack(fill="x", pady=(8, 0))
        def copy_main():
            s, part = sel_text()
            self.copy(s, "Скопировано выделенное" if part else "Скопировано всё")
        def copy_one_line():
            s, part = sel_text()
            self.copy(" ".join(l.strip() for l in s.splitlines() if l.strip()), "Скопировано одной строкой")
        b_main = self.btn(act, "Копировать всё", copy_main, small=True); b_main.pack(side="left")
        self.btn(act, "Одной строкой", copy_one_line, small=True).pack(side="left", padx=(6, 0))
        def on_sel(_=None):
            try: part = bool(txt.tag_ranges("sel"))
            except Exception: part = False
            b_main.set_text("Копировать выделенное" if part else "Копировать всё")
        txt.bind("<<Selection>>", on_sel)

    # --- копирование части текста ---
    # Ctrl+C/A/X/V по коду клавиши — работают и в русской раскладке (в Tk по умолчанию — только в английской)
    KEYS_WIN = {67: "copy", 65: "all", 88: "cut", 86: "paste"}
    KEYS_SYM = {"c": "copy", "cyrillic_es": "copy", "a": "all", "cyrillic_ef": "all",
                "x": "cut", "cyrillic_che": "cut", "v": "paste", "cyrillic_em": "paste"}

    def make_copyable(self, w, transform=None, editable=False):
        """Выделение мышью + Ctrl+C/Ctrl+A в любой раскладке + меню по правой кнопке.
        transform — как превратить показанный текст в текст для буфера (например, « GS » -> символ GS)."""
        tr = transform or (lambda s: s)
        def sel_text():
            try:
                if w.tag_ranges("sel"): return w.get("sel.first", "sel.last"), True
            except Exception: pass
            return w.get("1.0", "end-1c"), False
        def do_copy(_=None):
            s, part = sel_text()
            self.copy(tr(s), "Скопировано выделенное" if part else "Скопировано всё")
            return "break"
        def do_all(_=None):
            w.tag_add("sel", "1.0", "end-1c"); return "break"
        def do_line(idx):
            s = w.get(f"{idx} linestart", f"{idx} lineend")
            self.copy(tr(s), "Скопирована строка")
        def on_key(e):
            act = self.KEYS_WIN.get(e.keycode) if IS_WIN else self.KEYS_SYM.get(e.keysym.lower())
            if act == "copy": return do_copy()
            if act == "all": return do_all()
            if act == "cut" and editable:
                do_copy()
                try: w.delete("sel.first", "sel.last")
                except Exception: pass
                return "break"
            if act == "paste" and editable:
                try:
                    clip = w.clipboard_get()
                    try: w.delete("sel.first", "sel.last")
                    except Exception: pass
                    w.insert("insert", clip)
                except Exception: pass
                return "break"
        w.bind("<Control-KeyPress>", on_key)
        w.bind("<Button-1>", lambda e: w.focus_set(), add="+")  # иначе в поле «только чтение» клавиши не доходят
        def menu(e):
            m = tk.Menu(w, tearoff=0, font=(F_UI, 9))
            idx = w.index(f"@{e.x},{e.y}")
            _, part = sel_text()
            m.add_command(label="Копировать выделенное" if part else "Копировать всё", accelerator="Ctrl+C", command=do_copy)
            m.add_command(label="Копировать строку", command=lambda: do_line(idx))
            m.add_command(label="Выделить всё", accelerator="Ctrl+A", command=do_all)
            if editable:
                m.add_separator()
                m.add_command(label="Вырезать", accelerator="Ctrl+X", command=lambda: on_key(type("E", (), {"keycode": 88, "keysym": "x"})()))
                m.add_command(label="Вставить", accelerator="Ctrl+V", command=lambda: on_key(type("E", (), {"keycode": 86, "keysym": "v"})()))
            try: m.tk_popup(e.x_root, e.y_root)
            finally: m.grab_release()
        w.bind("<Button-3>", menu)
        return sel_text

    def pill(self, parent, text, kind):
        fg, bg = {"ok": (C["ok"], C["ok_soft"]), "bad": (C["bad"], C["bad_soft"]),
                  "acc": (C["accent"], C["accent_soft"]), "gs": (C["gs"], C["gs_soft"])}.get(kind, (C["muted"], C["bg"]))
        tk.Label(parent, text=text, bg=bg, fg=fg, font=(F_UI, 9, "bold"), padx=8, pady=1).pack(side="left", padx=(0, 6))

    def code_block(self, body, b, first):
        if not first:
            tk.Frame(body, bg=C["line"], height=1).pack(fill="x", pady=(12, 0))
        box = tk.Frame(body, bg=C["surf"]); box.pack(fill="x", pady=(10, 0))
        fields, rest = parse_gs1(b.text)
        gs1 = is_gs1(b)
        sid = b.symbology_identifier or "—"
        fmt = fmt_name(b)
        retail = fmt_raw(b) in ("EAN13", "EAN8", "UPCA") and b.text.isdigit() and not fields

        # вердикт GS1
        if gs1 or fields:
            ok = gs1
            vf = tk.Frame(box, bg=C["ok_soft"] if ok else C["bad_soft"], padx=10, pady=7)
            vf.pack(fill="x", pady=(0, 8))
            tk.Label(vf, text=f"✓ GS1 {fmt}" if ok else ("✕ Скобки в коде" if re.match(r"^\(\d{2,4}\)", b.text) else "✕ Не GS1"), bg=vf["bg"], fg=C["ok"] if ok else C["bad"],
                     font=(F_UI, 10, "bold")).pack(side="left", anchor="n")
            brackets = bool(re.match(r"^\(\d{2,4}\)", b.text))
            if ok:
                msg = f"FNC1 в начале символа, идентификатор {sid}"
            elif brackets:
                msg = (f"В код записаны скобки: «{b.text[:22]}…». Скобки — это только подпись под кодом для человека, "
                       f"в сам символ они попадать не должны. Нужно: FNC1 в начале (идентификатор ]d2), AI без скобок "
                       f"и разделитель GS после серийного номера. Сейчас идентификатор {sid} — проверьте шаблон печати "
                       f"и настройку принтера. Честный знак и ТСД такой код не найдут.")
            else:
                msg = (f"Текст похож на код маркировки, но в символе нет FNC1 в начале (идентификатор {sid}, нужен ]d2). "
                       f"Это обычный DataMatrix — Честный знак и проверка качества печати такой код не примут.")
            tk.Label(vf, text=msg, bg=vf["bg"], fg=C["ink"], font=(F_UI, 9), justify="left", anchor="w",
                     wraplength=440).pack(side="left", fill="x", expand=True, padx=(10, 0))

        tk.Label(box, text=f"{fmt}   {sid}   {len(b.text)} симв.", bg=C["surf"], fg=C["muted"],
                 font=(F_MONO, 8), anchor="w").pack(fill="x")

        # сам код, разделители GS подсвечены
        raw = tk.Text(box, bg=C["raw"], fg=C["ink"], font=(F_MONO, 10), relief="flat", wrap="char",
                      padx=9, pady=7, height=2, highlightthickness=0, cursor="xterm")
        raw.tag_configure("gs", background=C["gs_soft"], foreground=C["gs"], font=(F_MONO, 8, "bold"))
        raw.tag_configure("ctl", foreground=C["bad"])
        for part in re.split(r"(\x1d|[\x00-\x1c\x1e\x1f\x7f])", b.text):
            if part == GS: raw.insert("end", " GS ", "gs")
            elif part and len(part) == 1 and (ord(part) < 32 or ord(part) == 127): raw.insert("end", f"\\x{ord(part):02x}", "ctl")
            elif part: raw.insert("end", part)
        raw.configure(state="disabled")
        self.make_copyable(raw, transform=lambda s: for_clipboard(s.replace(" GS ", GS)))
        raw.pack(fill="x", pady=(4, 8))

        def fit(_=None):
            try:
                n = raw.count("1.0", "end", "displaylines")
                n = n[0] if isinstance(n, tuple) else n
                raw.configure(height=max(1, n or 1))
            except Exception:
                pass
        raw.bind("<Configure>", fit)
        raw.after_idle(fit)

        # таблица полей GS1 (для EAN/UPC — GTIN с проверкой контрольной цифры)
        if fields or retail:
            tbl = tk.Frame(box, bg=C["surf"]); tbl.pack(fill="x")
            tbl.columnconfigure(2, weight=1)
            rows = []
            for ai, v in fields:
                note, ncol = "", C["muted"]
                if ai in ("01", "02"):
                    good = gtin_ok(v)
                    note, ncol = ("контр. цифра верна", C["ok"]) if good else ("контр. цифра не сходится", C["bad"])
                elif ai in DATES: note = fmt_date(v)
                elif ai == "8005" and v.isdigit(): note = f"= {int(v) / 100:.2f} ₽"
                elif len(ai) == 4 and ai[0] == "3" and v.isdigit(): note = f"= {int(v) / 10 ** int(ai[3]):g}"
                rows.append((f"({ai})", ai_label(ai), v, note, ncol))
            if retail:
                g14 = b.text.zfill(14)
                good = gtin_ok(g14)
                rows.append(("", "GTIN", g14, "контр. цифра верна" if good else "контр. цифра не сходится", C["ok"] if good else C["bad"]))
                if b.text[:3].isdigit() and 460 <= int(b.text.zfill(13)[:3]) <= 469 and fmt_raw(b) == "EAN13":
                    rows.append(("", "Префикс", b.text[:3], "Россия (GS1 RU)", C["muted"]))
            if rest: rows.append(("—", "Не разобрано", rest.replace(GS, "<GS>"), "", C["muted"]))
            ki = ki_of(b.text)
            if ki: rows.append(("", "КИ без криптохвоста", ki, "", C["muted"]))
            for r, (a, lbl, v, note, ncol) in enumerate(rows):
                pady = (3, 3)
                tk.Label(tbl, text=a, bg=C["surf"], fg=C["accent"], font=(F_MONO, 9, "bold"), anchor="w").grid(row=r, column=0, sticky="nw", pady=pady, padx=(0, 10))
                tk.Label(tbl, text=lbl, bg=C["surf"], fg=C["muted"], font=(F_UI, 9), anchor="w").grid(row=r, column=1, sticky="nw", pady=pady, padx=(0, 12))
                cell = tk.Frame(tbl, bg=C["surf"]); cell.grid(row=r, column=2, sticky="nwe", pady=pady)
                if note:  # пометка справа, значение занимает остальное место
                    tk.Label(cell, text=note, bg=C["surf"], fg=ncol, font=(F_UI, 8)).pack(side="right", padx=(8, 0))
                # длинные значения (код проверки 92) переносятся, текст можно выделить и скопировать
                e = tk.Text(cell, bg=C["surf"], fg=C["ink"], font=(F_MONO, 9), relief="flat", wrap="char",
                            highlightthickness=0, bd=0, height=1, width=1)
                e.insert("1.0", v); e.configure(state="disabled")
                self.make_copyable(e)
                e.pack(side="left", fill="x", expand=True)
                def fit_e(_=None, e=e):
                    try:
                        n = e.count("1.0", "end", "displaylines"); n = n[0] if isinstance(n, tuple) else n
                        e.configure(height=max(1, n or 1))
                    except Exception: pass
                e.bind("<Configure>", fit_e)
                if r < len(rows) - 1:
                    tk.Frame(tbl, bg=C["line"], height=1).grid(row=r, column=0, columnspan=3, sticky="sew")

        act = tk.Frame(box, bg=C["surf"]); act.pack(fill="x", pady=(10, 0))
        self.btn(act, "Копировать код", lambda t=b.text: self.copy(for_clipboard(t)), small=True).pack(side="left")
        ki = ki_of(b.text)
        if ki:
            self.btn(act, "Копировать КИ без криптохвоста", lambda k=ki: self.copy(k), small=True).pack(side="left", padx=(6, 0))
        if GS in b.text:
            self.btn(act, "Копировать с <GS>", lambda t=b.text: self.copy(t.replace(GS, "<GS>")), small=True).pack(side="left", padx=(6, 0))


# ---------------------- окно настроек ----------------------
class SettingsPage:
    """Страница «Настройки» главного окна. Сохраняется в settings.json, применяется сразу."""

    def __init__(self, app, parent):
        self.app = app
        self.keys = {"HOTKEY_SELECT": HOTKEY_SELECT, "HOTKEY_SCREEN": HOTKEY_SCREEN, "HOTKEY_OCR": HOTKEY_OCR,
                     "HOTKEY_SHOT": HOTKEY_SHOT, "HOTKEY_REC": HOTKEY_REC}
        self.capturing = None
        self.held = set()
        # горячие клавиши работают и при открытых настройках; снимаются только на время ввода нового сочетания

        w = self.win = app.results.win
        outer = tk.Frame(parent, bg=C["bg"]); outer.pack(fill="both", expand=True)
        head = tk.Frame(outer, bg=C["bg"]); head.pack(fill="x")
        tk.Label(head, text="Настройки", bg=C["bg"], fg=C["ink"], font=(F_UI, 15, "bold")).pack(side="left")
        bar = tk.Frame(outer, bg=C["bg"]); bar.pack(side="bottom", fill="x", pady=(8, 0))
        self.status = tk.Label(outer, text="", bg=C["bg"], fg=C["bad"], font=(F_UI, 9), wraplength=820, justify="left", anchor="w")
        self.status.pack(side="bottom", fill="x", pady=(6, 0))
        tabs = tk.Frame(outer, bg=C["bg"]); tabs.pack(fill="x", pady=(10, 0))
        self.scroller = Scroller(outer); self.scroller.pack(fill="both", expand=True)
        self.tabs, self.bodies = {}, {}
        for key, title in (("keys", "Клавиши"), ("codes", "Коды"), ("text", "Текст"), ("shots", "Скриншоты"), ("video", "Видео"), ("common", "Общее")):
            b = self.tabs[key] = app.results.btn(tabs, title, lambda k=key: self.show_tab(k), small=True); b.pack(side="left", padx=(0, 6))
            self.bodies[key] = tk.Frame(self.scroller.inner, bg=C["bg"], padx=2)

        # --- горячие клавиши ---
        body = self.bodies["keys"]
        sec = self.section(body, "Горячие клавиши",
                           "Кликните по полю и нажмите новое сочетание. Esc — отменить ввод.")
        self.fields = {}
        for key, title in (("HOTKEY_SELECT", "Выделить код"), ("HOTKEY_SCREEN", "Весь экран"), ("HOTKEY_OCR", "Распознать текст"),
                           ("HOTKEY_SHOT", "Скриншот"), ("HOTKEY_REC", "Запись экрана")):
            row = tk.Frame(sec, bg=C["surf"]); row.pack(fill="x", pady=3)
            tk.Label(row, text=title, bg=C["surf"], fg=C["ink"], font=(F_UI, 10), width=18, anchor="w").pack(side="left")
            f = tk.Label(row, text=hotkey_label(self.keys[key]), bg=C["raw"], fg=C["ink"], font=(F_MONO, 11, "bold"),
                         width=22, anchor="w", padx=10, pady=5, cursor="hand2",
                         highlightthickness=2, highlightbackground=C["line"], highlightcolor=C["accent"], takefocus=1)
            f.pack(side="left")
            f.bind("<Button-1>", lambda e, k=key: self.start_capture(k))
            f.bind("<KeyPress>", lambda e, k=key: self.on_key(e, k))
            f.bind("<KeyRelease>", self.on_release)
            f.bind("<FocusOut>", lambda e, k=key: self.stop_capture(k))
            tk.Button(row, text="По умолчанию", command=lambda k=key: self.set_key(k, DEFAULTS[k]), bg=C["surf"], fg=C["muted"],
                      relief="flat", bd=0, cursor="hand2", font=(F_UI, 9), activebackground=C["accent_soft"]).pack(side="left", padx=(8, 0))
            self.fields[key] = f

        # --- буфер обмена ---
        body = right = self.bodies["codes"]
        sec = self.section(body, "Разделитель GS при копировании")
        self.gs = tk.StringVar(value=GS_MODE)
        for val, txt in (("char", "Символ GS (0x1D) — для API Честного знака и ТСД"), ("tag", "Текст <GS>"),
                         ("esc", "Текст \\u001d"), ("none", "Убрать разделители")):
            tk.Radiobutton(sec, text=txt, value=val, variable=self.gs, bg=C["surf"], fg=C["ink"], font=(F_UI, 10),
                           activebackground=C["surf"], selectcolor=C["surf"], anchor="w", highlightthickness=0, bd=0).pack(fill="x", pady=1)
        self.v_ki = self.check(sec, "Копировать только КИ без криптохвоста (01 + GTIN + 21 + серийный номер)", COPY_KI_ONLY)

        # --- коды ---
        sec = self.section(right, "Какие коды читать")
        self.fmt = tk.StringVar(value=SCAN_FORMATS)
        for val, txt in (("all", "Все: DataMatrix, QR и штрихкоды (EAN, UPC, Code 128, Code 39, ITF…)"),
                         ("dm", "Только DataMatrix")):
            tk.Radiobutton(sec, text=txt, value=val, variable=self.fmt, bg=C["surf"], fg=C["ink"], font=(F_UI, 10),
                           activebackground=C["surf"], selectcolor=C["surf"], anchor="w", highlightthickness=0, bd=0).pack(fill="x", pady=1)
        self.v_warn = self.check(sec, "Предупреждать, если код не GS1 (нет FNC1)", WARN_NOT_GS1)

        # --- текст ---
        right = self.bodies["text"]
        sec = self.section(right, "Распознавание текста")
        self.engine = tk.StringVar(value=OCR_ENGINE)
        for val, txt in (("new", "Точное (русский и английский)" if OCR_MODELS else "Точное — нет в этой сборке, нужен новый установщик"),
                         ("system", "Встроенное в Windows" if IS_WIN else "Tesseract")):
            tk.Radiobutton(sec, text=txt, value=val, variable=self.engine, bg=C["surf"], fg=C["ink"], font=(F_UI, 10),
                           activebackground=C["surf"], selectcolor=C["surf"], anchor="w", highlightthickness=0, bd=0).pack(fill="x", pady=1)
        row = tk.Frame(sec, bg=C["surf"]); row.pack(fill="x", pady=(0, 4))
        tk.Label(row, text="Язык", bg=C["surf"], fg=C["ink"], font=(F_UI, 10), width=6, anchor="w").pack(side="left")
        self.langs = [("auto", "Как в Windows (языки системы)" if IS_WIN else "Русский + английский")] + ocr_languages()
        names = [n if t == "auto" else f"{n}  ({t})" for t, n in self.langs]
        cur = next((i for i, (tg, _) in enumerate(self.langs) if tg == OCR_LANG), 0)
        self.lang_var = tk.StringVar(value=names[cur])
        om = tk.OptionMenu(row, self.lang_var, *names)
        om.configure(bg=C["raw"], fg=C["ink"], relief="flat", highlightthickness=0, font=(F_UI, 10), anchor="w",
                     activebackground=C["accent_soft"], width=30)
        om["menu"].configure(bg=C["surf"], fg=C["ink"], font=(F_UI, 10))
        om.pack(side="left", fill="x", expand=True)
        self.lang_names = names
        if len(self.langs) == 1:
            tk.Label(sec, text="Языки распознавания не найдены. " + (OCR_INSTALL_HINT if IS_WIN else "Установите tesseract-ocr-rus."),
                     bg=C["surf"], fg=C["bad"], font=(F_UI, 8), wraplength=400, justify="left", anchor="w").pack(fill="x")
        self.v_lines = self.check(sec, "Сохранять переносы строк при копировании", OCR_KEEP_LINES)

        # --- скриншоты ---
        body = self.bodies["shots"]
        sec = self.section(body, "Скриншоты")
        row = tk.Frame(sec, bg=C["surf"]); row.pack(fill="x")
        tk.Label(row, text="Папка", bg=C["surf"], fg=C["ink"], font=(F_UI, 10), width=6, anchor="w").pack(side="left")
        self.shot_dir = tk.StringVar(value=SHOT_DIR or shot_dir())
        tk.Entry(row, textvariable=self.shot_dir, font=(F_UI, 9), relief="flat", bg=C["raw"], fg=C["ink"],
                 highlightthickness=1, highlightbackground=C["line"]).pack(side="left", fill="x", expand=True, ipady=3)
        def pick():
            from tkinter import filedialog
            d = filedialog.askdirectory(parent=self.win, initialdir=self.shot_dir.get() if os.path.isdir(self.shot_dir.get())
                                        else os.path.expanduser("~"), title="Папка для скриншотов")
            if d: self.shot_dir.set(d)
        tk.Button(row, text="Выбрать…", command=pick, bg=C["surf"], fg=C["ink"], relief="flat", bd=0, cursor="hand2",
                  font=(F_UI, 9), activebackground=C["accent_soft"]).pack(side="left", padx=(6, 0))
        self.v_autosave = self.check(sec, "Сохранять каждый скриншот в эту папку автоматически", SHOT_AUTOSAVE)
        self.v_find = self.check(sec, "Поиск по тексту на скриншотах (сканер читает их в фоне)", SHOT_SEARCH) if OCR_MODELS else None
        self.v_dated = self.check(sec, "Раскладывать скриншоты и записи по папкам: месяц → день", DATED_FOLDERS)
        row = tk.Frame(sec, bg=C["surf"]); row.pack(fill="x", pady=(6, 0))
        tk.Label(row, text="Фон вокруг овала и контура", bg=C["surf"], fg=C["ink"], font=(F_UI, 10), anchor="w").pack(side="left", padx=(0, 10))
        self.shape_bg = tk.StringVar(value=SHOT_SHAPE_BG if SHOT_SHAPE_BG in dict(SHAPE_BGS) else "auto")
        for val, txt in SHAPE_BGS:
            tk.Radiobutton(row, text=txt, value=val, variable=self.shape_bg, bg=C["surf"], fg=C["ink"], font=(F_UI, 10),
                           activebackground=C["surf"], selectcolor=C["surf"], highlightthickness=0, bd=0).pack(side="left", padx=(0, 10))
        tk.Label(sec, text="Авто: тёмная картинка — белый, светлая — чёрный. При съёмке меняется кнопкой «Фон вокруг» или клавишей 4.", bg=C["surf"],
                 fg=C["muted"], font=(F_UI, 9), anchor="w").pack(fill="x")

        sec = self.section(body, "Место на диске")
        row = tk.Frame(sec, bg=C["surf"]); row.pack(fill="x")
        self.usage = tk.Label(row, bg=C["surf"], fg=C["ink"], font=(F_UI, 10), anchor="w"); self.usage.pack(side="left")
        if IS_WIN:
            self.b_old = app.results.btn(row, "Убрать старые…", self.old_menu, small=True); self.b_old.pack(side="right")
            tk.Label(sec, text="Старые снимки уйдут в корзину Windows. Другие картинки в этой папке не затрагиваются.", bg=C["surf"], fg=C["muted"],
                     font=(F_UI, 9), anchor="w").pack(fill="x", pady=(4, 0))

        right = self.bodies["video"]
        sec = self.section(right, "Запись экрана")
        row = tk.Frame(sec, bg=C["surf"]); row.pack(fill="x")
        tk.Label(row, text="Формат", bg=C["surf"], fg=C["ink"], font=(F_UI, 10), width=8, anchor="w").pack(side="left")
        self.rec_fmt = tk.StringVar(value=REC_FORMAT)
        for val, txt in (("mp4", "MP4 — видео, файл маленький"), ("gif", "GIF — вставляется везде")):
            tk.Radiobutton(row, text=txt, value=val, variable=self.rec_fmt, bg=C["surf"], fg=C["ink"], font=(F_UI, 10),
                           activebackground=C["surf"], selectcolor=C["surf"], highlightthickness=0, bd=0).pack(side="left", padx=(0, 10))
        row = tk.Frame(sec, bg=C["surf"]); row.pack(fill="x", pady=(4, 2))
        tk.Label(row, text="Кадров/с", bg=C["surf"], fg=C["ink"], font=(F_UI, 10), width=8, anchor="w").pack(side="left")
        self.rec_fps = tk.StringVar(value=str(REC_FPS))
        om = tk.OptionMenu(row, self.rec_fps, "10", "15", "24", "30", "60")
        om.configure(bg=C["raw"], fg=C["ink"], relief="flat", highlightthickness=0, font=(F_UI, 10), width=4,
                     activebackground=C["accent_soft"])
        om.pack(side="left")
        tk.Label(row, text="для GIF — не больше 15", bg=C["surf"], fg=C["muted"], font=(F_UI, 9)).pack(side="left", padx=8)
        self.v_cursor = self.check(sec, "Показывать курсор и щелчки мыши", REC_CURSOR)
        row = tk.Frame(sec, bg=C["surf"]); row.pack(fill="x", pady=(4, 0))
        tk.Label(row, text="Папка", bg=C["surf"], fg=C["ink"], font=(F_UI, 10), width=8, anchor="w").pack(side="left")
        self.rec_dir = tk.StringVar(value=REC_DIR or rec_dir())
        tk.Entry(row, textvariable=self.rec_dir, font=(F_UI, 9), relief="flat", bg=C["raw"], fg=C["ink"],
                 highlightthickness=1, highlightbackground=C["line"]).pack(side="left", fill="x", expand=True, ipady=3)
        def pick_rec():
            from tkinter import filedialog
            d = filedialog.askdirectory(parent=self.win, initialdir=self.rec_dir.get() if os.path.isdir(self.rec_dir.get())
                                        else os.path.expanduser("~"), title="Папка для записей экрана")
            if d: self.rec_dir.set(d)
        tk.Button(row, text="Выбрать…", command=pick_rec, bg=C["surf"], fg=C["ink"], relief="flat", bd=0, cursor="hand2",
                  font=(F_UI, 9), activebackground=C["accent_soft"]).pack(side="left", padx=(6, 0))

        right = self.bodies["common"]
        sec = self.section(right, "После сканирования")
        self.v_win = self.check(sec, "Показывать окно результатов", SHOW_WINDOW)
        self.v_toast = self.check(sec, "Всплывающее уведомление в углу экрана", SHOW_TOAST)
        self.v_beep = self.check(sec, "Звук", BEEP)
        sec = self.section(right, "Программа")
        self.v_upd = self.check(sec, "Сообщать о новых версиях (проверка на GitHub)", UPDATE_CHECK)
        if IS_WIN:
            self.v_admin = self.check(sec, "Работать поверх окон администратора (cmd, PowerShell, диспетчер задач)", RUN_AS_ADMIN)
            tk.Label(sec, text=("Windows не передаёт нажатия из окон администратора обычным программам. Сканер перезапустится\n"
                                "с правами администратора (один запрос UAC), дальше — без запросов. "
                                + ("Сейчас: с правами администратора." if is_admin() else "Сейчас: обычные права.")),
                     bg=C["surf"], fg=C["muted"], font=(F_UI, 9), justify="left", anchor="w").pack(fill="x", padx=(22, 0))

        app.results.btn(bar, "Сохранить", self.save, primary=True).pack(side="right")
        self.b_undo = app.results.btn(bar, "Отменить изменения", self.cancel)
        self.unsaved = tk.Label(bar, text="Изменения не сохранены", bg=C["bg"], fg=C["gs"], font=(F_UI, 9))
        app.results.btn(bar, "Сбросить всё", self.reset).pack(side="left")
        self.base = self.state()
        for v in self.vars().values(): v.trace_add("write", lambda *_: self.mark())
        self.show_tab(app.results.settings_tab)

    def show_tab(self, key):
        self.app.results.settings_tab = key
        for k, b in self.tabs.items():
            b.set(selected=k == key)
            if k != key: self.bodies[k].pack_forget()
        self.bodies[key].pack(fill="both", expand=True, padx=(0, 10)); self.scroller.cv.yview_moveto(0)
        if key == "shots": self.show_usage()

    def show_usage(self):
        x = shot_files(); self.usage.configure(text=f"Снимков: {len(x)}, занято {size_text(sum(s for _, _, s in x))}")

    def old_menu(self):
        items = []
        for days, name in ((30, "месяца"), (91, "трёх месяцев"), (182, "полугода"), (365, "года")):
            x = old_shots(days)
            if x: items.append((f"Старше {name}: {len(x)} шт., {size_text(sum(s for _, s in x))}", "", lambda x=x, n=name: self.drop_old(x, n)))
        if items: popup(self.b_old, items)
        else: self.app.results.flash("Снимков старше месяца нет")

    def drop_old(self, files, name):
        from tkinter import messagebox
        if not messagebox.askyesno("Убрать старые снимки", f"Отправить в корзину снимки старше {name}: {len(files)} шт., {size_text(sum(s for _, s in files))}?",
                                   parent=self.win, default="no"): return
        ok = to_trash([p for p, _ in files]); self.show_usage()
        self.app.results.flash(f"В корзине: {len(files)}" if ok else "Убрать удалось не всё")

    def vars(self):
        return {k: v for k, v in vars(self).items() if isinstance(v, tk.Variable)}

    def state(self):
        """Что сейчас введено на странице — чтобы заметить и не потерять несохранённое."""
        return {**self.keys, **{k: v.get() for k, v in self.vars().items()}}

    def restore(self, state):
        for k, v in state.items():
            if k in self.keys: self.set_key(k, v)
            else: getattr(self, k).set(v)

    def dirty(self): return self.state() != self.base

    def mark(self):
        """Показать или убрать «Изменения не сохранены»."""
        if self.dirty():
            self.b_undo.pack(side="right", padx=(0, 6)); self.unsaved.pack(side="right", padx=(0, 12))
        else: self.b_undo.pack_forget(); self.unsaved.pack_forget()

    def section(self, parent, title, hint=None):
        tk.Label(parent, text=title.upper(), bg=C["bg"], fg=C["muted"], font=(F_UI, 8, "bold")).pack(anchor="w", pady=(14, 4))
        box = tk.Frame(parent, bg=C["surf"], padx=12, pady=10, highlightthickness=1, highlightbackground=C["line"])
        box.pack(fill="x")
        if hint:
            tk.Label(box, text=hint, bg=C["surf"], fg=C["muted"], font=(F_UI, 9), anchor="w").pack(fill="x", pady=(0, 6))
        return box

    def check(self, parent, text, value):
        v = tk.BooleanVar(value=value)
        tk.Checkbutton(parent, text=text, variable=v, bg=C["surf"], fg=C["ink"], font=(F_UI, 10), anchor="w",
                       activebackground=C["surf"], selectcolor=C["surf"], highlightthickness=0, bd=0).pack(fill="x", pady=1)
        return v

    # --- ввод сочетания ---
    def start_capture(self, key):
        if self.capturing and self.capturing != key: self.stop_capture(self.capturing)
        if not self.capturing: self.app.hotkeys.pause()  # чтобы нажатое сочетание попало в поле, а не сработало
        self.capturing = key; self.held.clear()
        f = self.fields[key]
        f.configure(text="Нажмите сочетание…", fg=C["accent"], highlightbackground=C["accent"])
        f.focus_set()
        self.status.configure(text="")

    def stop_capture(self, key):
        if self.capturing == key:
            self.capturing = None
            self.app.hotkeys.apply_current()  # ввод закончен — снова работают сохранённые сочетания
        f = self.fields[key]
        f.configure(text=hotkey_label(self.keys[key]), fg=C["ink"], highlightbackground=C["line"])

    def on_release(self, e):
        self.held.discard(MOD_KEYSYMS.get(e.keysym))

    def on_key(self, e, key):
        if self.capturing != key: return
        if e.keysym == "Escape" and not self.held:
            self.stop_capture(key); return "break"
        if e.keysym in MOD_KEYSYMS:
            self.held.add(MOD_KEYSYMS[e.keysym])
            self.fields[key].configure(text="+".join(m.capitalize() for m in ("ctrl", "alt", "shift", "win") if m in self.held) + "+…")
            return "break"
        name = key_from_event(e)
        if not name:
            self.status.configure(text="Эту клавишу назначить нельзя. Подойдут буквы, цифры, F1–F24, Insert, Home, End, Pause и т.п."
                                       + ("" if IS_WIN else " На Linux переключите раскладку на английскую."))
            return "break"
        mods = [m for m in ("ctrl", "alt", "shift", "win") if m in self.held]
        if not IS_WIN or not mods:  # подстраховка: модификаторы из state, если KeyPress модификатора не пришёл
            st = e.state
            for bit, m in ((0x4, "ctrl"), (0x1, "shift"), (0x20000 if IS_WIN else 0x8, "alt")):
                if st & bit and m not in mods: mods.append(m)
            mods.sort(key=["ctrl", "alt", "shift", "win"].index)
        spec = "+".join(mods + [name])
        err = validate_hotkey(spec)
        if err:
            self.status.configure(text=err); return "break"
        self.set_key(key, spec)
        self.stop_capture(key)
        self.win.focus_set()
        return "break"

    def set_key(self, key, spec):
        self.keys[key] = spec
        if self.capturing != key:
            self.fields[key].configure(text=hotkey_label(spec))
        self.status.configure(text=""); self.mark()

    # --- кнопки ---
    def reset(self):
        for k in self.fields: self.set_key(k, DEFAULTS[k])
        self.engine.set(DEFAULTS["OCR_ENGINE"]); self.gs.set(DEFAULTS["GS_MODE"])
        self.fmt.set(DEFAULTS["SCAN_FORMATS"])
        self.lang_var.set(self.lang_names[0])
        self.shot_dir.set(default_shot_dir())
        self.rec_dir.set(default_rec_dir()); self.rec_fmt.set(DEFAULTS["REC_FORMAT"]); self.rec_fps.set(str(DEFAULTS["REC_FPS"]))
        for v, k in ((self.v_ki, "COPY_KI_ONLY"), (self.v_warn, "WARN_NOT_GS1"), (self.v_lines, "OCR_KEEP_LINES"),
                     (self.v_autosave, "SHOT_AUTOSAVE"), (self.v_dated, "DATED_FOLDERS"), (self.v_cursor, "REC_CURSOR"),
                     (self.v_win, "SHOW_WINDOW"), (self.v_toast, "SHOW_TOAST"), (self.v_beep, "BEEP"), (self.v_upd, "UPDATE_CHECK")):
            v.set(DEFAULTS[k])
        self.shape_bg.set(DEFAULTS["SHOT_SHAPE_BG"])
        if self.v_find: self.v_find.set(DEFAULTS["SHOT_SEARCH"])
        if IS_WIN: self.v_admin.set(DEFAULTS["RUN_AS_ADMIN"])

    def save(self):
        a, b, c, d, e = (self.keys["HOTKEY_SELECT"], self.keys["HOTKEY_SCREEN"], self.keys["HOTKEY_OCR"],
                         self.keys["HOTKEY_SHOT"], self.keys["HOTKEY_REC"])
        for s in (a, b, c, d, e):
            err = validate_hotkey(s)
            if err: self.status.configure(text=err); return
        if len({a, b, c, d, e}) < 5:
            self.status.configure(text="Для каждого действия нужно своё сочетание — сейчас два совпадают"); return
        failed = self.app.hotkeys.apply({1: a, 2: b, 3: c, 4: d, 5: e})
        if failed:
            self.app.hotkeys.apply_current()
            self.status.configure(text="Сочетание занято другой программой или системой: "
                                       + ", ".join(hotkey_label(s) for s in failed) + ". Выберите другое.")
            return
        lang = self.langs[self.lang_names.index(self.lang_var.get())][0] if self.lang_var.get() in self.lang_names else "auto"
        sd = self.shot_dir.get().strip()
        rd = self.rec_dir.get().strip()
        values = {"HOTKEY_SELECT": a, "HOTKEY_SCREEN": b, "HOTKEY_OCR": c, "HOTKEY_SHOT": d, "HOTKEY_REC": e,
                  "REC_FORMAT": self.rec_fmt.get(), "REC_FPS": int(self.rec_fps.get()), "REC_CURSOR": self.v_cursor.get(),
                  "REC_DIR": "" if not rd or os.path.normcase(rd) == os.path.normcase(default_rec_dir()) else rd,
                  "SHOT_DIR": "" if not sd or os.path.normcase(sd) == os.path.normcase(default_shot_dir()) else sd,
                  "SHOT_AUTOSAVE": self.v_autosave.get(), "SHOT_SHAPE_BG": self.shape_bg.get(), "DATED_FOLDERS": self.v_dated.get(), "GS_MODE": self.gs.get(),
                  "COPY_KI_ONLY": self.v_ki.get(), "SCAN_FORMATS": self.fmt.get(), "WARN_NOT_GS1": self.v_warn.get(),
                  "OCR_ENGINE": self.engine.get(), "OCR_LANG": lang, "OCR_KEEP_LINES": self.v_lines.get(), "SHOW_WINDOW": self.v_win.get(),
                  "SHOW_TOAST": self.v_toast.get(), "BEEP": self.v_beep.get(), "UPDATE_CHECK": self.v_upd.get()}
        if self.v_find: values["SHOT_SEARCH"] = self.v_find.get()
        admin_was = RUN_AS_ADMIN
        if IS_WIN: values["RUN_AS_ADMIN"] = self.v_admin.get()
        try:
            save_settings(values)
        except Exception as ex:
            globals().update(values)
            self.app.toast(f"Настройки применены, но не сохранены в файл: {ex}", kind="warn", secs=6)
        SHOT_INDEX.kick() if SHOT_SEARCH else SHOT_INDEX.clear()     # выключили — прочитанный текст убираем
        self.base = self.state(); self.status.configure(text=""); self.mark()
        self.app.settings_changed()
        if IS_WIN and values["RUN_AS_ADMIN"] != admin_was:
            self.app.root.after(100, lambda: self.app.admin_mode_changed(values["RUN_AS_ADMIN"]))

    def leave(self):
        """Ушли со страницы или спрятали окно посреди ввода сочетания."""
        if self.capturing: self.stop_capture(self.capturing)

    def cancel(self):
        self.leave(); self.app.settings_dlg = None
        self.app.results.show_page("settings")


    def close(self):
        self.app.settings_dlg = None
        self.win.destroy()


# ---------------------- пометки на скриншоте ----------------------
# Пометка — словарь: {"tool": ..., "p1": (x, y), "p2": (x, y), "color": "#rrggbb", "size": 1..3, "text": ..., "n": ...}
# Координаты — в пикселях исходного скриншота. render_marks рисует их на копии картинки (для показа — в масштабе).
MARK_WIDTH = {1: 3, 2: 5, 3: 8}            # толщина линий, px
MARK_FONT = {1: 18, 2: 26, 3: 36}          # размер текста, px
MARK_STEP_R = {1: 12, 2: 16, 3: 22}        # радиус кружка с номером, px
_font_cache = {}

def _mark_font(px):
    px = max(6, int(px))
    if px in _font_cache: return _font_cache[px]
    cands = []
    if IS_WIN:
        fd = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
        cands += [os.path.join(fd, n) for n in ("segoeuib.ttf", "arialbd.ttf", "segoeui.ttf", "arial.ttf")]
    cands += ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "DejaVuSans-Bold.ttf"]
    f = None
    for c in cands:
        try: f = ImageFont.truetype(c, px); break
        except Exception: pass
    if f is None:
        try: f = ImageFont.load_default(size=px)
        except Exception: f = ImageFont.load_default()
    _font_cache[px] = f
    return f

def _rgb(h):
    h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))

def _contrast(rgb):
    return (0, 0, 0) if sum(rgb) > 380 else (255, 255, 255)

# ---------------------- подписи: шрифты и оформление (как в Word) ----------------------
# ключ, название в списке, семейство для Tk, файлы Windows (обычный, жирный, курсив, жирный курсив), запасные на Linux
TEXT_FONTS = [
    ("segoe", "Segoe UI", "Segoe UI", ("segoeui", "segoeuib", "segoeuii", "segoeuiz"), "dejavu-sans"),
    ("arial", "Arial", "Arial", ("arial", "arialbd", "ariali", "arialbi"), "liberation-sans"),
    ("calibri", "Calibri", "Calibri", ("calibri", "calibrib", "calibrii", "calibriz"), "carlito"),
    ("verdana", "Verdana", "Verdana", ("verdana", "verdanab", "verdanai", "verdanaz"), "dejavu-sans"),
    ("times", "Times New Roman", "Times New Roman", ("times", "timesbd", "timesi", "timesbi"), "liberation-serif"),
    ("georgia", "Georgia", "Georgia", ("georgia", "georgiab", "georgiai", "georgiaz"), "dejavu-serif"),
    ("consolas", "Consolas — моноширинный", "Consolas", ("consola", "consolab", "consolai", "consolaz"), "dejavu-mono"),
    ("courier", "Courier New — моноширинный", "Courier New", ("cour", "courbd", "couri", "courbi"), "liberation-mono"),
    ("comic", "Comic Sans MS", "Comic Sans MS", ("comic", "comicbd", "comici", "comicz"), "dejavu-sans"),
    ("impact", "Impact", "Impact", ("impact", "impact", "impact", "impact"), "dejavu-sans"),
]
TEXT_FONT = {k: (label, fam, files, fb) for k, label, fam, files, fb in TEXT_FONTS}
_FALLBACK_FILES = {
    "dejavu-sans": ("dejavu/DejaVuSans", "dejavu/DejaVuSans-Bold", "dejavu/DejaVuSans-Oblique", "dejavu/DejaVuSans-BoldOblique"),
    "dejavu-serif": ("dejavu/DejaVuSerif", "dejavu/DejaVuSerif-Bold", "dejavu/DejaVuSerif-Italic", "dejavu/DejaVuSerif-BoldItalic"),
    "dejavu-mono": ("dejavu/DejaVuSansMono", "dejavu/DejaVuSansMono-Bold", "dejavu/DejaVuSansMono-Oblique",
                    "dejavu/DejaVuSansMono-BoldOblique"),
    "liberation-sans": tuple(f"liberation/LiberationSans-{s}" for s in ("Regular", "Bold", "Italic", "BoldItalic")),
    "liberation-serif": tuple(f"liberation/LiberationSerif-{s}" for s in ("Regular", "Bold", "Italic", "BoldItalic")),
    "liberation-mono": tuple(f"liberation/LiberationMono-{s}" for s in ("Regular", "Bold", "Italic", "BoldItalic")),
    "carlito": tuple(f"crosextra/Carlito-{s}" for s in ("Regular", "Bold", "Italic", "BoldItalic")),
}
TEXT_SIZES = [12, 14, 16, 18, 20, 24, 28, 32, 40, 48, 56, 64, 80, 96]
TEXT_DEFAULT = {"font": "segoe", "fs": 26, "bold": True, "italic": False, "underline": False, "strike": False,
                "outline": True, "bg": "none"}
TEXT_BG = [("none", "Без фона"), ("light", "Белая плашка"), ("fill", "Плашка цвета текста")]
_text_font_cache = {}

def text_font(key, px, bold=False, italic=False):
    """Шрифт для подписи. Если такого шрифта нет в системе — похожий запасной."""
    px = max(6, int(round(px)))
    ck = (key, px, bool(bold), bool(italic))
    if ck in _text_font_cache: return _text_font_cache[ck]
    i = (2 if italic else 0) + (1 if bold else 0)
    _, _, files, fb = TEXT_FONT.get(key, TEXT_FONT["segoe"])
    cands = []
    if IS_WIN:
        fd = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
        cands += [os.path.join(fd, files[i] + ".ttf"), os.path.join(fd, TEXT_FONT["segoe"][2][i] + ".ttf"),
                  os.path.join(fd, TEXT_FONT["arial"][2][i] + ".ttf")]
    cands += [f"/usr/share/fonts/truetype/{_FALLBACK_FILES[fb][i]}.ttf",
              f"/usr/share/fonts/truetype/{_FALLBACK_FILES['dejavu-sans'][i]}.ttf"]
    f = None
    for c in cands:
        try: f = ImageFont.truetype(c, px); break
        except Exception: pass
    f = f or _mark_font(px)
    _text_font_cache[ck] = f
    return f

def text_style(mk):
    """Оформление подписи; у старых подписей (до 1.8) — прежний вид: жирный Segoe UI с обводкой."""
    st = {k: mk.get(k, v) for k, v in TEXT_DEFAULT.items()}
    if "fs" not in mk: st["fs"] = MARK_FONT[mk.get("size", 2)]
    return st

def wrap_text(text, f, width):
    """Перенос по словам в пределах ширины (длинное слово режется по буквам); абзацы — по \\n."""
    d = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    out = []
    for para in text.split("\n"):
        line = ""
        for word in para.split(" "):
            cand = word if not line else line + " " + word
            if d.textlength(cand, font=f) <= width or not line and len(word) <= 1:
                line = cand; continue
            if line: out.append(line); line = ""
            while d.textlength(word, font=f) > width and len(word) > 1:     # слово длиннее строки
                k = len(word)
                while k > 1 and d.textlength(word[:k], font=f) > width: k -= 1
                out.append(word[:k]); word = word[k:]
            line = word
        out.append(line)
    return out

def text_pad(st, scale=1.0):
    """Отступ текста от края рамки подписи."""
    return round(st["fs"] * scale * (0.3 if st["bg"] != "none" else 0.12))

def text_layout(mk, scale=1.0):
    """Шрифт, строки с их положением и общий прямоугольник подписи (с плашкой) — в масштабе показа.
    Подпись-рамка (есть ширина "w"): текст переносится по ширине, рамка не ниже "h"."""
    st = text_style(mk)
    fs = st["fs"] * scale
    f = text_font(st["font"], fs, st["bold"], st["italic"])
    x, y = mk["p1"][0] * scale, mk["p1"][1] * scale
    asc, desc = f.getmetrics()
    lh = asc + desc + round(fs * 0.15)
    sw = max(1, round(fs / 13)) if st["outline"] and st["bg"] == "none" else 0
    d = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    text = mk.get("text") or ""
    boxed = bool(mk.get("w"))
    if boxed:
        ip = text_pad(st, scale)
        bw = max(fs, mk["w"] * scale)
        raw = wrap_text(text, f, max(4, bw - 2 * ip - sw))
        tx, ty = x + ip, y + ip
    else:
        raw = text.split("\n"); tx, ty = x, y
    lines = []
    for i, line in enumerate(raw):
        lines.append((line, tx, ty + i * lh, d.textlength(line, font=f) if line else 0))
    th = len(lines) * lh - round(fs * 0.15)
    if boxed:
        box = (x, y, x + bw, y + max(th + 2 * ip, mk.get("h", 0) * scale))
    else:
        W = max([w for *_, w in lines] + [fs * 0.3])
        pad = round(fs * 0.3) if st["bg"] != "none" else sw
        box = (x - pad, y - pad, x + W + pad, y + th + pad)
    return st, f, lines, asc, lh, sw, box

def draw_text_mark(out, mk, scale=1.0):
    st, f, lines, asc, lh, sw, box = text_layout(mk, scale)
    col = _rgb(mk.get("color", "#e53935"))
    fg, edge = col, _contrast(col)
    d = ImageDraw.Draw(out, "RGBA")
    if st["bg"] != "none":
        plate = (255, 255, 255) if st["bg"] == "light" else col
        if st["bg"] == "fill": fg = _contrast(col)
        r = max(2, round(st["fs"] * scale * 0.25))
        d.rounded_rectangle(box, r, fill=plate + (235,), outline=(0, 0, 0, 40))
    th = max(1, round(st["fs"] * scale / 14))                     # толщина подчёркивания и зачёркивания
    for line, x, ly, w in lines:
        if not line: continue
        d.text((x, ly), line, font=f, fill=fg, stroke_width=sw, stroke_fill=edge if sw else None)
        for on, yy in ((st["underline"], ly + asc + th * 1.2), (st["strike"], ly + asc * 0.62)):
            if not on: continue
            if sw: d.rectangle((x - sw, yy - th / 2 - sw, x + w + sw, yy + th / 2 + sw), fill=edge)
            d.rectangle((x, yy - th / 2, x + w, yy + th / 2), fill=fg)

def text_clipboard(txt):
    """Многострочное поле: Ctrl+V / C / X / A в любой раскладке, Shift+Insert, меню по правой кнопке."""
    def sel():
        try: return txt.index("sel.first"), txt.index("sel.last")
        except Exception: return None
    def paste(_=None):
        try: clip = txt.clipboard_get()
        except Exception: return "break"
        r = sel()
        if r: txt.delete(*r)
        txt.insert("insert", clip.replace("\r\n", "\n").replace("\r", "\n"))
        txt.event_generate("<<Changed>>"); return "break"
    def copy(cut=False):
        r = sel()
        if not r: return "break"
        txt.clipboard_clear(); txt.clipboard_append(txt.get(*r))
        if cut: txt.delete(*r); txt.event_generate("<<Changed>>")
        return "break"
    def select_all(_=None):
        txt.tag_add("sel", "1.0", "end-1c"); return "break"
    def on_ctrl(e):
        k, sym = (e.keycode if IS_WIN else None), e.keysym.lower()
        if k == 86 or sym in ("v", "cyrillic_em"): return paste()
        if k == 67 or sym in ("c", "cyrillic_es"): return copy()
        if k == 88 or sym in ("x", "cyrillic_che"): return copy(cut=True)
        if k == 65 or sym in ("a", "cyrillic_ef"): return select_all()
    txt.bind("<Control-KeyPress>", on_ctrl, add="+")
    txt.bind("<Shift-Insert>", paste)
    def popup(e):
        m_ = tk.Menu(txt, tearoff=0, font=(F_UI, 10))
        m_.add_command(label="Вставить", accelerator="Ctrl+V", command=paste)
        m_.add_command(label="Копировать", accelerator="Ctrl+C", command=copy)
        m_.add_command(label="Вырезать", accelerator="Ctrl+X", command=lambda: copy(cut=True))
        m_.add_separator()
        m_.add_command(label="Выделить всё", accelerator="Ctrl+A", command=select_all)
        try: m_.tk_popup(e.x_root, e.y_root)
        finally: m_.grab_release()
        return "break"
    txt.bind("<Button-3>", popup)


def snap_point(p1, p2, tool):
    """Shift при рисовании: линия/стрелка — по горизонтали, вертикали или 45°; рамки — квадрат."""
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    if tool in ("arrow", "line"):
        ang = round(math.atan2(dy, dx) / (math.pi / 4)) * (math.pi / 4)
        ln = math.hypot(dx, dy)
        return (p1[0] + ln * math.cos(ang), p1[1] + ln * math.sin(ang))
    s = max(abs(dx), abs(dy))
    return (p1[0] + (s if dx >= 0 else -s), p1[1] + (s if dy >= 0 else -s))

def mark_bbox(mk, pad=0):
    """Прямоугольник, который занимает пометка (для удаления правым кликом)."""
    if mk["tool"] in ("text", "step"):
        x, y = mk["p1"]
        if mk["tool"] == "step":
            r = MARK_STEP_R[mk["size"]]; return (x - r - pad, y - r - pad, x + r + pad, y + r + pad)
        l, t, r, b = text_layout(mk)[-1]
        return (l - pad, t - pad, r + pad, b + pad)
    (x1, y1), (x2, y2) = mk["p1"], mk["p2"]
    w = MARK_WIDTH[mk["size"]]
    return (min(x1, x2) - w - pad, min(y1, y2) - w - pad, max(x1, x2) + w + pad, max(y1, y2) + w + pad)

AREA_TOOLS = ("rect", "highlight", "pixelate", "blur", "blackout")

def grab_mark(marks, x, y, tol=8):
    """Что можно схватить мышью в точке: (индекс, "move" | "p1" | "p2") или None.
    Стрелку и линию — за конец (поменять направление) или за древко; номер и текст — целиком;
    рамку и области (маркер, пиксели, размытие, закрасить) — за край, чтобы внутри можно было рисовать."""
    for i in range(len(marks) - 1, -1, -1):
        mk = marks[i]
        tool = mk["tool"]
        if tool in ("arrow", "line"):
            (x1, y1), (x2, y2) = mk["p1"], mk["p2"]
            w = MARK_WIDTH[mk["size"]]
            if math.hypot(x - x2, y - y2) <= tol + w: return i, "p2"
            if math.hypot(x - x1, y - y1) <= tol + w: return i, "p1"
            dx, dy = x2 - x1, y2 - y1
            k = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy or 1)))
            if math.hypot(x - (x1 + k * dx), y - (y1 + k * dy)) <= w + tol: return i, "move"
        elif tool in ("step", "text"):
            l, t, r, b = mark_bbox(mk, tol / 2)
            if l <= x <= r and t <= y <= b: return i, "move"
        elif tool in AREA_TOOLS:
            (x1, y1), (x2, y2) = mk["p1"], mk["p2"]
            l, t, r, b = min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)
            inside_outer = l - tol <= x <= r + tol and t - tol <= y <= b + tol
            inside_inner = l + tol < x < r - tol and t + tol < y < b - tol
            if inside_outer and not inside_inner: return i, "move"
    return None

def moved_mark(mk, mode, dx, dy, end=None):
    """Копия пометки, сдвинутой целиком (mode="move") или с перенесённым концом (mode="p1"/"p2" → end)."""
    nm = dict(mk)
    if mode == "move":
        nm["p1"] = (mk["p1"][0] + dx, mk["p1"][1] + dy)
        nm["p2"] = (mk["p2"][0] + dx, mk["p2"][1] + dy)
    else:
        nm[mode] = end
    return nm

def hit_mark(marks, x, y, tol=6):
    """Индекс верхней пометки под точкой (или None). Для линий — по расстоянию до отрезка."""
    for i in range(len(marks) - 1, -1, -1):
        mk = marks[i]
        l, t, r, b = mark_bbox(mk, tol)
        if not (l <= x <= r and t <= y <= b): continue
        if mk["tool"] in ("arrow", "line"):
            (x1, y1), (x2, y2) = mk["p1"], mk["p2"]
            dx, dy = x2 - x1, y2 - y1
            k = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy or 1)))
            if math.hypot(x - (x1 + k * dx), y - (y1 + k * dy)) > MARK_WIDTH[mk["size"]] + tol: continue
        return i
    return None

def arrow_polygon(p1, p2, w):
    """Контур стрелки: древко сужается к хвосту, наконечник с вырезом (как в ShareX/Snagit)."""
    (x1, y1), (x2, y2) = p1, p2
    ln = math.hypot(x2 - x1, y2 - y1)
    ux, uy = (x2 - x1) / ln, (y2 - y1) / ln
    nx, ny = -uy, ux
    head = min(ln * 0.5, 3.6 * w + 12)               # длина наконечника
    half = head * 0.5                                  # половина ширины наконечника
    notch = head * 0.28                                # вырез у основания наконечника
    tail_w, shaft_w = w * 0.32, w * 0.62               # полуширина древка у хвоста и у наконечника
    bx, by = x2 - ux * head, y2 - uy * head            # основание наконечника (концы «крыльев»)
    jx, jy = x2 - ux * (head - notch), y2 - uy * (head - notch)   # где древко входит в наконечник
    return [(x1 + nx * tail_w, y1 + ny * tail_w), (jx + nx * shaft_w, jy + ny * shaft_w),
            (bx + nx * half, by + ny * half), (x2, y2), (bx - nx * half, by - ny * half),
            (jx - nx * shaft_w, jy - ny * shaft_w), (x1 - nx * tail_w, y1 - ny * tail_w)]

def _aa(out, bbox, w, draw_fn, shadow=False, outline=None, k=4):
    """Сглаженная отрисовка: рисуем в k раз крупнее на прозрачном слое, уменьшаем и накладываем.
    shadow — мягкая тень снизу-справа, чтобы пометка читалась на любом фоне."""
    pad = int(w * 2 + 8)
    l, t = int(math.floor(bbox[0])) - pad, int(math.floor(bbox[1])) - pad
    r, b = int(math.ceil(bbox[2])) + pad, int(math.ceil(bbox[3])) + pad
    l, t, r, b = max(0, l), max(0, t), min(out.width, r), min(out.height, b)
    if r - l < 1 or b - t < 1: return
    big = Image.new("RGBA", ((r - l) * k, (b - t) * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)

    class Shift:  # draw_fn рисует в координатах картинки × k — сдвигаем к началу слоя
        def __getattr__(self, name):
            fn = getattr(d, name)
            def call(xy, *a, **kw):
                return fn(_shift(xy, l * k, t * k), *a, **kw)
            return call
    draw_fn(Shift(), k)
    layer = big.resize((r - l, b - t), Image.LANCZOS)
    base = out.crop((l, t, r, b)).convert("RGBA")
    if shadow:
        a = layer.getchannel("A").point(lambda v: v * 0.45)
        sh = Image.new("RGBA", layer.size, (0, 0, 0, 0))
        sh.putalpha(a.filter(ImageFilter.GaussianBlur(max(1.5, w * 0.5))))
        base = Image.alpha_composite(base, ImageChops.offset(sh, max(1, round(w * 0.3)), max(1, round(w * 0.4))))
    base = Image.alpha_composite(base, layer)
    out.paste(base.convert("RGB"), (l, t))

def _shift(xy, dx, dy):
    if isinstance(xy, (list, tuple)) and xy and isinstance(xy[0], (list, tuple)):
        return [(x - dx, y - dy) for x, y in xy]
    if isinstance(xy, (list, tuple)) and len(xy) == 4:
        return (xy[0] - dx, xy[1] - dy, xy[2] - dx, xy[3] - dy)
    if isinstance(xy, (list, tuple)) and len(xy) == 2:
        return (xy[0] - dx, xy[1] - dy)
    return xy

def render_marks(img, marks, scale=1.0):
    """Картинка с пометками. scale — масштаб показа (картинка уже уменьшена), координаты пометок — исходные."""
    out = img.convert("RGB").copy()
    W, H = out.size
    def P(p): return (p[0] * scale, p[1] * scale)
    def box(mk):
        (x1, y1), (x2, y2) = P(mk["p1"]), P(mk["p2"])
        l, t, r, b = int(min(x1, x2)), int(min(y1, y2)), int(round(max(x1, x2))), int(round(max(y1, y2)))
        return max(0, l), max(0, t), min(W, r), min(H, b)
    for mk in marks:
        if mk.get("_hidden"): continue                    # подпись сейчас редактируется в поле ввода
        tool, col = mk["tool"], _rgb(mk.get("color", "#e53935"))
        w = max(1, round(MARK_WIDTH[mk.get("size", 2)] * scale))
        if tool == "blur":
            l, t, r, b = box(mk)
            if r - l < 2 or b - t < 2: continue
            # сильное размытие: радиус от высоты области (текст становится нечитаемым), края — с запасом
            rad = max(6, min(r - l, b - t) / 2.5)
            m_ = int(rad * 2)
            L, T, Rr, B = max(0, l - m_), max(0, t - m_), min(W, r + m_), min(H, b + m_)
            blurred = out.crop((L, T, Rr, B)).filter(ImageFilter.GaussianBlur(rad))
            blurred = blurred.filter(ImageFilter.GaussianBlur(rad))          # второй проход — без «призраков» букв
            out.paste(blurred.crop((l - L, t - T, r - L, b - T)), (l, t))
        elif tool == "pixelate":
            l, t, r, b = box(mk)
            if r - l < 2 or b - t < 2: continue
            region = out.crop((l, t, r, b))
            # крупные блоки: не меньше трети высоты области — текст под ними не читается
            blk = max(4, round(max(8, min(r - l, b - t) / 3 / max(scale, 1e-6)) * scale))
            small = region.resize((max(1, (r - l) // blk), max(1, (b - t) // blk)), Image.BOX)
            out.paste(small.resize(region.size, Image.NEAREST), (l, t))
        elif tool == "blackout":
            l, t, r, b = box(mk)
            if r > l and b > t: ImageDraw.Draw(out).rectangle((l, t, r - 1, b - 1), fill=col)
        elif tool == "highlight":
            l, t, r, b = box(mk)
            if r - l < 1 or b - t < 1: continue
            region = out.crop((l, t, r, b))
            tint = Image.new("RGB", region.size, tuple(min(255, c + (255 - c) // 3) for c in col))
            out.paste(ImageChops.multiply(region, tint), (l, t))   # как маркер: тёмный текст остаётся тёмным
        elif tool == "rect":
            l, t, r, b = box(mk)
            if r - l > 1 and b - t > 1:
                def draw_rect(d, k, l=l, t=t, r=r, b=b, w=w, col=col):
                    d.rounded_rectangle((l * k, t * k, (r - 1) * k, (b - 1) * k), radius=w * k * 0.6,
                                        outline=col + (255,), width=max(1, round(w * k)))
                _aa(out, (l, t, r, b), w, draw_rect, shadow=True)
        elif tool == "line":
            (x1, y1), (x2, y2) = P(mk["p1"]), P(mk["p2"])
            if math.hypot(x2 - x1, y2 - y1) < 1: continue
            def draw_line(d, k, x1=x1, y1=y1, x2=x2, y2=y2, w=w, col=col):
                d.line((x1 * k, y1 * k, x2 * k, y2 * k), fill=col + (255,), width=max(1, round(w * k)))
                r = w * k / 2
                for cx, cy in ((x1 * k, y1 * k), (x2 * k, y2 * k)): d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=col + (255,))
            _aa(out, (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)), w, draw_line, shadow=True)
        elif tool == "arrow":
            (x1, y1), (x2, y2) = P(mk["p1"]), P(mk["p2"])
            if math.hypot(x2 - x1, y2 - y1) < 2: continue
            poly = arrow_polygon((x1, y1), (x2, y2), w)
            xs, ys = [p[0] for p in poly], [p[1] for p in poly]
            def draw_arrow(d, k, poly=poly, w=w, col=col, tail=(x1, y1)):
                pts = [(x * k, y * k) for x, y in poly]
                edge = max(2, round(max(1.4, w * 0.3) * k))
                # тонкая контрастная обводка снаружи: толстая линия по контуру, сверху — заливка
                d.line(pts + [pts[0]], fill=_contrast(col) + (200,), width=edge * 2, joint="curve")
                d.polygon(pts, fill=col + (255,))
                tr = w * 0.32 * k
                d.ellipse((tail[0] * k - tr, tail[1] * k - tr, tail[0] * k + tr, tail[1] * k + tr), fill=col + (255,))
            _aa(out, (min(xs), min(ys), max(xs), max(ys)), w, draw_arrow, shadow=True, outline=_contrast(col))
        elif tool == "text":
            draw_text_mark(out, mk, scale)
        elif tool == "step":
            cx, cy = P(mk["p1"]); r = MARK_STEP_R[mk.get("size", 2)] * scale
            n = str(mk.get("n", 1))
            def draw_step(d, k, cx=cx, cy=cy, r=r, col=col, n=n):
                ring = max(1, round(2 * scale * k))
                d.ellipse(((cx - r) * k, (cy - r) * k, (cx + r) * k, (cy + r) * k), fill=col + (255,),
                          outline=_contrast(col) + (255,), width=ring)
                fs = r * (1.15 if len(n) == 1 else 0.95 if len(n) == 2 else 0.75) * k
                d.text((cx * k, cy * k), n, font=_mark_font(fs), fill=_contrast(col) + (255,), anchor="mm")
            _aa(out, (cx - r, cy - r, cx + r, cy + r), 2, draw_step, shadow=True)
    return out


# ---------------------- закреплённый скриншот ----------------------
class PinWindow:
    """Скриншот поверх всех окон (как «Pin to screen» в Snipaste).
    Перетаскивание мышью, колесо — масштаб, Ctrl+колесо — прозрачность, двойной клик / Esc — закрыть,
    правая кнопка — меню."""

    def __init__(self, app, img, x, y):
        self.app, self.img = app, img.convert("RGB")
        self.scale, self.alpha = 1.0, 1.0
        w = self.win = tk.Toplevel(app.root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.configure(bg=C["accent"])
        self.lbl = tk.Label(w, bd=0, highlightthickness=0, cursor="fleur", bg=C["accent"])
        self.lbl.pack(padx=1, pady=1)                     # 1 px рамки цвета акцента — видно, что это снимок
        self._render()
        w.geometry(f"+{int(x) - 1}+{int(y) - 1}")
        self._drag = None
        for ev, fn in (("<ButtonPress-1>", self._press), ("<B1-Motion>", self._move),
                       ("<Double-Button-1>", lambda e=None: self.close()), ("<Button-3>", self._menu),
                       ("<MouseWheel>", self._wheel), ("<Button-4>", self._wheel), ("<Button-5>", self._wheel)):
            self.lbl.bind(ev, fn)
        w.bind("<Escape>", lambda e=None: self.close())
        w.bind("<Control-KeyPress>", self._key)
        app.pins.append(self)

    def _render(self):
        iw, ih = self.img.size
        sw, sh = max(8, int(iw * self.scale)), max(8, int(ih * self.scale))
        shown = self.img if (sw, sh) == (iw, ih) else self.img.resize((sw, sh), Image.LANCZOS if self.scale < 1 else Image.NEAREST)
        self.photo = ImageTk.PhotoImage(shown)
        self.lbl.configure(image=self.photo)

    def _press(self, e):
        self._drag = (e.x_root - self.win.winfo_x(), e.y_root - self.win.winfo_y())
        self.win.focus_force()

    def _move(self, e):
        if self._drag:
            self.win.geometry(f"+{e.x_root - self._drag[0]}+{e.y_root - self._drag[1]}")

    def _wheel(self, e):
        up = (getattr(e, "delta", 0) > 0) or e.num == 4
        if e.state & 0x4:  # Ctrl — прозрачность
            self.set_alpha(self.alpha + (0.1 if up else -0.1))
            return
        # масштаб относительно точки под курсором
        old = self.scale
        self.scale = min(5.0, max(0.1, round(old * (1.1 if up else 1 / 1.1), 3)))
        if self.scale == old: return
        wx, wy = self.win.winfo_x(), self.win.winfo_y()
        fx, fy = (e.x_root - wx) / old, (e.y_root - wy) / old
        self._render()
        self.win.geometry(f"+{int(e.x_root - fx * self.scale)}+{int(e.y_root - fy * self.scale)}")
        self.app.flash_near(self.win, f"{self.scale * 100:.0f}%")

    def set_alpha(self, a):
        self.alpha = min(1.0, max(0.2, round(a, 2)))
        try: self.win.attributes("-alpha", self.alpha)
        except Exception: pass
        self.app.flash_near(self.win, f"непрозрачность {self.alpha * 100:.0f}%")

    def _key(self, e):
        k = e.keycode if IS_WIN else None
        if k == 67 or (not IS_WIN and e.keysym.lower() in ("c", "cyrillic_es")): self.copy()
        if k == 83 or (not IS_WIN and e.keysym.lower() in ("s", "cyrillic_yeru")): self.save_as()

    def copy(self):
        self.app.toast("Скриншот скопирован" if copy_image(self.img) else "Не удалось скопировать картинку",
                       kind="ok", secs=2)

    def save_as(self):
        from tkinter import filedialog
        path = filedialog.asksaveasfilename(parent=self.win, title="Сохранить скриншот", defaultextension=".png",
                                            initialdir=next((d for d in (dated_dir(shot_dir()), shot_dir()) if os.path.isdir(d)), os.path.expanduser("~")),
                                            initialfile=f"Скриншот {datetime.datetime.now():%Y-%m-%d %H-%M-%S}.png",
                                            filetypes=[("PNG", "*.png"), ("JPEG", "*.jpg")])
        if path:
            self.img.save(path)
            self.app.toast(f"Сохранено\n{path}", secs=4, on_click=lambda: reveal_file(path))

    def _menu(self, e):
        m = tk.Menu(self.win, tearoff=0, font=(F_UI, 9))
        m.add_command(label="Копировать", accelerator="Ctrl+C", command=self.copy)
        m.add_command(label="Сохранить как…", accelerator="Ctrl+S", command=self.save_as)
        m.add_command(label="Редактировать (стрелки, пометки, скрыть)…",
                      command=lambda: ShotEditor(self.app, self.img, origin=(self.win.winfo_x() + 1, self.win.winfo_y() + 1), pin=self))
        m.add_separator()
        m.add_command(label="Распознать код", command=lambda: self.app.process(self.img, "закреплённый скриншот"))
        m.add_command(label="Распознать текст", command=lambda: self.app.ocr(self.img, "закреплённый скриншот"))
        m.add_separator()
        sub = tk.Menu(m, tearoff=0, font=(F_UI, 9))
        for a in (1.0, 0.8, 0.6, 0.4):
            sub.add_command(label=f"{a * 100:.0f}%", command=lambda a=a: self.set_alpha(a))
        m.add_cascade(label="Непрозрачность", menu=sub)
        m.add_command(label="Масштаб 100%", command=self.reset_scale)
        m.add_separator()
        m.add_command(label="Закрыть", accelerator="Esc / двойной клик", command=self.close)
        if len(self.app.pins) > 1:
            m.add_command(label=f"Закрыть все закреплённые ({len(self.app.pins)})", command=self.app.close_pins)
        try: m.tk_popup(e.x_root, e.y_root)
        finally: m.grab_release()

    def reset_scale(self):
        self.scale = 1.0; self._render()

    def close(self):
        if self in self.app.pins: self.app.pins.remove(self)
        try: self.win.destroy()
        except Exception: pass


# ---------------------- редактор скриншота ----------------------
# ---------------------- панель редактора: значки и кнопки-плитки ----------------------
# Всё рисуется Pillow с запасом по разрешению и уменьшается — края гладкие и на Windows, где холст Tk
# рисует фигуры без сглаживания.
_img_cache = {}

_last_click = {"t": 0, "x": -99, "y": -99}

def is_double_click(e, ms=450, px=5):
    """Двойной щелчок определяем сами: привязка Tk <Double-Button-1> «съедает» второе нажатие,
    и быстрые щелчки (номера подряд, выбор пометки) терялись."""
    t = getattr(e, "time", 0) or int(time.time() * 1000)
    dbl = 0 <= t - _last_click["t"] <= ms and abs(e.x - _last_click["x"]) <= px and abs(e.y - _last_click["y"]) <= px
    _last_click.update(t=0 if dbl else t, x=e.x, y=e.y)
    return dbl

def ui_scale(widget=None):
    """Масштаб экрана Windows (1.0 = 100 %, 1.5 = 150 %): ручки и шрифт подписи — не мельче, чем в интерфейсе."""
    global _UI_SCALE
    try: return _UI_SCALE
    except NameError: pass
    try: _UI_SCALE = max(1.0, min(3.0, (widget or tk._default_root).winfo_fpixels("1i") / 96))
    except Exception: return 1.0
    return _UI_SCALE

def _photo(key, make):
    root = getattr(tk, "_default_root", None)
    if _img_cache.get("_root") is not root:          # картинки Tk живут вместе со своим корневым окном
        _img_cache.clear(); _img_cache["_root"] = root
    if key not in _img_cache:
        _img_cache[key] = ImageTk.PhotoImage(make())
    return _img_cache[key]

def rounded_image(w, h, r, fill, outline=None, k=4):
    def make():
        im = Image.new("RGBA", (w * k, h * k), (0, 0, 0, 0))
        ImageDraw.Draw(im).rounded_rectangle((0, 0, w * k - 1, h * k - 1), r * k, fill=fill,
                                             outline=outline, width=k if outline else 0)
        return im.resize((w, h), Image.LANCZOS)
    return _photo(("rr", w, h, r, fill, outline), make)

def raised_image(w, h, r, fill, outline=None, down=False, lw=1, k=3):
    """Выпуклая клавиша: свет сверху, тень снизу и толщина по нижнему краю. down — нажата, утоплена."""
    LIP = 3
    base = _rgb(fill)[:3]
    mix = lambda to, a: tuple(int(c + (to - c) * a) for c in base) + (255,)
    dark = sum(base) < 380
    top, bot = (mix(255, 0.14), mix(0, 0.10)) if dark else (mix(255, 0.5), mix(0, 0.045))
    if down: top, bot = bot, mix(255 if dark else 0, 0.02)
    lip = mix(0, 0.45 if dark else 0.2)
    W, H = w * k, h * k; y0 = (LIP - 1) * k if down else 0; y1 = H - (k if down else LIP * k)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, y0, W - 1, H - 1), r * k, fill=lip)
    face = Image.linear_gradient("L").resize((W, max(1, y1 - y0)))
    face = Image.composite(Image.new("RGBA", face.size, bot), Image.new("RGBA", face.size, top), face)
    mask = Image.new("L", face.size, 0); ImageDraw.Draw(mask).rounded_rectangle((0, 0, W - 1, y1 - y0 - 1), r * k, fill=255)
    im.paste(face, (0, y0), mask)
    if outline: d.rounded_rectangle((0, y0, W - 1, y1 - 1), r * k, outline=outline, width=lw * k)
    elif not down: d.line((r * k, k // 2, W - r * k, k // 2), fill=mix(255, 0.35), width=k)
    return im.resize((w, h), Image.LANCZOS)

def raised_photo(w, h, r, fill, outline=None, down=False):
    return _photo(("up", w, h, r, fill, outline, down), lambda: raised_image(w, h, r, fill, outline, down))

def draw_icon(name, color, px=20):
    """Значок инструмента на сетке 20×20 (рисуется в 8 раз крупнее и уменьшается)."""
    k = 8 * px / 20
    im = Image.new("RGBA", (int(20 * k), int(20 * k)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    rgb = _rgb(color)
    S = lambda *v: [c * k for c in v]
    def line(pts, w):
        d.line(S(*pts), fill=rgb, width=int(w * k), joint="curve")
        for x, y in (pts[0:2], pts[-2:]):
            d.ellipse(S(x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill=rgb)
    if name == "arrow":
        d.polygon(arrow_polygon((3.5 * k, 16.5 * k), (17 * k, 3 * k), 2.1 * k), fill=rgb)
    elif name == "line":
        line((3.5, 16.5, 16.5, 3.5), 2.2)
    elif name == "rect":
        d.rounded_rectangle(S(2.5, 4.5, 17.5, 15.5), 2.5 * k, outline=rgb, width=int(1.9 * k))
    elif name == "highlight":
        d.rounded_rectangle(S(2, 9.5, 18, 16.5), 1.5 * k, fill=rgb + (95,))
        line((4, 6, 16, 6), 1.6); line((4, 13, 13, 13), 1.6)
    elif name == "pixelate":
        for i in range(4):
            for j in range(4):
                a = 255 if (i + j) % 2 == 0 else 90
                d.rectangle(S(2.5 + i * 3.8, 2.5 + j * 3.8, 2.5 + i * 3.8 + 3.4, 2.5 + j * 3.8 + 3.4), fill=rgb + (a,))
    elif name == "blur":
        d.ellipse(S(4, 4, 16, 16), fill=rgb + (255,))
        im = im.filter(ImageFilter.GaussianBlur(2.2 * k))
        d = ImageDraw.Draw(im)
        d.ellipse(S(7, 7, 13, 13), fill=rgb + (255,))
    elif name == "blackout":
        d.rounded_rectangle(S(2, 5, 18, 15), 2 * k, fill=rgb)
        for x in (6, 10, 14):                             # «звёздочки» скрытого пароля
            d.ellipse(S(x - 1.2, 8.8, x + 1.2, 11.2), fill=_contrast(rgb))
    elif name == "text":
        d.rounded_rectangle(S(3.5, 3, 16.5, 5.6), 1 * k, fill=rgb)
        d.rounded_rectangle(S(8.7, 3, 11.3, 17), 1 * k, fill=rgb)
        d.rounded_rectangle(S(6.5, 15, 13.5, 17), 1 * k, fill=rgb)
    elif name == "step":
        d.ellipse(S(2, 2, 18, 18), fill=rgb)
        f = _mark_font(int(11 * k))
        d.text((10 * k, 10.4 * k), "1", fill=_contrast(rgb), font=f, anchor="mm")
    elif name in ("undo", "redo"):
        d.arc(S(4, 5, 17, 17), 180, 360 + 90, fill=rgb, width=int(2 * k))
        d.polygon(S(1, 9.5, 7, 9.5, 4, 14.5), fill=rgb)
        d.rectangle(S(10, 15.1, 10.6, 17), fill=rgb)
        if name == "redo": im = ImageOps.mirror(im)
    elif name == "copy":
        d.rounded_rectangle(S(6.5, 2.5, 17, 13.5), 2 * k, outline=rgb, width=int(1.7 * k))
        d.rounded_rectangle(S(2.5, 6.5, 13, 17.5), 2 * k, fill=(0, 0, 0, 0), outline=rgb, width=int(1.7 * k))
    elif name in ("save", "save_as"):
        line((10, 2.5, 10, 11.5), 1.9)
        d.polygon(S(5.5, 8, 14.5, 8, 10, 13), fill=rgb)
        line((3, 13, 3, 17), 1.8); line((3, 17, 17, 17), 1.8); line((17, 17, 17, 13), 1.8)
        if name == "save_as":
            im2 = Image.new("RGBA", im.size, (0, 0, 0, 0)); im2.paste(im.resize((int(16 * k), int(16 * k))), (0, int(2 * k)))
            im = im2; d = ImageDraw.Draw(im)
            for x in (15.5, 18.5): d.ellipse(S(x - 1, 15, x + 1, 17), fill=rgb)
    elif name == "pin":
        d.polygon(S(7, 2.5, 13, 2.5, 12, 8, 15.5, 11.5, 4.5, 11.5, 8, 8), fill=rgb)
        line((10, 11.5, 10, 17.5), 1.8)
    elif name == "rec":
        d.ellipse(S(4, 4, 16, 16), fill=rgb)
    elif name == "ocr":                                     # уголки рамки и строки текста
        for (x, y, sx, sy) in ((2.5, 2.5, 1, 1), (17.5, 2.5, -1, 1), (2.5, 17.5, 1, -1), (17.5, 17.5, -1, -1)):
            line((x, y + 4 * sy, x, y, x + 4 * sx, y), 1.6)
        line((6.5, 7.5, 13.5, 7.5), 1.7); line((6.5, 10.5, 13.5, 10.5), 1.7); line((6.5, 13.5, 11, 13.5), 1.7)
    elif name == "more":
        for x in (4.5, 10, 15.5): d.ellipse(S(x - 1.6, 8.4, x + 1.6, 11.6), fill=rgb)
    elif name == "shot":                                    # уголки рамки
        for (x, y, sx, sy) in ((2.5, 2.5, 1, 1), (17.5, 2.5, -1, 1), (2.5, 17.5, 1, -1), (17.5, 17.5, -1, -1)):
            line((x, y + 5 * sy, x, y, x + 5 * sx, y), 1.9)
        d.ellipse(S(7.5, 7.5, 12.5, 12.5), fill=rgb)
    elif name == "code":                                    # DataMatrix: сплошной угол и точки
        d.rectangle(S(3, 3, 5, 17), fill=rgb); d.rectangle(S(3, 15, 17, 17), fill=rgb)
        for x, y in ((7, 3), (11, 3), (15, 3), (15, 7), (15, 11), (9, 7), (7, 11), (11, 11), (11, 9)): d.rectangle(S(x, y, x + 2, y + 2), fill=rgb)
    elif name == "video":
        d.rounded_rectangle(S(2, 5, 13, 15), 2 * k, fill=rgb); d.polygon(S(14, 9, 18.5, 5.5, 18.5, 14.5, 14, 11), fill=rgb)
    elif name == "journal":
        for y in (5, 10, 15): d.ellipse(S(2.5, y - 1.2, 4.9, y + 1.2), fill=rgb); line((8, y, 17, y), 1.7)
    elif name == "image":
        d.rounded_rectangle(S(2, 3.5, 18, 16.5), 2.2 * k, outline=rgb, width=int(1.7 * k))
        d.ellipse(S(5, 6, 8, 9), fill=rgb); d.polygon(S(4, 14.5, 9, 9.5, 11.5, 12, 13.5, 10.5, 16, 14.5), fill=rgb)
    elif name == "gear":
        for a in range(0, 360, 45):
            x, y = 10 + 7 * math.cos(math.radians(a)), 10 + 7 * math.sin(math.radians(a)); line((10, 10, x, y), 2.6)
        d.ellipse(S(4.6, 4.6, 15.4, 15.4), fill=rgb); d.ellipse(S(7.4, 7.4, 12.6, 12.6), fill=(0, 0, 0, 0))
    elif name == "exit":
        line((9, 3, 3.5, 3, 3.5, 17, 9, 17), 1.8); line((8, 10, 16.5, 10), 1.8); line((13, 6.5, 16.5, 10, 13, 13.5), 1.8)
    elif name == "select":                                  # указатель мыши
        pts = [(5, 2.5), (5, 16), (8.6, 12.6), (11, 17.6), (13.3, 16.6), (10.9, 11.7), (15.5, 11.7)]
        d.polygon(S(*[c for xy in pts for c in xy]), fill=rgb)
    return im.resize((px, px), Image.LANCZOS)

def icon_photo(name, color, px=20):
    return _photo(("ic", name, color, px), lambda: draw_icon(name, color, px))

def swatch_photo(color, on, px=26, dim=False):
    """Кружок цвета; выбранный — с кольцом цвета акцента; dim — бледный (цвет не применяется)."""
    def make():
        k = 8; s = px * k
        im = Image.new("RGBA", (s, s), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
        if on: d.ellipse((0, 0, s - 1, s - 1), outline=_rgb(C["accent"]), width=int(2.2 * k))
        m = 5 * k
        edge = (0, 0, 0, 60) if color.lower() in ("#ffffff", "#fdd835") else (0, 0, 0, 30)
        d.ellipse((m, m, s - m, s - m), fill=_rgb(color), outline=edge, width=k)
        if dim: im.putalpha(im.getchannel("A").point(lambda a: a * 30 // 100))
        return im.resize((px, px), Image.LANCZOS)
    return _photo(("sw", color, on, px, dim, C["accent"]), make)

def thickness_photo(width, color, px=(30, 20)):
    def make():
        k = 8; W, H = px[0] * k, px[1] * k
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
        w = width * k; y = H / 2
        d.rounded_rectangle((4 * k, y - w / 2, W - 4 * k, y + w / 2), w / 2, fill=_rgb(color))
        return im.resize(px, Image.LANCZOS)
    return _photo(("th", width, color, px), make)


class Tooltip:
    """Тёмная подсказка у элемента через полсекунды наведения."""
    def __init__(self, widget, text):
        self.w, self.text, self.tip, self.job = widget, text, None, None
        widget.bind("<Enter>", self._sched, add="+"); widget.bind("<Leave>", self.hide, add="+")
        widget.bind("<ButtonPress>", self.hide, add="+")
        widget.bind("<Destroy>", self.hide, add="+")

    def _sched(self, e=None):
        self.hide(); self.job = self.w.after(450, self.show)

    def show(self):
        self.job = None
        try:
            if not self.text or not self.w.winfo_exists() or not self.w.winfo_viewable(): return
            self._show()
        except tk.TclError:                       # кнопка уже закрыта вместе с панелью
            self.hide()

    def _show(self):
        t = self.tip = tk.Toplevel(self.w); t.overrideredirect(True)
        try: t.attributes("-topmost", True)
        except Exception: pass
        tk.Label(t, text=self.text, bg="#1f2530", fg="#ffffff", font=(F_UI, 9), padx=8, pady=3, justify="left").pack()
        t.update_idletasks()
        x = self.w.winfo_rootx() + (self.w.winfo_width() - t.winfo_reqwidth()) // 2
        t.geometry(f"+{max(0, x)}+{self.w.winfo_rooty() + self.w.winfo_height() + 4}")

    def hide(self, e=None):
        if self.job:
            try: self.w.after_cancel(self.job)
            except Exception: pass
            self.job = None
        if self.tip:
            try: self.tip.destroy()
            except Exception: pass
            self.tip = None


class Tile(tk.Canvas):
    """Кнопка-плитка: скруглённая подложка, значок и/или подпись; состояния — обычная, наведение, выбрана, недоступна.
    icon — имя значка (draw_icon) или функция (цвет, выбрана) → PhotoImage."""
    def __init__(self, parent, command, icon=None, text=None, width=None, height=32, vertical=False,
                 style="ghost", tip=None, font_size=9, bg=None, tfont=None):
        self.bgc = bg or parent.cget("bg")
        self.icon, self.text, self.vertical, self.style, self.command = icon, text, vertical, style, command
        self.font = tfont or (F_UI, font_size)
        self.font_b = tfont or (F_UI, font_size, "bold")
        if width is None:
            import tkinter.font as tkfont
            tw = tkfont.Font(font=self.font_b).measure(text) if text else 0
            width = (max(tw + 16, 44) if vertical else (tw + (28 if icon else 0) + (22 if text else 12)))
        super().__init__(parent, width=width, height=height, bg=self.bgc, highlightthickness=0, bd=0, cursor="hand2")
        self.W, self.H = width, height
        self.selected, self.enabled, self.hover, self.down = False, True, False, False
        self.bind("<ButtonPress-1>", lambda e: self._press(True))
        self.bind("<Enter>", lambda e: self._set_hover(True)); self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<ButtonRelease-1>", self._click)
        self.tooltip = Tooltip(self, tip) if tip else None
        self.render()

    def _set_hover(self, v):
        self.hover = v; self.render()

    def _press(self, v):
        if self.enabled and v != self.down: self.down = v; self.render()

    def _click(self, e):
        self._press(False)
        if self.enabled and 0 <= e.x < self.W and 0 <= e.y < self.H and self.command: self.command()

    def set(self, selected=None, enabled=None):
        changed = False
        if selected is not None and selected != self.selected: self.selected = selected; changed = True
        if enabled is not None and enabled != self.enabled:
            self.enabled = enabled; changed = True
            self.configure(cursor="hand2" if enabled else "arrow")
        if changed: self.render()

    def set_text(self, text):
        """Сменить подпись; ширина подстраивается."""
        if text == self.text: return
        import tkinter.font as tkfont
        self.text = text
        self.W = tkfont.Font(font=self.font_b).measure(text) + (28 if self.icon else 0) + 22
        self.configure(width=self.W); self.render()

    def colors(self):
        if self.style == "primary":
            fill = C["acc_hover"] if self.hover and self.enabled else C["accent"]
            return fill, None, C["on_acc"], C["on_acc"]
        if self.style == "nav":
            fill = C["surf"] if self.selected else (UI["tile_hover"] if self.hover else None)
            return fill, None, C["ink"] if self.selected else C["muted"], C["accent"] if self.selected else C["muted"]
        if self.style == "outline" and self.selected: return C["accent"], None, C["on_acc"], C["on_acc"]
        if self.style == "outline":
            fill = UI["tile_hover"] if self.hover and self.enabled else C["surf"]
            return fill, C["line"], C["ink"] if self.enabled else UI["icon_off"], UI["icon"] if self.enabled else UI["icon_off"]
        if not self.enabled: return None, None, UI["icon_off"], UI["icon_off"]
        if self.selected: return UI["tile_on"], None, C["on_acc"], C["on_acc"]
        return (UI["tile_hover"] if self.hover else None), None, C["ink"], UI["icon"]

    def render(self):
        self.delete("all")
        fill, outline, fg, ic = self.colors()
        if fill or outline:
            up = self.style in ("outline", "primary") or self.selected and self.style != "nav"
            self.create_image(0, 0, anchor="nw", image=(raised_photo(self.W, self.H, 7, fill or self.bgc, outline, self.down) if up else
                                                        rounded_image(self.W, self.H, 7, fill or self.bgc, outline)))
        else: up = False
        dy = (1 if self.down else -1) if up else 0              # подпись стоит на лицевой стороне клавиши
        img = None
        if self.icon:
            img = self.icon(ic, self.selected) if callable(self.icon) else icon_photo(self.icon, ic, 20)
        font = self.font_b if self.selected or self.style == "primary" else self.font
        if self.vertical:
            if img: self.create_image(self.W // 2, 6 + dy, anchor="n", image=img)
            if self.text: self.create_text(self.W // 2, self.H - 6 + dy, text=self.text, fill=fg, font=font, anchor="s")
        else:
            if img and self.text:
                self.create_image(10, self.H // 2 + dy, anchor="w", image=img)
                self.create_text(36, self.H // 2 + dy, text=self.text, fill=fg, font=font, anchor="w")
            elif img:
                self.create_image(self.W // 2, self.H // 2 + dy, image=img)
            else:
                self.create_text(self.W // 2, self.H // 2 + dy, text=self.text, fill=fg, font=font)


class DayPicker(tk.Toplevel):
    """Календарик под кнопкой: месяц сеткой, подсвечены дни, за которые что-то есть. Щелчок по заголовку — выбор
    месяца, там стрелки листают годы. days: {дата: сколько}; go(дата или None) — выбрали."""
    CW, CH, TOP, PAD = 40, 36, 40, 10

    def __init__(self, widget, days, day, go):
        super().__init__(widget); self.withdraw(); self.overrideredirect(True); self.attributes("-topmost", True)
        self.days, self.day, self.go, self.years = days, day, go, False
        self.closed = False
        d = day or max(days); self.y, self.m = d.year, d.month
        self.lo, self.hi = min(days), max(days)
        W, H = 7 * self.CW + 2 * self.PAD, self.TOP + 22 + 6 * self.CH + 40
        cv = self.cv = tk.Canvas(self, width=W, height=H, bg=C["surf"], highlightthickness=1, highlightbackground=C["line"]); cv.pack()
        self.W, self.H, self.hits = W, H, []
        cv.bind("<Motion>", self._move); cv.bind("<ButtonRelease-1>", self._click)
        cv.bind("<MouseWheel>", lambda e: self.step(-1 if e.delta > 0 else 1))
        self.bind("<Button-1>", self._outside); self.bind("<Escape>", lambda e: self.close())
        self.bind("<Left>", lambda e: self.step(-1)); self.bind("<Right>", lambda e: self.step(1))
        self.draw()
        top = widget.winfo_toplevel()                        # календарь не выходит за окно сканера, а значит и за экран
        x = max(top.winfo_rootx(), min(widget.winfo_rootx(), top.winfo_rootx() + top.winfo_width() - W))
        y = max(top.winfo_rooty(), min(widget.winfo_rooty() + widget.winfo_height() + 4, top.winfo_rooty() + top.winfo_height() - H))
        self.geometry(f"+{x}+{y}"); self.deiconify()
        self.focus_force(); self.bind("<FocusOut>", lambda e: self.close())
        try: self.grab_set()                                 # щелчок мимо календаря придёт сюда же — и закроет его
        except tk.TclError: pass

    def _outside(self, e):
        if not (0 <= e.x_root - self.winfo_rootx() <= self.W and 0 <= e.y_root - self.winfo_rooty() <= self.H): self.close()

    def can(self, n):
        """Есть ли что листать в эту сторону."""
        if self.years: return self.lo.year <= self.y + n <= self.hi.year
        k = self.y * 12 + self.m - 1 + n
        return self.lo.year * 12 + self.lo.month - 1 <= k <= self.hi.year * 12 + self.hi.month - 1

    def step(self, n):
        if not self.can(n): return
        if self.years: self.y += n
        else: k = self.y * 12 + self.m - 1 + n; self.y, self.m = k // 12, k % 12 + 1
        self.draw()

    def close(self):
        """Потеря фокуса приходит и во время закрытия — второй раз не закрываем."""
        if self.closed: return
        self.closed = True; self.grab_release(); self.destroy()

    def choose(self, d): self.close(); self.go(d)

    def month(self, m_): self.m, self.years = m_, False; self.draw()

    def draw(self):
        self.cv.delete("all"); self.hits = []
        W, P, today = self.W, self.PAD, datetime.date.today()
        title = str(self.y) if self.years else f"{MONTHS[self.m - 1]} {self.y}"
        self.cell(P, 6, 34, 30, "‹", cmd=(lambda: self.step(-1)) if self.can(-1) else None, size=13)
        self.cell(W - P - 34, 6, 34, 30, "›", cmd=(lambda: self.step(1)) if self.can(1) else None, size=13)
        self.cell(P + 40, 6, W - 2 * P - 80, 30, title + ("" if self.years else "  ▾"), cmd=lambda: self.flip(), size=11, bold=True)
        if self.years:
            per = {}
            for d, n in self.days.items():
                if d.year == self.y: per[d.month] = per.get(d.month, 0) + n
            cw, ch = (W - 2 * P) // 3, 56
            for i in range(12):
                n = per.get(i + 1)
                self.cell(P + i % 3 * cw, self.TOP + 8 + i // 3 * ch, cw, ch, MONTHS[i], n, (lambda i=i: self.month(i + 1)) if n else None,
                          on=(self.y, i + 1) == ((self.day.year, self.day.month) if self.day else None))
        else:
            for i, t in enumerate(("пн", "вт", "ср", "чт", "пт", "сб", "вс")):
                self.cv.create_text(P + i * self.CW + self.CW // 2, self.TOP + 10, text=t, fill=C["muted"], font=(F_UI, 8))
            first = datetime.date(self.y, self.m, 1); at, d = first.weekday(), first
            while d.month == self.m:
                n = self.days.get(d)
                self.cell(P + at % 7 * self.CW, self.TOP + 22 + at // 7 * self.CH, self.CW, self.CH, str(d.day), n,
                          (lambda d=d: self.choose(d)) if n else None, on=d == self.day, ring=d == today)
                d += datetime.timedelta(1); at += 1
        y = self.H - 36
        self.cell(P, y, (W - 2 * P) // 2, 30, "Все даты", cmd=lambda: self.choose(None), size=9)
        self.cell(P + (W - 2 * P) // 2, y, (W - 2 * P) // 2, 30, "Последний день", cmd=lambda: self.choose(self.hi), size=9)

    def flip(self): self.years = not self.years; self.draw()

    def cell(self, x, y, w, h, text, n=None, cmd=None, on=False, ring=False, size=10, bold=False):
        """Клетка: подпись и, если есть снимки, их число мелко снизу. Без cmd — бледная и не нажимается."""
        fill = C["accent"] if on else C["accent_soft"] if n else None
        box = None
        if fill or ring or cmd:
            box = self.cv.create_image(x + 2, y + 2, anchor="nw", image=rounded_image(w - 4, h - 4, 7, fill or C["surf"], C["accent"] if ring else None))
        ink = C["on_acc"] if on else C["ink"] if cmd else UI["icon_off"]
        self.cv.create_text(x + w // 2, y + h // 2 - (6 if n else 0), text=text, fill=ink, font=(F_UI, size, "bold") if bold or n else (F_UI, size))
        if n: self.cv.create_text(x + w // 2, y + h // 2 + 9, text=str(n), fill=C["on_acc"] if on else C["muted"], font=(F_UI, 7))
        if cmd: self.hits.append((x, y, x + w, y + h, cmd, box, fill, w, h, ring))

    def _at(self, e): return next((k for k in self.hits if k[0] <= e.x < k[2] and k[1] <= e.y < k[3]), None)

    def _move(self, e):
        k = self._at(e); self.cv.configure(cursor="hand2" if k else "arrow")
        for q in self.hits:
            f = UI["tile_hover"] if q is k and q[6] != C["accent"] else q[6] or C["surf"]
            self.cv.itemconfigure(q[5], image=rounded_image(q[7] - 4, q[8] - 4, 7, f, C["accent"] if q[9] else None))

    def _click(self, e):
        k = self._at(e)
        if k: k[4]()


class ActionCard(tk.Canvas):
    """Большая кнопка главного окна: значок, название и клавиша. Тянется по ширине."""
    def __init__(self, parent, command, icon, title, primary=False, mark=False):
        super().__init__(parent, height=78, width=120, bg=parent.cget("bg"), highlightthickness=0, bd=0, cursor="hand2")
        self.icon, self.title, self.primary, self.mark, self.key, self.hover, self.down = icon, title, primary, mark, "", False, False
        self.command = command
        self.bind("<ButtonPress-1>", lambda e: self._press(True))
        self.bind("<Configure>", lambda e: self.render())
        self.bind("<Enter>", lambda e: self._hover(True)); self.bind("<Leave>", lambda e: self._hover(False))
        self.bind("<ButtonRelease-1>", self._click)

    def _press(self, v): self.down = v; self.render()

    def _click(self, e):
        self._press(False)
        if 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height(): self.command()

    def _hover(self, v): self.hover = v; self.render()

    def set_key(self, key): self.key = key; self.render()

    def render(self):
        import tkinter.font as tkfont
        W, H = max(60, self.winfo_width()), 78
        if self.primary: fill, line, fg, ic = C["acc_hover"] if self.hover else C["accent"], None, C["on_acc"], C["on_acc"]
        else: fill, line, fg, ic = UI["tile_hover"] if self.hover else C["surf"], C["accent"] if self.mark else C["line"], C["ink"], C["accent"]
        self._bg = ImageTk.PhotoImage(raised_image(W, H, 5 if THEMES[CUR["theme"]]["mono"] else 13, fill, line, self.down,
                                                   2 if self.mark else 1))   # не через общий кэш: ширина меняется с окном
        dy = 2 if self.down else 0
        self.delete("all"); self.create_image(0, 0, anchor="nw", image=self._bg)
        self.create_image(16, 23 + dy, anchor="w", image=icon_photo(self.icon, ic, 22))
        self.create_text(47, 23 + dy, anchor="w", text=self.title, fill=fg, font=(F_UI, 12, "bold"))
        if self.key:
            f = (F_MONO, 9, "bold"); w = tkfont.Font(font=f).measure(self.key) + 14
            self.create_image(16, 42 + dy, anchor="nw", image=raised_photo(w, 24, 5, C["acc_hover"] if self.primary else UI["tile_hover"],
                                                                           None if self.primary else C["line"]))
            self.create_text(16 + w // 2, 53 + dy, text=self.key, fill=fg, font=f)


class Scroller(tk.Frame):
    """Прокручиваемая область с тонкой полосой в цветах темы. Содержимое — в .inner."""
    def __init__(self, parent):
        super().__init__(parent, bg=C["bg"])
        self.cv = tk.Canvas(self, bg=C["bg"], highlightthickness=0); self.bar = tk.Canvas(self, width=10, bg=C["bg"], highlightthickness=0)
        self.bar.pack(side="right", fill="y"); self.cv.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.cv, bg=C["bg"]); self.id = self.cv.create_window(0, 0, window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.cv.configure(scrollregion=(0, 0, e.width, e.height)))
        self.cv.bind("<Configure>", lambda e: self.cv.itemconfigure(self.id, width=e.width))
        self.cv.configure(yscrollcommand=self._show)
        self.pos, self.at = (0.0, 1.0), None
        self.bar.bind("<Configure>", lambda e: self._show(*self.pos))
        self.bar.bind("<ButtonPress-1>", self._grab); self.bar.bind("<B1-Motion>", self._drag)

    def _show(self, a, b):
        self.pos = (float(a), float(b)); H = self.bar.winfo_height(); self.bar.delete("all")
        if self.pos[1] - self.pos[0] < 0.999:
            y0 = self.pos[0] * H; y1 = max(y0 + 24, self.pos[1] * H)
            self.bar.create_rectangle(3, y0, 9, y1, fill=C["line"], outline="")

    def _grab(self, e):
        y = e.y / max(1, self.bar.winfo_height())
        if not self.pos[0] <= y <= self.pos[1]: self.cv.yview_moveto(max(0, y - (self.pos[1] - self.pos[0]) / 2))
        self.at = (e.y, self.pos[0])

    def _drag(self, e):
        if self.at: self.cv.yview_moveto(max(0, self.at[1] + (e.y - self.at[0]) / max(1, self.bar.winfo_height())))

    def wheel(self, units):
        if self.pos[1] - self.pos[0] < 0.999: self.cv.yview_scroll(units, "units")


def divider(parent, height=26, bg=None):
    f = tk.Frame(parent, bg=UI["divider"], width=1, height=height)
    f.pack(side="left", padx=10)
    return f


def entry_clipboard(ent, menu_state=None):
    """Поле ввода: Ctrl+V / Ctrl+C / Ctrl+X / Ctrl+A в любой раскладке (Tk понимает их только в английской),
    Shift+Insert и меню по правой кнопке. Вставка многострочного текста — в одну строку."""
    def sel():
        try: return ent.index("sel.first"), ent.index("sel.last")
        except Exception: return None
    def paste(_=None):
        try: clip = ent.clipboard_get()
        except Exception: return "break"
        clip = " ".join(clip.split()) if "\n" in clip or "\r" in clip or "\t" in clip else clip
        r = sel()
        if r: ent.delete(*r)
        ent.insert("insert", clip)
        ent.event_generate("<<Changed>>")
        return "break"
    def copy(cut=False):
        r = sel()
        if not r: return "break"
        ent.clipboard_clear(); ent.clipboard_append(ent.get()[r[0]:r[1]])
        if cut: ent.delete(*r); ent.event_generate("<<Changed>>")
        return "break"
    def select_all(_=None):
        ent.select_range(0, "end"); ent.icursor("end"); return "break"
    def on_ctrl(e):
        k, sym = (e.keycode if IS_WIN else None), e.keysym.lower()
        if k == 86 or sym in ("v", "cyrillic_em"): return paste()
        if k == 67 or sym in ("c", "cyrillic_es"): return copy()
        if k == 88 or sym in ("x", "cyrillic_che"): return copy(cut=True)
        if k == 65 or sym in ("a", "cyrillic_ef"): return select_all()
    ent.bind("<Control-KeyPress>", on_ctrl)
    ent.bind("<Shift-Insert>", paste)
    def popup(e):
        m_ = tk.Menu(ent, tearoff=0, font=(F_UI, 10))
        m_.add_command(label="Вставить", accelerator="Ctrl+V", command=paste)
        m_.add_command(label="Копировать", accelerator="Ctrl+C", command=copy)
        m_.add_command(label="Вырезать", accelerator="Ctrl+X", command=lambda: copy(cut=True))
        m_.add_separator()
        m_.add_command(label="Выделить всё", accelerator="Ctrl+A", command=select_all)
        if menu_state is not None: menu_state["open"] = True
        try: m_.tk_popup(e.x_root, e.y_root)
        finally: m_.grab_release()
        if menu_state is not None: ent.after(50, lambda: (menu_state.update(open=False), ent.focus_set()))
        return "break"
    ent.bind("<Button-3>", popup)
    return paste


class ShotEditor:
    """Пометки на скриншоте (как в ShareX): стрелка, линия, рамка, маркер, пикселизация, закрасить, текст, номер.
    Результат — копировать, сохранить, закрепить поверх окон."""
    TOOLS = [("select", "✥ Выбрать", "V", 86, ("v", "cyrillic_em")),
             ("arrow", "↗ Стрелка", "A", 65, ("a", "cyrillic_ef")),
             ("line", "╱ Линия", "L", 76, ("l", "cyrillic_de")),
             ("rect", "▭ Рамка", "R", 82, ("r", "cyrillic_ka")),
             ("highlight", "▮ Маркер", "H", 72, ("h", "cyrillic_er")),
             ("pixelate", "▦ Пиксели", "B", 66, ("b", "cyrillic_i")),
             ("blur", "◍ Размыть", "G", 71, ("g", "cyrillic_pe")),
             ("blackout", "■ Закрасить", "X", 88, ("x", "cyrillic_che")),
             ("text", "T Текст", "T", 84, ("t", "cyrillic_ie")),
             ("step", "① Номер", "N", 78, ("n", "cyrillic_te")),
             ("ocr", "Ⓣ Распознать", "O", 79, ("o", "cyrillic_shcha"))]
    HINTS = {"ocr": "Распознать текст: обведите кусок скриншота — текст скопируется в буфер (как Win+Shift+T); "
                    "щелчок без обводки — весь скриншот. Пометки не мешают: читается исходная картинка.",
             "select": "Выбрать: щёлкните по любой пометке — перетащить, растянуть подпись за ручки, правый клик — "
                       "поверх/ниже; Ctrl+] / Ctrl+[ — выше / ниже, Del — удалить, двойной щелчок по подписи — править.",
             "arrow": "Тяните от подписи к тому, на что указать. Shift — ровно по горизонтали, вертикали или 45°.",
             "line": "Подчеркнуть: тяните вдоль текста. Shift — ровно по горизонтали.",
             "rect": "Обведите область рамкой. Shift — квадрат.",
             "highlight": "Маркер: проведите по тексту — он останется читаемым.",
             "pixelate": "Скрыть: обведите область — она станет крупными пикселями.",
             "blur": "Размыть: обведите область — она будет сильно размыта (для паролей надёжнее «Закрасить»).",
             "blackout": "Закрасить: обведите область — она будет залита сплошным цветом (надёжнее для паролей и личных данных).",
             "text": "Щёлкните, где нужна подпись, напишите или вставьте текст (Ctrl+V), Enter — готово, Shift+Enter — "
                     "новая строка. Протяните мышью — подпись-рамка, её можно растягивать за ручки. Шрифт, размер, Ж К Ч З, "
                     "обводка и фон — на панели. Щелчок по подписи — править её.",
             "step": "Щёлкайте по порядку — кружки 1, 2, 3… Следующий номер можно задать справа; "
                     "на следующем скриншоте нумерация продолжится."}
    COLORS = ["#e53935", "#fdd835", "#43a047", "#1e88e5", "#000000", "#ffffff"]
    COLOR_NAMES = {"#e53935": "Красный", "#fdd835": "Жёлтый", "#43a047": "Зелёный", "#1e88e5": "Синий",
                   "#000000": "Чёрный", "#ffffff": "Белый"}
    DEFAULT_COLOR = {"highlight": "#fdd835", "blackout": "#000000", "pixelate": "#000000", "blur": "#000000"}

    def _init_state(self, app, img, origin=None, pin=None):
        self.app, self.img, self.origin, self.pin = app, img.convert("RGB"), origin, pin
        self.marks, self.history, self.redo = [], [], []   # история: ("add", пометка) / ("del", индекс, пометка)
        self.version = self.saved_version = 0
        self.tool, self.size = "arrow", 2
        self.colors = {k: self.DEFAULT_COLOR.get(k, "#e53935") for k, *_ in self.TOOLS}
        self.cur = None
        self.moving = None
        self.ox = self.oy = 0                                  # где картинка на холсте (во встроенном режиме — у рамки)
        self.text_edit = None
        self.sel_mark = self.resizing = None                   # выбранная пометка (слои, Del), растягивание подписи
        if not getattr(app, "text_style", None):
            app.text_style = dict(TEXT_DEFAULT, fs=round(TEXT_DEFAULT["fs"] * ui_scale(app.root)))
        self.tstyle = app.text_style                           # оформление подписи — общее, запоминается до выхода
        self.next_step = max(1, getattr(app, "next_step", 1))   # нумерация продолжается между скриншотами

    def __init__(self, app, img, origin=None, pin=None, marks=None, parts=None, layout="column"):
        """parts — картинки нескольких областей (img — они же, склеенные по layout): тогда на панели
        есть «Столбиком / В ряд»."""
        self._init_state(app, img, origin, pin)
        self.parts = [im.convert("RGB") for im in parts] if parts and len(parts) > 1 else None
        self.layout = layout
        w = self.win = tk.Toplevel(app.root)
        w.title("Редактор скриншота — " + APP_TITLE)
        w.configure(bg=C["bg"])
        try: w.iconphoto(False, *app.results._icon)
        except Exception: pass
        w.protocol("WM_DELETE_WINDOW", self.close)

        sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
        iw, ih = self.img.size
        self.scale = min(1.0, (sw * 0.9) / iw, (sh * 0.78) / ih)
        self.disp = self.img if self.scale == 1 else self.img.resize((max(1, int(iw * self.scale)), max(1, int(ih * self.scale))), Image.LANCZOS)

        top, row2 = self._build_panel(w)
        self._top, self._row2 = top, row2
        if self.parts:                                   # несколько областей — как склеить
            lay = tk.Frame(top, bg=UI["bar"]); lay.pack(side="right", padx=(0, 14))
            self.layout_btns = {}
            for key, label, tip in (("column", "⇕  Столбиком", "Области — одна под другой"),
                                    ("row", "⇔  В ряд", "Области — рядом, слева направо")):
                t = Tile(lay, lambda k=key: self.set_layout(k), text=label, height=38, tip=tip)
                t.pack(side="left", padx=1); self.layout_btns[key] = t
            divider(lay, height=30)
            self._refresh_layout_btns()
        tk.Frame(w, bg=UI["divider"], height=1).pack(fill="x", pady=(0, 10))
        acts = tk.Frame(row2, bg=UI["bar2"]); acts.pack(side="right")
        for text, icon, cmd, style, tip in (("Сохранить", "save", self.save, "outline", "В папку скриншотов   Ctrl+S"),
                                            ("Сохранить как…", "save_as", self.save_as, "outline", "Выбрать папку и имя файла"),
                                            ("Закрепить поверх окон", "pin", self.pin_result, "outline", "Оставить поверх всех окон   P"),
                                            ("Копировать  ⏎", "copy", lambda: self.copy(close=True), "primary",
                                             "Скопировать и закрыть   Enter\nCtrl+C — скопировать, не закрывая")):
            Tile(acts, cmd, icon=icon, text=text, height=32, style=style, tip=tip).pack(side="left", padx=(6, 0))
        self._build_window(w, top, row2, marks); title_theme(w)

    HIDE = ("pixelate", "blur", "blackout")

    def _hide_menu(self):
        popup(self.hide_btn, [(l.split(" ", 1)[1], hk, lambda k=key: self.tool != k and self.set_tool(k))
                              for key, l, hk, *_ in self.TOOLS if key in self.HIDE])

    def _pack_opt(self, box):
        if self.compact: box.pack(side="left", before=self._opt_mark)
        else: box.pack(side="left", after=self.color_box)

    def _show_opts(self, on): pass

    def _build_panel(self, parent, tile_w=66, tile_h=50, compact=False):
        """Панель: строка 1 — инструменты и отмена, строка 2 — цвет, толщина, номер шага."""
        top = tk.Frame(parent, bg=UI["bar"], padx=10, pady=6); top.pack(fill="x")
        self.compact = compact                              # одна строка: толщина, шрифт, номер — отдельной панелькой, когда нужны
        if compact:
            row2 = tk.Frame(self.cv, bg=UI["bar2"], padx=2, pady=5, highlightthickness=1, highlightbackground=C["line"])
        else:
            tk.Frame(parent, bg=UI["divider"], height=1).pack(fill="x")
            row2 = tk.Frame(parent, bg=UI["bar2"], padx=10, pady=6); row2.pack(fill="x")
        self.tool_btns = {}
        tools = tk.Frame(top, bg=UI["bar"]); tools.pack(side="left")
        import tkinter.font as tkfont
        bold = tkfont.Font(font=(F_UI, 8, "bold"))          # все кнопки одной ширины — по самой длинной подписи
        away = self.HIDE + ("ocr",) if compact else ()
        need = max(bold.measure(label.split(" ", 1)[1]) for k_, label, *_ in self.TOOLS if k_ not in away) + 12
        for key, label, hk, *_ in self.TOOLS:
            if key in away: continue
            b = Tile(tools, lambda k=key: self.set_tool(k), icon=key, text=label.split(" ", 1)[1], vertical=True,
                     width=max(tile_w, need), height=tile_h, tip=f"{label.split(' ', 1)[1]}   {hk}", font_size=8)
            b.pack(side="left", padx=1)
            self._tip(b, f"{label.split(' ', 1)[1]} ({hk}) — " + self.HINTS[key])
            self.tool_btns[key] = b
        self.hide_btn = None
        if compact:
            self.hide_btn = Tile(tools, self._hide_menu, icon="pixelate", text="Скрыть", vertical=True, width=max(tile_w, need),
                                 height=tile_h, tip="Пиксели, размытие или закраска", font_size=8)
            self.hide_btn.pack(side="left", padx=1)
        hist = tk.Frame(top, bg=UI["bar"]); hist.pack(side="right")
        self.undo_btn = Tile(hist, self.undo, icon="undo", width=38, height=38, tip="Отменить   Ctrl+Z")
        self.undo_btn.pack(side="left")
        self.redo_btn = Tile(hist, self.do_redo, icon="redo", width=38, height=38, tip="Вернуть   Ctrl+Y")
        self.redo_btn.pack(side="left", padx=(2, 0))

        # параметры: цвет, толщина, номер шага
        opts = tk.Frame(row2, bg=UI["bar2"]); opts.pack(side="left")
        def caption(parent, text):
            tk.Label(parent, text=text, bg=UI["bar2"], fg=C["muted"], font=(F_UI, 9)).pack(side="left", padx=(0, 6))
        self.color_box = tk.Frame(top if compact else opts, bg=UI["bar" if compact else "bar2"]); self.color_box.pack(side="left")
        if compact:
            divider(self.color_box, height=36)
            self._opt_mark = tk.Frame(opts, bg=UI["bar2"], width=1); self._opt_mark.pack(side="left")
        else: caption(self.color_box, "Цвет")
        self.swatches = {}
        for col in self.COLORS:
            t = Tile(self.color_box, lambda cc=col: self.set_color(cc), width=28, height=30,
                     icon=lambda ic, on, cc=col: swatch_photo(cc, on, dim=ic == "off"), tip=self.COLOR_NAMES.get(col))
            t.colors = lambda t=t: (None, None, C["ink"], "on" if t.enabled else "off")   # выбор видно по кольцу
            t.pack(side="left"); self.swatches[col] = t
        self.size_box = tk.Frame(opts, bg=UI["bar2"]); self._pack_opt(self.size_box)
        divider(self.size_box)
        caption(self.size_box, "Толщина")
        self.size_btns = {}
        for s, name in ((1, "Тонко"), (2, "Средне"), (3, "Толсто")):
            t = Tile(self.size_box, lambda ss=s: self.set_size(ss), width=40, height=30, tip=name,
                     icon=lambda ic, on, ss=s: thickness_photo({1: 2, 2: 4, 3: 7}[ss], ic))
            t.pack(side="left", padx=1); self.size_btns[s] = t
        self._build_text_box(opts, caption)
        # номер следующего шага — виден, когда выбран инструмент «Номер»
        self.step_box = tk.Frame(opts, bg=UI["bar2"])
        divider(self.step_box)
        caption(self.step_box, "Следующий номер")
        self.step_var = tk.StringVar(value=str(self.next_step))
        Tile(self.step_box, lambda: self.set_next(self.next_step - 1), text="−", width=28, height=30, font_size=12,
             tip="Меньше").pack(side="left")
        sp = tk.Entry(self.step_box, width=4, textvariable=self.step_var, font=(F_UI, 11, "bold"), justify="center",
                      relief="flat", bg=C["surf"], fg=C["ink"], highlightthickness=1, highlightbackground=C["line"],
                      highlightcolor=C["accent"])
        sp.pack(side="left", ipady=3, padx=2)
        sp.bind("<KeyRelease>", lambda e: self._step_from_var())
        sp.bind("<Return>", lambda e: (self._step_from_var(), self.win.focus_set()))
        sp.bind("<MouseWheel>", lambda e: self.set_next(self.next_step + (1 if e.delta > 0 else -1)))
        self.step_spin = sp
        if compact:                                         # отдельной панельке черта слева не нужна
            for box in (self.size_box, self.text_box, self.step_box): box.winfo_children()[0].destroy()
        Tile(self.step_box, lambda: self.set_next(self.next_step + 1), text="+", width=28, height=30, font_size=12,
             tip="Больше").pack(side="left")
        Tile(self.step_box, lambda: self.set_next(1), text="с 1", height=30, tip="Начать нумерацию заново").pack(side="left", padx=(6, 0))
        return top, row2

    def _build_window(self, w, top, row2, marks=None):
        sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
        # картинка
        wrap = tk.Frame(w, bg=C["bg"], padx=10); wrap.pack(fill="both", expand=True)
        self.cv = tk.Canvas(wrap, width=self.disp.width, height=self.disp.height, bg=C["raw"], highlightthickness=1,
                            highlightbackground=C["line"], cursor="crosshair")
        self.cv.pack(anchor="center")
        self.img_id = self.cv.create_image(0, 0, anchor="nw")
        # подсказка: всегда две строки и не влияет на размер окна (иначе окно «дёргается» при наведении)
        self.hint = tk.Label(w, bg=C["bg"], fg=C["muted"], font=(F_UI, 9), anchor="nw", padx=10, pady=6,
                             justify="left", width=1, height=2)
        self.hint.pack(fill="x")

        self.cv.bind("<ButtonPress-1>", self._press)
        self.cv.bind("<Motion>", self._hover)
        self.cv.bind("<B1-Motion>", self._drag)
        self.cv.bind("<ButtonRelease-1>", self._release)
        self.cv.bind("<Button-3>", self.mark_menu)
        w.bind("<KeyPress>", self._key)
        self.set_tool("arrow")
        if marks:                                    # пришли из правки прямо на выделении — продолжаем с ними
            for mk in marks: self.marks.append(dict(mk)); self.history.append(("add", self.marks[-1]))
            self.version = 1
        self.redraw()
        W, H = self._window_size()
        x = max(0, (sw - W) // 2); y = max(0, (sh - H) // 2 - 20)
        w.geometry(f"{W}x{H}+{x}+{y}")          # размер окна задан явно — содержимое его больше не меняет
        self.hint.configure(wraplength=W - 24)
        w.bind("<Configure>", lambda e: e.widget is w and self.hint.configure(wraplength=max(200, e.width - 24)), add="+")
        w.lift(); w.focus_force()
        w.attributes("-topmost", True); w.after(400, lambda: w.attributes("-topmost", False))
        self.app.editors.append(self)

    def _window_size(self):
        w = self.win
        w.update_idletasks()
        wider = max(self.step_box.winfo_reqwidth(),                # «Номер» и «Текст» делают панель шире
                    self.text_box.winfo_reqwidth() - self.size_box.winfo_reqwidth())
        W = max(self._top.winfo_reqwidth(), self._row2.winfo_reqwidth() + wider, self.cv.winfo_reqwidth() + 22, 640)
        H = w.winfo_reqheight()
        return W, H

    # --- несколько областей: столбиком или в ряд ---
    def _refresh_layout_btns(self):
        for k, t in getattr(self, "layout_btns", {}).items(): t.set(selected=k == self.layout)

    def _part_boxes(self, layout):
        pos, _ = layout_regions([im.size for im in self.parts], layout)
        return [(x, y, x + im.width, y + im.height) for (x, y), im in zip(pos, self.parts)]

    def set_layout(self, layout):
        """Переложить области; пометки переезжают вместе со своей областью. Ctrl+Z возвращает как было."""
        if not self.parts or layout == self.layout: return
        self.commit_text()
        old, new = self._part_boxes(self.layout), self._part_boxes(layout)
        shifts = []
        for mk in self.marks:
            x, y = mk["p1"]
            inside = [i for i, (l, t, r, b) in enumerate(old) if l <= x <= r and t <= y <= b]
            i = inside[0] if inside else min(range(len(old)), key=lambda k: (
                ((old[k][0] + old[k][2]) / 2 - x) ** 2 + ((old[k][1] + old[k][3]) / 2 - y) ** 2))
            dx, dy = new[i][0] - old[i][0], new[i][1] - old[i][1]
            if dx or dy:
                self._shift_mark(mk, dx, dy); shifts.append((mk, dx, dy))
        prev = self.layout
        self._apply_layout(layout)
        self._done(("layout", prev, layout, shifts))

    @staticmethod
    def _shift_mark(mk, dx, dy):
        mk["p1"] = (mk["p1"][0] + dx, mk["p1"][1] + dy); mk["p2"] = (mk["p2"][0] + dx, mk["p2"][1] + dy)

    def _apply_layout(self, layout):
        self.layout = self.app.multi_layout = layout
        self.img = compose_regions(self.parts, layout)
        w = self.win
        sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
        iw, ih = self.img.size
        self.scale = min(1.0, (sw * 0.9) / iw, (sh * 0.78) / ih)
        self.disp = self.img if self.scale == 1 else self.img.resize((max(1, int(iw * self.scale)),
                                                                      max(1, int(ih * self.scale))), Image.LANCZOS)
        self.cv.configure(width=self.disp.width, height=self.disp.height)
        self._refresh_layout_btns()
        self.redraw()
        W, H = self._window_size()
        x, y = w.winfo_x(), w.winfo_y()
        x = min(max(0, x), max(0, sw - W)); y = min(max(0, y), max(0, sh - H - 40))
        w.geometry(f"{W}x{H}+{x}+{y}")
        self.hint.configure(wraplength=W - 24)

    # --- оформление панели ---
    def _tip(self, widget, text):
        widget.bind("<Enter>", lambda e: self.hint.configure(text=text), add="+")
        widget.bind("<Leave>", lambda e: self.hint.configure(text=self._hint_text()), add="+")

    def _hint_text(self):
        if self.tool is None: return "Выберите инструмент"
        return (self.HINTS[self.tool] + "   ·   Нарисованное можно перетащить (курсор ✥), стрелку — за конец, область — растянуть за ручки. "
                "Enter — скопировать и закрыть, Ctrl+Z — отменить, правый клик по пометке — поверх/ниже/удалить, "
                "Ctrl+S — сохранить, P — закрепить")

    def _refresh_panel(self):
        for k, b in self.tool_btns.items():
            b.set(selected=k == self.tool)
        if self.hide_btn: self.hide_btn.set(selected=self.tool in self.HIDE)
        sel = self._selected()                            # выбрана пометка — панель показывает и меняет её
        kind = sel["tool"] if sel else ("text" if getattr(self, "text_edit", None) else self.tool)
        texting = kind == "text"
        cur = sel.get("color") if sel else self.colors.get(kind)
        size = sel.get("size", 2) if sel else self.size
        has_color = kind is not None and kind not in ("pixelate", "blur", "select", "ocr")
        has_size = kind in ("arrow", "line", "rect", "step")
        if sel and texting: self.tstyle.update(text_style(sel))
        for col, t in self.swatches.items():
            t.set(selected=has_color and col == cur, enabled=has_color)
        for s, t in self.size_btns.items():
            t.set(selected=has_size and s == size, enabled=has_size)
        if hasattr(self, "text_box"):                     # для подписи — шрифт и оформление вместо толщины
            if texting:
                self.size_box.pack_forget(); self._pack_opt(self.text_box)
                self._refresh_text_box()
            else:
                self.text_box.pack_forget(); self._pack_opt(self.size_box)
        self._refresh_history()
        self._show_opts(texting or has_size)
        self.hint.configure(text=self._hint_text())

    # --- оформление подписи (как в Word) ---
    def _build_text_box(self, opts, caption):
        """Шрифт, размер, Ж К Ч З, обводка, плашка — видно, когда выбран «Текст» или правится подпись."""
        bg = UI["bar2"]
        tb = self.text_box = tk.Frame(opts, bg=bg)
        divider(tb)
        mb = self.font_mb = tk.Menubutton(tb, text="", bg=C["surf"], fg=C["ink"], font=(F_UI, 9), relief="flat",
                                          bd=0, padx=8, pady=5, width=15, anchor="w", cursor="hand2",
                                          highlightthickness=1, highlightbackground=C["line"], activebackground=UI["tile_hover"])
        menu = tk.Menu(mb, tearoff=0)
        for key, label, fam, *_ in TEXT_FONTS:
            menu.add_command(label=label, font=(fam, 11), command=lambda k=key: self.set_text_style(font=k))
        mb.configure(menu=menu); mb.pack(side="left")
        Tooltip(mb, "Шрифт")
        Tile(tb, lambda: self.text_size_step(-1), text="−", width=26, height=30, font_size=12,
             tip="Меньше").pack(side="left", padx=(6, 0))
        self.fs_var = tk.StringVar()
        fe = tk.Entry(tb, width=3, textvariable=self.fs_var, font=(F_UI, 10, "bold"), justify="center", relief="flat",
                      bg=C["surf"], fg=C["ink"], highlightthickness=1, highlightbackground=C["line"], highlightcolor=C["accent"])
        fe.pack(side="left", ipady=4)
        def fs_typed(_=None):
            try: v = int(self.fs_var.get())
            except ValueError: return
            if 6 <= v <= 300: self.set_text_style(fs=v, refocus=False)
        fe.bind("<KeyRelease>", fs_typed)
        fe.bind("<Return>", lambda e: (fs_typed(), self._refocus_text(), self.text_edit or self.win.focus_set()) and "break")
        fe.bind("<MouseWheel>", lambda e: self.text_size_step(1 if e.delta > 0 else -1))
        Tooltip(fe, "Размер шрифта, пикселей")
        Tile(tb, lambda: self.text_size_step(1), text="+", width=26, height=30, font_size=12,
             tip="Больше").pack(side="left", padx=(0, 6))
        self.style_btns = {}
        for key, label, tf, tip in (("bold", "Ж", (F_UI, 11, "bold"), "Жирный   Ctrl+B"),
                                    ("italic", "К", (F_UI, 11, "italic"), "Курсив   Ctrl+I"),
                                    ("underline", "Ч", (F_UI, 11, "underline"), "Подчёркнутый   Ctrl+U"),
                                    ("strike", "З", (F_UI, 11, "overstrike"), "Зачёркнутый"),
                                    ("outline", "◌", (F_UI, 11, "bold"), "Обводка — читается на любом фоне")):
            t = Tile(tb, lambda k=key: self.set_text_style(**{k: not self.tstyle[k]}), text=label, width=30, height=30,
                     tfont=tf, tip=tip)
            t.pack(side="left", padx=1); self.style_btns[key] = t
        bgm = self.bg_mb = tk.Menubutton(tb, text="", bg=C["surf"], fg=C["ink"], font=(F_UI, 9), relief="flat", bd=0,
                                         padx=8, pady=5, cursor="hand2", highlightthickness=1,
                                         highlightbackground=C["line"], activebackground=UI["tile_hover"])
        bmenu = tk.Menu(bgm, tearoff=0)
        for key, label in TEXT_BG:
            bmenu.add_command(label=label, command=lambda k=key: self.set_text_style(bg=k))
        bgm.configure(menu=bmenu); bgm.pack(side="left", padx=(6, 0))
        Tooltip(bgm, "Фон под текстом")
        self._refresh_text_box()

    def _refresh_text_box(self):
        st = self.tstyle
        label, fam, *_ = TEXT_FONT.get(st["font"], TEXT_FONT["segoe"])
        self.font_mb.configure(text=label.split(" — ")[0] + "  ▾", font=(fam, 9))
        if self.fs_var.get() != str(st["fs"]): self.fs_var.set(str(st["fs"]))
        for k, t in self.style_btns.items():
            t.set(selected=bool(st[k]), enabled=not (k == "outline" and st["bg"] != "none"))
        self.bg_mb.configure(text="Фон: " + dict(TEXT_BG)[st["bg"]].lower() + "  ▾")

    def text_size_step(self, d):
        cur = self.tstyle["fs"]
        if d > 0: nxt = next((v for v in TEXT_SIZES if v > cur), min(300, cur + 16))
        else: nxt = next((v for v in reversed(TEXT_SIZES) if v < cur), max(6, cur - 2))
        self.set_text_style(fs=nxt)

    def set_text_style(self, refocus=True, **kw):
        """Меняем оформление: сразу видно в поле ввода; правится подпись — применится к ней."""
        self.tstyle.update(kw)
        sel = self._selected()
        if sel and sel["tool"] == "text": self._restyle(sel, **{**text_style(sel), **kw})
        self._refresh_text_box()
        self._style_text_widget()
        if refocus: self._refocus_text()

    def _refocus_text(self):
        te = getattr(self, "text_edit", None)
        if te:
            try: te["widget"].focus_set()
            except Exception: pass

    def _style_text_widget(self):
        te = getattr(self, "text_edit", None)
        if not te: return
        st, txt = self.tstyle, te["widget"]
        col = self.colors["text"]
        fam = TEXT_FONT.get(st["font"], TEXT_FONT["segoe"])[1]
        styles = " ".join(n for n, on in (("bold", st["bold"]), ("italic", st["italic"]), ("underline", st["underline"]),
                                          ("overstrike", st["strike"])) if on)
        rgb = _rgb(col)
        light = sum(rgb) > 600
        if st["bg"] == "fill": bgc, fg = col, "#%02x%02x%02x" % _contrast(rgb)
        elif st["bg"] == "light": bgc, fg = "#ffffff", col
        else: bgc, fg = ("#3a3f47" if light else "#ffffff"), col
        txt.configure(font=(fam, -max(6, round(st["fs"] * self.scale)), styles), fg=fg, bg=bgc, insertbackground=fg)
        if te.get("w"): txt.configure(padx=text_pad(st, self.scale), pady=text_pad(st, self.scale))
        self._grow_text()

    def _grow_text(self, _=None):
        te = getattr(self, "text_edit", None)
        if not te: return
        txt = te["widget"]
        if te.get("w"):                                  # подпись-рамка: ширина задана, текст переносится
            import tkinter.font as tkfont
            txt.configure(wrap="word", width=1, height=1)
            W = max(20, round(te["w"] * self.scale))
            self.cv.itemconfigure(te["win"], width=W)
            txt.update_idletasks()
            try: n = txt.count("1.0", "end", "displaylines"); n = n[0] if isinstance(n, tuple) else n
            except Exception: n = None
            n = max(1, n or len(txt.get("1.0", "end-1c").split("\n")))
            ls = tkfont.Font(font=txt.cget("font")).metrics("linespace")
            pady = int(txt.cget("pady")) + 3
            self.cv.itemconfigure(te["win"], height=max(round(te.get("h", 0) * self.scale), n * ls + 2 * pady))
        else:
            lines = txt.get("1.0", "end-1c").split("\n")
            txt.configure(wrap="none", width=max(6, max(len(l) for l in lines) + 2), height=max(1, len(lines)))
            self.cv.itemconfigure(te["win"], width=0, height=0)
        self._draw_text_grips()

    @property
    def GRIP(self):
        return round(5 * ui_scale(self.cv))

    def _grips_for(self, l, t, r, b, all8=False):
        g = {"e": (r, (t + b) / 2), "s": ((l + r) / 2, b), "se": (r, b)}
        if all8:                                          # область, рамка, маркер — за любой угол и сторону
            g.update({"nw": (l, t), "n": ((l + r) / 2, t), "ne": (r, t), "w": (l, (t + b) / 2), "sw": (l, b)})
        return g

    def _area_screen_box(self, mk):
        (x1, y1), (x2, y2) = mk["p1"], mk["p2"]
        k = self.scale
        return (min(x1, x2) * k + self.ox, min(y1, y2) * k + self.oy, max(x1, x2) * k + self.ox, max(y1, y2) * k + self.oy)

    def _draw_frame(self, box, tag, grips=True, all8=False):
        """Пунктирная рамка вокруг подписи/пометки и ручки (справа, снизу, в углу) — тянуть, как рамку."""
        cv = self.cv
        cv.delete(tag)
        if not box: return
        l, t, r, b = box
        cv.create_rectangle(l - 2, t - 2, r + 2, b + 2, outline=C["accent"], dash=(4, 3), width=1, tags=(tag,))
        if grips:
            g = self.GRIP
            for x, y in self._grips_for(l - 2, t - 2, r + 2, b + 2, all8).values():
                cv.create_rectangle(x - g, y - g, x + g, y + g, fill="#ffffff", outline=C["accent"], tags=(tag,))
        cv.tag_raise(tag)

    def _edit_box(self):
        te = self.text_edit
        if not te: return None
        self.cv.update_idletasks()
        return self.cv.bbox(te["win"])

    def _draw_text_grips(self):
        self._draw_frame(self._edit_box() if self.text_edit else None, "tgrip")

    def _mark_screen_box(self, mk):
        if mk["tool"] == "text": l, t, r, b = text_layout(mk)[-1]
        else: l, t, r, b = mark_bbox(mk)
        k = self.scale
        return (l * k + self.ox, t * k + self.oy, r * k + self.ox, b * k + self.oy)

    def _draw_selection(self):
        mk = getattr(self, "sel_mark", None)
        if mk is not None and (mk not in self.marks or mk.get("_hidden")): mk = self.sel_mark = None
        if mk is not None and mk["tool"] in ("arrow", "line"):
            self._draw_end_dots(mk)                         # стрелка, линия — точки на концах и посередине
        elif mk is not None and mk["tool"] == "step":
            self.cv.delete("msel")                          # номер — тонкое кольцо вокруг кружка
            cx, cy = self._scr(mk["p1"]); rr = MARK_STEP_R[mk.get("size", 2)] * self.scale + 5
            self.cv.create_oval(cx - rr, cy - rr, cx + rr, cy + rr, outline=C["accent"], width=2, tags=("msel",))
        elif mk is not None and mk["tool"] in AREA_TOOLS:
            self._draw_frame(self._area_screen_box(mk), "msel", grips=True, all8=True)
        else:
            self._draw_frame(self._mark_screen_box(mk) if mk else None, "msel", grips=bool(mk and mk["tool"] == "text"))
        look = mk and (id(mk), mk.get("color"), mk.get("size"), mk["tool"] == "text" and tuple(text_style(mk).items()))
        if look != getattr(self, "_panel_look", None):      # выбрали другую пометку или её вид изменился
            self._panel_look = look; self._refresh_panel()

    def _scr(self, p):
        return p[0] * self.scale + self.ox, p[1] * self.scale + self.oy

    def _end_points(self, mk):
        a, b = self._scr(mk["p1"]), self._scr(mk["p2"])
        return {"p1": a, "p2": b, "move": ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)}

    def _draw_end_dots(self, mk):
        """Выбранная стрелка или линия: круглые точки на концах (тянуть — повернуть, удлинить) и посередине
        (тянуть — перенести целиком). Без рамки."""
        cv = self.cv
        cv.delete("msel")
        g = self.GRIP + 2
        for key, (x, y) in self._end_points(mk).items():
            if key == "move":
                r = max(3, g - 1)
                cv.create_oval(x - r - 1, y - r - 1, x + r + 1, y + r + 1, fill="#ffffff", outline="", tags=("msel",))
                cv.create_oval(x - r + 1, y - r + 1, x + r - 1, y + r - 1, fill=C["accent"], outline="", tags=("msel",))
            else:
                cv.create_oval(x - g - 1, y - g - 1, x + g + 1, y + g + 1, fill="", outline="#ffffff", width=3, tags=("msel",))
                cv.create_oval(x - g, y - g, x + g, y + g, fill="#ffffff", outline=C["accent"], width=2, tags=("msel",))
        cv.tag_raise("msel")

    def _grip_at(self, e):
        """Ручка рамки подписи под курсором: ("edit" | "mark", "e" | "s" | "se") или None."""
        tol = self.GRIP + round(4 * ui_scale(self.cv))
        mk = getattr(self, "sel_mark", None)
        if mk is not None and mk in self.marks and mk["tool"] in ("arrow", "line") and self.tool not in ("text", "step"):
            for key, (x, y) in self._end_points(mk).items():   # точки выбранной стрелки
                if (e.x - x) ** 2 + (e.y - y) ** 2 <= (tol + 1) ** 2: return "end", key
        cands = []
        if self.text_edit: cands.append(("edit", self._edit_box()))
        mk = getattr(self, "sel_mark", None)
        if mk is not None and mk in self.marks and mk["tool"] == "text": cands.append(("mark", self._mark_screen_box(mk)))
        if mk is not None and mk in self.marks and mk["tool"] in AREA_TOOLS: cands.append(("area", self._area_screen_box(mk)))
        for kind, box in cands:
            if not box: continue
            l, t, r, b = box
            for h, (x, y) in self._grips_for(l - 2, t - 2, r + 2, b + 2, kind == "area").items():
                if abs(e.x - x) <= tol and abs(e.y - y) <= tol: return kind, h
        return None

    def _start_resize(self, e, kind, h):
        p = self._pt(e)
        if kind == "end":                                  # точка стрелки — обычное перетаскивание конца или целиком
            mk = self.sel_mark
            self.moving = (mk, h, p, dict(mk)); return
        if kind == "area":
            mk = self.sel_mark
            (x1, y1), (x2, y2) = mk["p1"], mk["p2"]
            self.resizing = {"kind": "area", "h": h, "start": p, "before": dict(mk),
                             "box0": (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))}
            return
        if kind == "edit":
            te = self.text_edit
            l, t, r, b = self._edit_box()
            if not te.get("w"):                             # обычная подпись становится рамкой
                te["w"] = (r - l) / self.scale; te["h"] = (b - t) / self.scale
            self.resizing = {"kind": "edit", "h": h, "start": p, "w0": te["w"], "h0": te.get("h", 0)}
        else:
            mk = self.sel_mark
            before = dict(mk)
            if not mk.get("w"):                             # обычная подпись становится рамкой того же размера
                l, t, r, b = text_layout(mk)[-1]
                mk["p1"] = mk["p2"] = (l, t); mk["w"] = r - l; mk["h"] = b - t
            self.resizing = {"kind": "mark", "h": h, "start": p, "w0": mk["w"], "h0": mk.get("h", 0), "before": before}

    def _do_resize(self, e):
        rz = self.resizing
        p = self._pt(e)
        dx, dy = p[0] - rz["start"][0], p[1] - rz["start"][1]
        if rz["kind"] == "area":                         # растянуть / сузить область за угол или сторону
            l, t, r, b = rz["box0"]; h = rz["h"]
            if "w" in h: l += dx
            if "e" in h: r += dx
            if "n" in h: t += dy
            if "s" in h: b += dy
            if e.state & 0x1 and len(h) == 2:              # Shift — сохранить пропорции
                ow, oh = rz["box0"][2] - rz["box0"][0], rz["box0"][3] - rz["box0"][1]
                k = max(abs(r - l) / (ow or 1), abs(b - t) / (oh or 1))
                if "w" in h: l = r - ow * k
                else: r = l + ow * k
                if "n" in h: t = b - oh * k
                else: b = t + oh * k
            W, H = self.img.size
            l, r = sorted((min(max(0, l), W), min(max(0, r), W))); t, b = sorted((min(max(0, t), H), min(max(0, b), H)))
            mk = self.sel_mark
            mk["p1"], mk["p2"] = (l, t), (max(r, l + 3), max(b, t + 3))
            self._schedule(); return
        w = max(20, rz["w0"] + dx) if "e" in rz["h"] else rz["w0"]
        h = max(10, rz["h0"] + dy) if "s" in rz["h"] else rz["h0"]
        if rz["kind"] == "edit":
            self.text_edit["w"], self.text_edit["h"] = w, h
            self._grow_text()
        else:
            self.sel_mark["w"], self.sel_mark["h"] = w, h
            self._schedule()

    def _end_resize(self):
        rz, self.resizing = self.resizing, None
        if rz["kind"] == "edit":
            self._refocus_text(); return
        mk = self.sel_mark
        if mk != rz["before"]: self._done(("edit", mk, rz["before"], dict(mk)))
        else: self.redraw()

    def _text_entry(self, e, p, mk=None, box=None):
        """Поле подписи прямо на картинке. Enter — готово, Shift+Enter — новая строка, Esc — отмена.
        mk — уже нарисованная подпись: правим её текст и оформление. box — (ширина, высота) подписи-рамки."""
        self.commit_text()
        w = h = None
        if mk is not None:                               # оформление и цвет — как у этой подписи
            self.tstyle.update(text_style(mk)); self.colors["text"] = mk.get("color", self.colors["text"])
            p = mk["p1"]; w, h = mk.get("w"), mk.get("h")
        elif box:
            w, h = box
        x, y = p[0] * self.scale + self.ox, p[1] * self.scale + self.oy
        ip = text_pad(self.tstyle, self.scale) if w else 2
        txt = tk.Text(self.cv, wrap="none", undo=True, height=1, width=8, relief="flat", bd=0, padx=ip, pady=0,
                      highlightthickness=0)
        win_id = self.cv.create_window(x if w else x - 4, y if w else y - 2, window=txt, anchor="nw")
        self.text_edit = {"widget": txt, "win": win_id, "p": p, "mk": mk, "before": dict(mk) if mk else None,
                          "w": w, "h": h or 0}
        self.sel_mark = None
        if mk is not None:
            if mk in self.marks and mk is not self.marks[-1]: self.reorder(mk, "top")   # правим — поверх остальных
            self.sel_mark = None
            txt.insert("1.0", mk.get("text", ""))
            mk["_hidden"] = True; self.redraw()
        text_clipboard(txt)
        def newline(_=None):
            txt.insert("insert", "\n"); self._grow_text(); return "break"
        def style_key(ev):
            k, sym = (ev.keycode if IS_WIN else None), ev.keysym.lower()
            for key, vk, syms in (("bold", 66, ("b", "cyrillic_i")), ("italic", 73, ("i", "cyrillic_sha")),
                                  ("underline", 85, ("u", "cyrillic_ghe"))):
                if k == vk or sym in syms:
                    self.set_text_style(**{key: not self.tstyle[key]}); return "break"
        txt.bind("<Control-KeyPress>", style_key, add="+")
        txt.bind("<Return>", lambda ev: (self.commit_text(), "break")[1])
        txt.bind("<KP_Enter>", lambda ev: (self.commit_text(), "break")[1])
        txt.bind("<Shift-Return>", newline)
        txt.bind("<Escape>", lambda ev: (self.commit_text(ok=False), "break")[1])
        txt.bind("<KeyRelease>", self._grow_text, add="+")
        txt.bind("<<Changed>>", self._grow_text)
        self._style_text_widget()
        self._refresh_panel()
        txt.focus_set()

    def commit_text(self, ok=True):
        """Закончить ввод подписи: добавить новую или применить правку к старой."""
        te = getattr(self, "text_edit", None)
        if not te: return
        self.text_edit = None
        try: text = te["widget"].get("1.0", "end-1c").rstrip()
        except Exception: text = ""
        try: self.cv.delete(te["win"]); te["widget"].destroy(); self.cv.delete("tgrip")
        except Exception: pass
        mk = te["mk"]
        style = {k: self.tstyle[k] for k in TEXT_DEFAULT}
        if te.get("w"): style.update(w=te["w"], h=te.get("h", 0))      # подпись-рамка
        color = self.colors["text"]
        if mk is not None:
            mk.pop("_hidden", None)
            if ok and not text and mk in self.marks:      # стёрли весь текст — подписи больше нет
                i = self.marks.index(mk); self.marks.pop(i); self._done(("del", i, mk))
            elif ok:
                after = {**mk, "text": text, "color": color, **style}
                self.sel_mark = mk
                if after != mk:
                    mk.clear(); mk.update(after); self._done(("edit", mk, te["before"], dict(mk)))
                else: self.redraw()
            else: self.redraw()
        elif ok and text:
            p = te["p"]
            self._add({"tool": "text", "p1": p, "p2": p, "text": text, "color": color, "size": self.size, **style})
            self.sel_mark = self.marks[-1]
        try: self.win.focus_set()
        except Exception: pass
        self._refresh_panel()

    # --- распознать текст в куске скриншота ---
    def ocr_area(self, p1, p2):
        """Текст из обведённого куска (без пометок — по исходной картинке); щелчок без обводки — весь скриншот."""
        (x1, y1), (x2, y2) = p1, p2
        l, t, r, b = int(min(x1, x2)), int(min(y1, y2)), int(round(max(x1, x2))), int(round(max(y1, y2)))
        if (r - l) * self.scale < 6 or (b - t) * self.scale < 6:
            crop, what = self.img, "весь скриншот"
        else:
            pad = 6                                       # небольшое поле вокруг текста — распознаётся лучше
            crop = self.img.crop((max(0, l - pad), max(0, t - pad), min(self.img.width, r + pad), min(self.img.height, b + pad)))
            what = "выделенный кусок"
            k = self.scale                                # рамка «распознаю» на месте обводки
            self._draw_frame((l * k + self.ox, t * k + self.oy, r * k + self.ox, b * k + self.oy), "ocrframe", grips=False)
            self.cv.after(900, lambda: self.cv.winfo_exists() and self.cv.delete("ocrframe"))
        if getattr(self.app, "busy", False) and getattr(self.app, "_ocr_running", False):
            self.app.toast("Подождите — предыдущее распознавание ещё идёт", kind="warn", secs=2); return
        self.app.toast(f"Распознаю текст: {what}…", secs=2)
        self.app.ocr(crop, "редактор скриншота")

    # --- слои: что поверх чего ---
    def reorder(self, mk, where):
        """Поменять порядок наложения: "top" — поверх всего, "up" — выше, "down" — ниже, "bottom" — под всем."""
        if mk not in self.marks: return
        i, n = self.marks.index(mk), len(self.marks)
        j = {"top": n - 1, "up": min(i + 1, n - 1), "down": max(i - 1, 0), "bottom": 0}[where]
        if j == i: return
        self.marks.pop(i); self.marks.insert(j, mk)
        self.sel_mark = mk
        self._done(("order", mk, i, j))

    def delete_mark(self, mk):
        if mk in self.marks:
            i = self.marks.index(mk)
            self._done(("del", i, self.marks.pop(i)))
        if getattr(self, "sel_mark", None) is mk: self.sel_mark = None; self.redraw()

    def mark_menu(self, e):
        """Правый клик по пометке — меню: слои, правка подписи, удалить."""
        x, y = self._pt(e)
        i = hit_mark(self.marks, x, y, tol=6 / self.scale)
        if i is None: return False
        mk = self.marks[i]
        self.sel_mark = mk; self.redraw()
        n = len(self.marks)
        m_ = tk.Menu(self.cv, tearoff=0, font=(F_UI, 10))
        top, bottom = i == n - 1, i == 0
        m_.add_command(label="Поверх всего", accelerator="Ctrl+Shift+]", command=lambda: self.reorder(mk, "top"),
                       state="disabled" if top else "normal")
        m_.add_command(label="Выше", accelerator="Ctrl+]", command=lambda: self.reorder(mk, "up"),
                       state="disabled" if top else "normal")
        m_.add_command(label="Ниже", accelerator="Ctrl+[", command=lambda: self.reorder(mk, "down"),
                       state="disabled" if bottom else "normal")
        m_.add_command(label="Под всем", accelerator="Ctrl+Shift+[", command=lambda: self.reorder(mk, "bottom"),
                       state="disabled" if bottom else "normal")
        m_.add_separator()
        if mk["tool"] == "text":
            m_.add_command(label="Изменить текст…", command=lambda: self._text_entry(e, mk["p1"], mk))
        m_.add_command(label="Удалить", accelerator="Del", command=lambda: self.delete_mark(mk))
        try: m_.tk_popup(e.x_root, e.y_root)
        finally: m_.grab_release()
        return True

    def layer_key(self, e):
        """Del — удалить выбранную пометку; Ctrl+] / Ctrl+[ — выше / ниже (с Shift — поверх всего / под всем)."""
        mk = getattr(self, "sel_mark", None)
        if mk is None or mk not in self.marks: return False
        k, sym, ctrl, shift = (e.keycode if IS_WIN else None), e.keysym.lower(), e.state & 0x4, e.state & 0x1
        if not ctrl and (k == 46 or sym == "delete"): self.delete_mark(mk); return True
        if ctrl and (k == 221 or sym in ("bracketright", "braceright", "cyrillic_hardsign")):
            self.reorder(mk, "top" if shift else "up"); return True
        if ctrl and (k == 219 or sym in ("bracketleft", "braceleft", "cyrillic_ha")):
            self.reorder(mk, "bottom" if shift else "down"); return True
        return False

    def text_at(self, e):
        """Подпись под курсором (для правки двойным щелчком)."""
        x, y = self._pt(e)
        i = hit_mark(self.marks, x, y, tol=4 / self.scale)
        return self.marks[i] if i is not None and self.marks[i]["tool"] == "text" else None

    def _refresh_history(self):
        if hasattr(self, "undo_btn"):
            self.undo_btn.set(enabled=bool(self.history)); self.redo_btn.set(enabled=bool(self.redo))

    def set_tool(self, k):
        self.tool = k; self._deselect_other(k); self._refresh_panel()
        if k == "step": self.step_box.pack(side="left")
        else: self.step_box.pack_forget()
        self.cv.configure(cursor=self._tool_cursor())

    def _selected(self):
        """Выбранная пометка, если её вид можно менять с панели (во время ввода подписи — нет)."""
        mk = getattr(self, "sel_mark", None)
        if mk is None or getattr(self, "text_edit", None) or not any(m is mk for m in self.marks): return None
        return mk

    def _restyle(self, mk, **kw):
        """Сменить цвет, толщину, шрифт уже нарисованного; Ctrl+Z возвращает."""
        before = dict(mk); mk.update(kw)
        if mk == before: return
        last = self.history[-1] if self.history else None
        if last and last[0] == "edit" and last[1] is mk and last[4:] == ("fs",) and self._only_fs(before, mk):
            self.history.pop(); before = last[2]             # размер шрифта щёлкают подряд — это одна правка
        self._done(("edit", mk, before, dict(mk)) + (("fs",) if self._only_fs(before, mk) else ()))

    @staticmethod
    def _only_fs(a, b):
        return {**a, "fs": 0} == {**b, "fs": 0}

    def _deselect_other(self, tool):
        """Взяли другой инструмент — цвет и толщина теперь для нового, а не для нарисованного раньше."""
        mk = getattr(self, "sel_mark", None)
        if mk is not None and tool not in (None, "select", mk["tool"]):
            self.sel_mark = None; self._draw_selection()

    def set_color(self, col):
        sel = self._selected()
        if sel and sel["tool"] not in ("pixelate", "blur"):
            self.colors[sel["tool"]] = col; self._restyle(sel, color=col); self._refresh_panel()
        elif getattr(self, "text_edit", None) or self.tool == "text":
            self.colors["text"] = col; self._refresh_panel(); self._style_text_widget(); self._refocus_text()
        else:
            self.colors[self.tool] = col; self._refresh_panel()

    def set_size(self, s):
        self.size = s
        sel = self._selected()
        if sel and sel["tool"] in ("arrow", "line", "rect", "step"): self._restyle(sel, size=s)
        self._refresh_panel()

    # --- рисование ---
    def _pt(self, e):
        return (min(self.img.width, max(0, (e.x - self.ox) / self.scale)),
                min(self.img.height, max(0, (e.y - self.oy) / self.scale)))

    def redraw(self):
        marks = self.marks + ([self.cur] if self.cur else [])
        self.photo = ImageTk.PhotoImage(render_marks(self.disp, marks, self.scale))
        self.cv.itemconfigure(self.img_id, image=self.photo)
        self._pending = False
        self._draw_selection()
        if self.text_edit: self._draw_text_grips()

    def _schedule(self):
        if not getattr(self, "_pending", False):
            self._pending = True
            self.win.after(16, self.redraw)

    def _tool_cursor(self):
        return "xterm" if self.tool == "text" else ("arrow" if self.tool == "select" else "crosshair")

    def _grab(self, p, tol):
        """Что схватить под курсором. «Выбрать» (и правка на выделении без инструмента) — любую пометку,
        инструмент рисования — только свои (текст — подписи, стрелка — стрелки…): рядом с чужой он просто рисует."""
        g = grab_mark(self.marks, *p, tol=tol)
        sm = getattr(self, "sel_mark", None)
        if sm is not None and sm in self.marks and self.tool not in ("text", "step"):
            # выбранная (активная) пометка — берётся за любую часть; «Текст» и «Номер» щелчком ставят своё
            si = self.marks.index(sm)
            if g is not None and g[0] == si: return g     # за край, концы, древко; изнутри — рисуем дальше

        if g is None and self.tool == "select":           # «Выбрать» — область можно взять и изнутри
            i = hit_mark(self.marks, *p, tol=tol / 2)
            if i is not None: return i, "move"
        if g is None or self.tool in (None, "select"): return g
        own = [mk if mk["tool"] == self.tool else {**mk, "tool": "_other", "p1": (-1e9, -1e9), "p2": (-1e9, -1e9)}
               for mk in self.marks]
        return grab_mark(own, *p, tol=tol)

    def _hover(self, e):
        if self.cur or self.moving or getattr(self, "resizing", None): return
        grip = self._grip_at(e)
        if grip:
            cur = "fleur" if grip[1] == "move" else ("tcross" if grip[0] == "end" else Region.CURSORS[grip[1]])
            if self.cv.cget("cursor") != cur: self.cv.configure(cursor=cur)
            return
        g = self._grab(self._pt(e), 8 / self.scale)
        cur = self._tool_cursor() if g is None else ("fleur" if g[1] == "move" else "tcross")
        if self.cv.cget("cursor") != cur: self.cv.configure(cursor=cur)

    def _press(self, e, dbl=None):
        if dbl is None: dbl = is_double_click(e)
        if dbl and not self.text_edit:                     # двойной щелчок по подписи — править её
            mk = self.text_at(e)
            if mk: self._text_entry(e, mk["p1"], mk); return
        grip = self._grip_at(e)
        if grip:                                           # ручка рамки подписи — растянуть / сузить
            self._start_resize(e, *grip); return
        if self.text_edit:                                 # щелчок мимо поля — подпись готова
            self.commit_text(); return
        self.win.focus_set()
        p = self._pt(e)
        g = self._grab(p, 8 / self.scale)
        if g is not None:                                  # схватили нарисованное — двигаем
            i, mode = g
            mk = self.marks[i]
            self._was_selected = self.sel_mark is mk
            if i != len(self.marks) - 1: self.reorder(mk, "top")    # выбранная — поверх остальных
            self.sel_mark = mk
            self.moving = (mk, mode, p, dict(mk))
            self._draw_selection()
            return
        if getattr(self, "sel_mark", None) is not None:
            self.sel_mark = None; self._draw_selection()
        if self.tool == "select": return                   # «Выбрать» по пустому месту — снять выбор
        if self.tool == "ocr":                            # обвести кусок — распознать в нём текст
            self.cur = {"tool": "ocrbox", "p1": p, "p2": p}; return
        if self.tool == "text":                           # щелчок — подпись, протянуть — подпись-рамка
            self.cur = {"tool": "textbox", "p1": p, "p2": p}; return
        if self.tool == "step":
            self._step_from_var()
            n = self.next_step
            self._add({"tool": "step", "p1": p, "p2": p, "n": n, "color": self.colors["step"], "size": self.size})
            self.set_next(n + 1)
            return
        self.cur = {"tool": self.tool, "p1": p, "p2": p, "color": self.colors[self.tool], "size": self.size}

    def _drag(self, e):
        if getattr(self, "resizing", None): self._do_resize(e); return
        if self.cur and self.cur["tool"] in ("textbox", "ocrbox"):
            self.cur["p2"] = self._pt(e)
            (x1, y1), (x2, y2) = self.cur["p1"], self.cur["p2"]
            k = self.scale
            self._draw_frame((min(x1, x2) * k + self.ox, min(y1, y2) * k + self.oy,
                              max(x1, x2) * k + self.ox, max(y1, y2) * k + self.oy), "tgrip", grips=False)
            return
        if self.moving:
            mk, mode, start, before = self.moving
            p = self._pt(e)
            end = p
            if mode != "move" and e.state & 0x1:           # Shift — ровно, относительно другого конца
                other = before["p1" if mode == "p2" else "p2"]
                end = snap_point(other, p, mk["tool"])
            nm = moved_mark(before, mode, p[0] - start[0], p[1] - start[1], end)
            mk["p1"], mk["p2"] = nm["p1"], nm["p2"]
            self._schedule(); return
        if not self.cur: return
        p = self._pt(e)
        if e.state & 0x1: p = snap_point(self.cur["p1"], p, self.cur["tool"])
        self.cur["p2"] = p
        self._schedule()

    def _release(self, e):
        if getattr(self, "resizing", None): self._end_resize(); return
        if self.cur and self.cur["tool"] == "ocrbox":
            mk, self.cur = self.cur, None
            self.cv.delete("tgrip")
            self.ocr_area(mk["p1"], self._pt(e)); return
        if self.cur and self.cur["tool"] == "textbox":
            mk, self.cur = self.cur, None
            self.cv.delete("tgrip")
            (x1, y1), (x2, y2) = mk["p1"], self._pt(e)
            if abs(x2 - x1) * self.scale > 12 and abs(y2 - y1) * self.scale > 8:
                self._text_entry(e, (min(x1, x2), min(y1, y2)), box=(abs(x2 - x1), abs(y2 - y1)))
            else:
                self._text_entry(e, mk["p1"])
            return
        if self.moving:
            mk, mode, start, before = self.moving
            self.moving = None
            if (mk["p1"], mk["p2"]) != (before["p1"], before["p2"]):
                self._done(("edit", mk, before, dict(mk)))
            elif mk["tool"] == "text" and self.tool == "text" and getattr(self, "_was_selected", False):
                self._text_entry(e, mk["p1"], mk)             # второй щелчок «Текстом» по подписи — править её
            else:
                self.redraw()
            return
        if not self.cur: return
        p = self._pt(e)
        if e.state & 0x1: p = snap_point(self.cur["p1"], p, self.cur["tool"])
        self.cur["p2"] = p
        mk, self.cur = self.cur, None
        (x1, y1), (x2, y2) = mk["p1"], mk["p2"]
        small = math.hypot(x2 - x1, y2 - y1) < 4 if mk["tool"] in ("arrow", "line") else (abs(x2 - x1) < 3 or abs(y2 - y1) < 3)
        if small:                                          # щелчок без протягивания по нарисованному — сделать его активным
            i = hit_mark(self.marks, *p, tol=6 / self.scale)
            if i is not None:
                mk_hit = self.marks[i]
                if i != len(self.marks) - 1: self.reorder(mk_hit, "top")
                self.sel_mark = mk_hit
            self.redraw(); return
        self._add(mk)

    def _add(self, mk):
        self.marks.append(mk)
        self.sel_mark = mk                                  # только что нарисованное — выбрано: можно сразу растянуть
        self._done(("add", mk))

    def _done(self, op):
        self.history.append(op); self.redo.clear(); self.version += 1; self.redraw(); self._refresh_history()

    def _delete_at(self, e):
        x, y = self._pt(e)
        i = hit_mark(self.marks, x, y, tol=6 / self.scale)
        if i is not None:
            self._done(("del", i, self.marks.pop(i)))

    def set_next(self, n):
        self.next_step = max(1, min(999, int(n)))
        self.app.next_step = self.next_step
        if self.step_var.get() != str(self.next_step): self.step_var.set(str(self.next_step))

    def _step_from_var(self):
        try: v = int(self.step_var.get())
        except ValueError: return
        if 1 <= v <= 999 and v != self.next_step: self.set_next(v)

    def undo(self):
        if not self.history: return
        op = self.history.pop()
        if op[0] == "add" and op[1]["tool"] == "step" and op[1].get("n") == self.next_step - 1:
            self.set_next(op[1]["n"])                     # отменили последний номер — счётчик назад
        if op[0] == "add": self.marks.remove(op[1])
        elif op[0] == "edit": op[1].clear(); op[1].update(op[2])
        elif op[0] == "order": self.marks.remove(op[1]); self.marks.insert(op[2], op[1])
        elif op[0] == "layout":
            for mk, dx, dy in op[3]: self._shift_mark(mk, -dx, -dy)
            self._apply_layout(op[1])
        else: self.marks.insert(op[1], op[2])
        self.redo.append(op); self.version += 1; self.redraw(); self._refresh_history()

    def do_redo(self):
        if not self.redo: return
        op = self.redo.pop()
        if op[0] == "add" and op[1]["tool"] == "step": self.set_next(max(self.next_step, op[1].get("n", 0) + 1))
        if op[0] == "add": self.marks.append(op[1])
        elif op[0] == "edit": op[1].clear(); op[1].update(op[3])
        elif op[0] == "order": self.marks.remove(op[1]); self.marks.insert(op[3], op[1])
        elif op[0] == "layout":
            for mk, dx, dy in op[3]: self._shift_mark(mk, dx, dy)
            self._apply_layout(op[2])
        else: self.marks.remove(op[2])
        self.history.append(op); self.version += 1; self.redraw(); self._refresh_history()

    def _key(self, e):
        if isinstance(e.widget, (tk.Entry, tk.Spinbox, tk.Text)): return
        if self.layer_key(e): return
        k, sym, ctrl = (e.keycode if IS_WIN else None), e.keysym.lower(), e.state & 0x4
        if ctrl:
            if k == 90 or sym in ("z", "cyrillic_ya"): self.undo()
            elif k == 89 or sym in ("y", "cyrillic_en"): self.do_redo()
            elif k == 67 or sym in ("c", "cyrillic_es"): self.copy()
            elif k == 83 or sym in ("s", "cyrillic_yeru"): self.save()
            return
        if sym == "escape": self.close(); return
        if sym in ("return", "kp_enter"): self.copy(close=True); return   # Enter — скопировать и закрыть, как на панели скриншота
        if k == 80 or sym in ("p", "cyrillic_ze"): self.pin_result(); return
        for key, _, _, vk, syms in self.TOOLS:
            if k == vk or sym in syms: self.set_tool(key); return

    # --- результат ---
    def result(self):
        self.commit_text()
        return render_marks(self.img, self.marks)

    def copy(self, close=False):
        ok = copy_image(self.result())
        self.app.beep(ok)
        self.app.toast("Скриншот с пометками скопирован" if ok else "Не удалось скопировать картинку",
                       kind="ok" if ok else "bad", secs=2)
        if ok and SHOT_AUTOSAVE: self._autosave()
        if ok: self.saved_version = self.version
        if ok and close: self.close(force=True)

    def _autosave(self):
        try: save_shot(self.result())
        except Exception: pass

    def save(self):
        try:
            path = save_shot(self.result())
            self.saved_version = self.version
            self.app.toast(f"Сохранено\n{path}", secs=4, on_click=lambda: reveal_file(path))
        except Exception as ex:
            self.app.toast(f"Не удалось сохранить: {ex}", kind="bad", secs=6)

    def save_as(self):
        from tkinter import filedialog
        path = filedialog.asksaveasfilename(parent=self.win, title="Сохранить скриншот", defaultextension=".png",
                                            initialdir=next((d for d in (dated_dir(shot_dir()), shot_dir()) if os.path.isdir(d)), os.path.expanduser("~")),
                                            initialfile=f"Скриншот {datetime.datetime.now():%Y-%m-%d %H-%M-%S}.png",
                                            filetypes=[("PNG", "*.png"), ("JPEG", "*.jpg")])
        if path:
            self.result().save(path)
            self.saved_version = self.version
            self.app.toast(f"Сохранено\n{path}", secs=4, on_click=lambda: reveal_file(path))

    def pin_result(self):
        res = self.result()
        if SHOT_AUTOSAVE: self._autosave()
        if self.pin and self.pin in self.app.pins:           # открыт из закреплённого — обновляем его
            self.pin.img = res; self.pin._render()
        else:
            x, y = self.origin or (self.win.winfo_rootx() + 20, self.win.winfo_rooty() + 60)
            PinWindow(self.app, res, x, y)
        self.saved_version = self.version
        self.close(force=True)

    def close(self, force=False):
        if not force and self.marks and self.version != self.saved_version:
            from tkinter import messagebox
            if not messagebox.askyesno("Закрыть редактор", "Пометки не скопированы и не сохранены. Закрыть всё равно?",
                                       parent=self.win):
                return
        if self in self.app.editors: self.app.editors.remove(self)
        try: self.win.destroy()
        except Exception: pass


class InlineEditor(ShotEditor):
    """Пометки прямо на выделенной области (как в Lightshot): панель инструментов у рамки, рисование
    на затемнении. Пока инструмент не выбран, мышью можно выделить другую область."""

    def __init__(self, app, img, cv, ox, oy, win):
        self._init_state(app, img)
        self.tool = None
        self.win, self.cv, self.ox, self.oy = win, cv, ox, oy
        self.scale, self.disp = 1.0, self.img
        self.panel = tk.Frame(cv, bg=UI["bar"], highlightthickness=1, highlightbackground=C["line"])
        self.hint = tk.Label(self.panel)                     # подсказки — во всплывающих подсказках кнопок
        self.panel_id = self.opts_id = None; self.opts_on = False
        self._top, self.optbar = self._build_panel(self.panel, tile_w=60, tile_h=48, compact=True)
        self._top.pack(fill="both", expand=True)
        self.img_id = cv.create_image(ox, oy, anchor="nw")
        self._refresh_panel()
        self.redraw()

    def place_panel(self, x, y, anchor):
        self.panel_id = self.cv.create_window(x, y, window=self.panel, anchor=anchor)
        self.opts_id = self.cv.create_window(x, y, window=self.optbar, anchor="nw", state="hidden")

    def panel_size(self):
        self.panel.update_idletasks()
        return self.panel.winfo_reqwidth(), self.panel.winfo_reqheight()

    def _show_opts(self, on):
        """Панелька толщины, шрифта или номера — только когда она что-то меняет."""
        self.opts_on = on
        if self.opts_id and self.panel_id:
            seen = self.cv.itemcget(self.panel_id, "state") != "hidden"
            self.cv.itemconfigure(self.opts_id, state="normal" if on and seen else "hidden")

    def set_tool(self, k):
        if k == self.tool: k = None                           # повторный щелчок — снова выделение области
        self.tool = k; self._deselect_other(k); self._refresh_panel()
        if k == "step": self.step_box.pack(side="left")
        else: self.step_box.pack_forget()

    def inside(self, e):
        return (self.ox <= e.x <= self.ox + self.img.width) and (self.oy <= e.y <= self.oy + self.img.height)

    def wants(self, e):
        """Нажатие — для рисования (инструмент выбран, щелчок на выделении), по нарисованному или за ручку подписи."""
        if self._grip_at(e): return True
        if not self.inside(e): return False
        return self.tool is not None or self._grab(self._pt(e), 8) is not None

    def _tool_cursor(self):
        return "xterm" if self.tool == "text" else ("arrow" if self.tool == "select" else "crosshair")

    def _schedule(self):
        if not getattr(self, "_pending", False):
            self._pending = True
            self.cv.after(16, self.redraw)

    def redraw(self):
        if not self.cv.winfo_exists(): return
        super().redraw()
        try:
            for tag in self.cv.find_withtag("selrect"): self.cv.tag_raise(tag)
        except Exception: pass

    def destroy(self):
        for item in (self.img_id, self.panel_id, self.opts_id):
            if item: self.cv.delete(item)
        self.panel_id = self.opts_id = None
        try: self.panel.destroy(); self.optbar.destroy()
        except Exception: pass

    def rebase(self, img, ox, oy):
        """Рамку растянули или передвинули: новая картинка под редактором, пометки остаются на своих местах экрана."""
        dx, dy = self.ox - ox, self.oy - oy
        if dx or dy:
            seen = set()
            def shift(mk):
                if id(mk) in seen: return
                seen.add(id(mk))
                mk["p1"] = (mk["p1"][0] + dx, mk["p1"][1] + dy); mk["p2"] = (mk["p2"][0] + dx, mk["p2"][1] + dy)
            for mk in self.marks: shift(mk)
            for op in self.history + self.redo:              # и в истории — чтобы Ctrl+Z вернул на то же место
                for part in op[1:]:
                    if isinstance(part, dict): shift(part)
        self.img = img.convert("RGB"); self.disp = self.img
        self.ox, self.oy = ox, oy
        self.cv.coords(self.img_id, ox, oy)
        self.redraw()

    def adopt(self, other):
        """Переходим к другой области — тот же инструмент, цвета и толщина."""
        other.commit_text()
        self.colors, self.size, self.tstyle = other.colors, other.size, other.tstyle
        self.tool = other.tool
        self.set_next(self.app.next_step)
        self._refresh_panel()
        if self.tool == "step": self.step_box.pack(side="left")
        else: self.step_box.pack_forget()

    def key(self, e):
        """Клавиши редактора на затемнении: Ctrl+Z/Y и буквы инструментов (T занято «распознать текст»)."""
        if self.layer_key(e): return True
        k, sym, ctrl = (e.keycode if IS_WIN else None), e.keysym.lower(), e.state & 0x4
        if ctrl:
            if k == 90 or sym in ("z", "cyrillic_ya"): self.undo(); return True
            if k == 89 or sym in ("y", "cyrillic_en"): self.do_redo(); return True
            return False
        for key, _, _, vk, syms in self.TOOLS:
            if key != "text" and (k == vk or sym in syms): self.set_tool(key); return True
        return False


# ---------------------- несколько областей в одном кадре ----------------------
REGION_GAP = 8

def layout_regions(sizes, mode="column", gap=REGION_GAP):
    """Где лежит каждая область в общем кадре: столбиком (по левому краю) или в ряд (по верху).
    Возвращает (позиции, (ширина, высота))."""
    pos, x, y = [], 0, 0
    for w, h in sizes:
        pos.append((x, y))
        if mode == "row": x += w + gap
        else: y += h + gap
    if mode == "row":
        return pos, (max(1, x - gap), max(h for _, h in sizes))
    return pos, (max(w for w, _ in sizes), max(1, y - gap))

def compose_regions(images, mode="column", gap=REGION_GAP, bg=None):
    """Склеить картинки областей в одну. Промежутки белые, а рядом с овалом или контуром — того же цвета, что фон у них."""
    if len(images) == 1: return images[0]
    if bg is None: bg = shape_bg(images)
    pos, size = layout_regions([im.size for im in images], mode, gap)
    out = Image.new("RGB", size, bg)
    for im, p in zip(images, pos): out.paste(im.convert("RGB"), p)
    return out

def shift_marks(marks, dx, dy):
    return [moved_mark(mk, "move", dx, dy) for mk in marks]


def region_mask(shape, pts, size, ss=2):
    """Маска формы внутри рамки: овал или контур от руки (точки — в долях рамки). ss — сглаживание краёв."""
    W, H = max(1, size[0]), max(1, size[1])
    mask = Image.new("L", (W * ss, H * ss), 0); dr = ImageDraw.Draw(mask)
    if shape == "ellipse": dr.ellipse((0, 0, W * ss - 1, H * ss - 1), fill=255)
    else: dr.polygon([(x * (W * ss - 1), y * (H * ss - 1)) for x, y in pts], fill=255)
    return mask if ss == 1 else mask.resize((W, H), Image.BOX)

SHAPE_BGS = (("auto", "Авто"), ("black", "Чёрный"), ("white", "Белый"))

def edge_histogram(img, box, shape, pts):
    """Яркости картинки в полосе вдоль края овала или контура, изнутри (256 чисел). Считается по уменьшенной копии."""
    im = img.crop(box).convert("L"); k = 160 / max(im.size)
    if k < 1: im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.BOX)
    mask = region_mask(shape, pts, im.size).point(lambda v: 255 if v > 127 else 0)
    big = Image.new("L", (im.width + 12, im.height + 12), 0); big.paste(mask, (6, 6))     # поле: край рамки — тоже край фигуры
    inner = big.filter(ImageFilter.MinFilter(9)).crop((6, 6, 6 + im.width, 6 + im.height))
    return im.histogram(mask=ImageChops.subtract(mask, inner))

def pick_shape_bg(items):
    """Фон вокруг фигур, один на весь кадр. items — [(снимок, рамка, форма, точки), …].
    Авто — для контраста, чтобы фигуру было видно: у края тёмная картинка — белый, светлая — чёрный."""
    if SHOT_SHAPE_BG in ("black", "white"): return SHOT_SHAPE_BG
    hists = [edge_histogram(*it) for it in items if it[2] != "rect"]
    hist = [sum(v) for v in zip(*hists)]; total, acc = sum(hist), 0
    for level, n in enumerate(hist):
        acc += n
        if total and acc * 2 >= total: return "white" if level < 128 else "black"
    return "white"

def shaped_crop(img, box, shape="rect", pts=None, bg="black"):
    """Кусок картинки по форме выделения; за пределами овала или контура — фон bg."""
    im = img.crop(box)
    if shape == "rect": return im
    out = Image.composite(im, Image.new("RGB", im.size, bg), region_mask(shape, pts, im.size))
    out.info["shape_bg"] = bg
    return out

def shape_bg(images):
    """Цвет промежутков между областями: как фон вокруг овала или контура, если такие есть."""
    return next((im.info["shape_bg"] for im in images if "shape_bg" in im.info), "white")

def window_rects():
    """Окна на экране сверху вниз: [(рамка окна, [рамки его частей]), …] — для выделения ровно по краю."""
    if not IS_WIN: return []
    from ctypes import wintypes
    u, dwm, out = ctypes.WinDLL("user32"), ctypes.WinDLL("dwmapi"), []   # свои экземпляры: типы не мешают другим местам
    PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    u.EnumWindows.argtypes = [PROC, wintypes.LPARAM]
    u.EnumChildWindows.argtypes = [wintypes.HWND, PROC, wintypes.LPARAM]
    for fn in (u.IsWindowVisible, u.IsIconic): fn.argtypes = [wintypes.HWND]
    u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    u.GetLayeredWindowAttributes.argtypes = [wintypes.HWND, ctypes.c_void_p, ctypes.POINTER(wintypes.BYTE), ctypes.c_void_p]
    dwm.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    left = [3000]                                             # частей у окон бывает очень много — не дольше этого

    def rect_of(h, frame=False):
        r = wintypes.RECT()
        if not (frame and dwm.DwmGetWindowAttribute(h, 9, ctypes.byref(r), ctypes.sizeof(r)) == 0):   # без тени
            if not u.GetWindowRect(h, ctypes.byref(r)): return None
        return (r.left, r.top, r.right, r.bottom) if r.right - r.left >= 16 and r.bottom - r.top >= 16 else None

    def top(h, _):
        try:
            if not u.IsWindowVisible(h) or u.IsIconic(h): return True
            cloaked = wintypes.DWORD()
            dwm.DwmGetWindowAttribute(h, 14, ctypes.byref(cloaked), 4)
            ex, name = u.GetWindowLongW(h, -20), ctypes.create_unicode_buffer(64)
            u.GetClassNameW(h, name, 64)
            if cloaked.value or ex & 0x20 or name.value in ("Progman", "WorkerW"): return True   # невидимые, рабочий стол
            if ex & 0x80000:                                  # полностью прозрачное поверх всего
                alpha = wintypes.BYTE(1)
                if u.GetLayeredWindowAttributes(h, None, ctypes.byref(alpha), None) and alpha.value == 0: return True
            box = rect_of(h, True)
            if not box: return True
            kids = []
            def child(c, _):
                left[0] -= 1
                if u.IsWindowVisible(c):
                    r = rect_of(c)
                    if r:
                        r = (max(r[0], box[0]), max(r[1], box[1]), min(r[2], box[2]), min(r[3], box[3]))
                        if r[2] - r[0] >= 16 and r[3] - r[1] >= 16 and r != box: kids.append(r)
                return left[0] > 0
            if left[0] > 0: u.EnumChildWindows(h, PROC(child), 0)
            out.append((box, kids))
        except Exception:
            pass
        return True
    try: u.EnumWindows(PROC(top), 0)
    except Exception: pass
    return out


class Region:
    """Выделенная область на окне затемнения: рамка, ручки (растянуть или сузить), подпись с размером.
    Внутри — сама картинка в исходной яркости или редактор пометок."""
    HANDLE = 4
    CURSORS = {"nw": "top_left_corner", "ne": "top_right_corner", "sw": "bottom_left_corner",
               "se": "bottom_right_corner", "n": "top_side", "s": "bottom_side", "w": "left_side", "e": "right_side"}

    def __init__(self, o, box, outline="#4f8bff", dash=None):
        self.o, self.box, self.outline, self.dash = o, box, outline, dash
        self.ed, self.num, self.items = None, None, {}
        self.shape, self.pts, self.fast = "rect", None, False   # "ellipse" / "free" — точки контура в долях рамки

    def crop(self):
        """Что показать внутри рамки: за пределами овала или контура остаётся затемнение."""
        im = self.o.img.crop(self.box)
        if self.shape == "rect": return im
        return Image.composite(im, ImageEnhance.Brightness(im).enhance(0.45),
                               region_mask(self.shape, self.pts, im.size, 1 if self.fast else 2))

    def contains(self, x, y):
        l, t, r, b = self.box
        return l <= x <= r and t <= y <= b

    def handle_at(self, x, y, tol=7):
        """Какой край или угол под курсором: "nw", "n", … или None."""
        l, t, r, b = self.box
        if not (l - tol <= x <= r + tol and t - tol <= y <= b + tol): return None
        v = "n" if abs(y - t) <= tol else ("s" if abs(y - b) <= tol else "")
        h = "w" if abs(x - l) <= tol else ("e" if abs(x - r) <= tol else "")
        return (v + h) or None

    def handle_points(self):
        l, t, r, b = self.box
        cx, cy = (l + r) // 2, (t + b) // 2
        return {"nw": (l, t), "n": (cx, t), "ne": (r, t), "e": (r, cy), "se": (r, b), "s": (cx, b),
                "sw": (l, b), "w": (l, cy)}

    def draw(self, handles=True):
        cv, it = self.o.cv, self.items
        l, t, r, b = self.box
        self.fast = not handles                               # пока тянут — без сглаживания, чтобы не тормозило
        if self.ed:
            self.ed.rebase(self.crop(), l, t)
        elif r - l > 2 and b - t > 2:
            it["lit_img"] = ImageTk.PhotoImage(self.crop())
            if it.get("lit"): cv.itemconfigure(it["lit"], image=it["lit_img"]); cv.coords(it["lit"], l, t)
            else: it["lit"] = cv.create_image(l, t, image=it["lit_img"], anchor="nw")
        if it.get("rect"): cv.coords(it["rect"], l, t, r, b)
        else: it["rect"] = cv.create_rectangle(l, t, r, b, outline=self.outline, width=2, dash=self.dash, tags=("selrect",))
        cv.itemconfigure(it["rect"], width=2 if self.shape == "rect" else 1, dash=self.dash if self.shape == "rect" else (3, 3))
        if it.get("shape"): cv.delete(it.pop("shape"))
        if self.shape == "ellipse":
            it["shape"] = cv.create_oval(l, t, r, b, outline=self.outline, width=2, tags=("selrect",))
        elif self.shape == "free":
            it["shape"] = cv.create_polygon([c for x, y in self.pts for c in (l + x * (r - l), t + y * (b - t))], fill="",
                                            outline=self.outline, width=2, tags=("selrect",))
        label = (f"{self.num}  ·  " if self.num else "") + f"{r - l} × {b - t}"
        ly = t - 22 if t > 26 else b + 6
        if it.get("size"): cv.itemconfigure(it["size"], text=label); cv.coords(it["size"], l, ly)
        else: it["size"] = cv.create_text(l, ly, text=label, fill="white", font=(F_MONO, 10, "bold"), anchor="nw",
                                          tags=("selrect",))
        hs = it.setdefault("handles", {})
        H = self.HANDLE
        for k, (x, y) in self.handle_points().items():
            if not handles:
                if k in hs: cv.itemconfigure(hs[k], state="hidden")
                continue
            if k in hs: cv.coords(hs[k], x - H, y - H, x + H, y + H); cv.itemconfigure(hs[k], state="normal")
            else: hs[k] = cv.create_rectangle(x - H, y - H, x + H, y + H, fill="#ffffff", outline=self.outline,
                                              width=1, tags=("selrect",))
        for tag in cv.find_withtag("selrect"): cv.tag_raise(tag)

    def destroy(self):
        cv = self.o.cv
        for k in ("lit", "rect", "size", "shape"):
            if self.items.get(k): cv.delete(self.items[k])
        for h in self.items.get("handles", {}).values(): cv.delete(h)
        self.items.clear()
        if self.ed: self.ed.destroy(); self.ed = None


# ---------------------- приложение ----------------------
class App:
    def __init__(self):
        self.root = tk.Tk()
        self.root.withdraw()
        apply_theme(self.root)
        self.busy = False
        self.toast_win = None
        self.pins = []
        self.editors = []
        self.next_step = 1          # номер следующего шага в пометках — продолжается между скриншотами
        self.recorder = self.hud = None
        self.rec_saving = False
        self.results = ResultsWindow(self)
        self.hotkeys = HotkeyManager()
        self.tray = None
        self.settings_dlg = None
        SHOT_INDEX.busy = lambda: self.busy or getattr(self, "_ocr_running", False) or REC_STATE["on"]
        self.root.after(20000, SHOT_INDEX.kick)              # новые снимки, которые не успели прочитать
        self.root.after(50, self.poll)

    def open_settings(self):
        self.results.show(); self.results.show_page("settings"); self.results.win.focus_force()

    def admin_mode_changed(self, on):
        """Включили/выключили «поверх окон администратора» в настройках."""
        if on:
            if is_admin():
                ok = admin_task_install()
                self.toast("Работает с правами администратора" + ("" if ok else "\nЗадание Планировщика создать не удалось"),
                           kind="ok" if ok else "warn", secs=5)
                return
            exe, args = self_command()
            if shell_runas(exe, args + " --admin-setup"):
                events.put(("quit", None))  # новый экземпляр с правами администратора дождётся закрытия этого
                return
            save_settings({"RUN_AS_ADMIN": False})
            if self.settings_dlg: self.settings_dlg.v_admin.set(False); self.settings_dlg.base["v_admin"] = False; self.settings_dlg.mark()
            self.toast("Режим не включён: нет согласия на права администратора", kind="warn", secs=6)
        else:
            ok = admin_task_remove()
            msg = "Права администратора отключены"
            if is_admin(): msg += "\nВступит в силу после перезапуска сканера"
            if not ok: msg = "Не удалось удалить задание Планировщика «" + TASK_NAME + "»"
            self.toast(msg, kind="ok" if ok else "warn", secs=6)

    update_info, updating, settings_dlg = None, False, None

    def check_updates(self, manual=False):
        """Спросить GitHub в фоне. Сам по себе — молча; по просьбе — с ответом."""
        def work():
            try: found = find_update()
            except Exception as ex:
                if manual and getattr(ex, "code", None) != 404:   # 404 — выпусков ещё нет
                    events.put(("update_note", "Не удалось проверить обновления: нет связи с GitHub")); return
                found = None
                if not manual: return
            events.put(("update_found", (found, manual)))
        if manual: self.results.flash("Проверяю…")
        threading.Thread(target=work, daemon=True).start()

    def update_loop(self):
        if UPDATE_CHECK and not self.updating: self.check_updates()
        self.root.after(6 * 3600 * 1000, self.update_loop)

    def update_found(self, info, manual):
        self.update_info = info; self.results.refresh_update()
        if not info:
            if manual: self.results.flash("У вас последняя версия")
            return
        if manual: self.results.flash(f"Вышла версия {info['ver']}")
        elif UPDATE_SEEN != info["ver"]:
            self.toast(f"Вышла версия {info['ver']}\nОбновить можно в окне сканера, слева внизу", secs=8)
        try: save_settings({"UPDATE_SEEN": info["ver"]})
        except Exception: pass

    def install_update(self):
        if self.updating or not self.update_info: return
        if self.recorder or self.busy: self.results.flash("Сначала закончите запись или скриншот"); return
        info = self.update_info
        self.updating = True; self.results.refresh_update()
        def work():
            try: events.put(("update_data", download_update(info)))
            except UpdateError as ex: events.put(("update_note", f"Обновление не установлено: {ex}"))
            except Exception: events.put(("update_note", "Обновление не скачалось: нет связи с GitHub"))
        threading.Thread(target=work, daemon=True).start()

    def update_from_file(self):
        from tkinter import filedialog
        p = filedialog.askopenfilename(parent=self.results.win, title="Файл новой версии", filetypes=[("Файл сканера", "*.py")])
        if not p: return
        try:
            if self.recorder: raise UpdateError("сначала остановите запись")
            with open(p, "rb") as fh: data = fh.read(UPDATE_MAX)
            check_update_file(data); self.apply_update(data)
        except (UpdateError, OSError) as ex: self.update_note(f"Обновление не установлено: {ex}")

    def apply_update(self, data):
        try:
            if self.recorder: raise UpdateError("сначала остановите запись")
            start_update(data)
        except (UpdateError, OSError) as ex: self.update_note(f"Обновление не установлено: {ex}"); return
        events.put(("quit", None))                           # дальше работает сторож

    def update_note(self, text):
        self.updating = False; self.results.refresh_update()
        if self.results.win.state() != "withdrawn": self.results.flash(text)
        else: self.toast(text, kind="warn", secs=6)

    def set_theme(self, name):
        try: save_settings({"THEME": name})
        except Exception: pass                              # не записалось — тема всё равно включится до выхода
        self.root.after_idle(self.theme_changed)              # кнопка темы уничтожается — не внутри её же щелчка

    def theme_changed(self):
        if THEME != CUR["theme"]:
            apply_theme(self.root); self.results.rebuild()

    def settings_changed(self):
        self.theme_changed()
        self.results.refresh_labels()
        if self.tray:
            try:
                self.tray.title = f"{APP_TITLE} — {hotkey_label(HOTKEY_SELECT)}"
                self.tray.update_menu()
            except Exception: pass
        if self.results.win.state() != "withdrawn": self.results.flash("Настройки сохранены")
        else: self.toast(f"Настройки сохранены\n{hotkey_label(HOTKEY_SELECT)} — код\n{hotkey_label(HOTKEY_SCREEN)} — весь экран\n{hotkey_label(HOTKEY_OCR)} — текст", secs=4)

    def poll(self):
        try:
            while True:
                act, arg = events.get_nowait()
                if act == "rec":
                    if self.recorder: self.rec_stop()
                    elif not self.busy and not self.rec_saving: self.rec_select()
                    continue
                if act == "rec_done": self.rec_done(*arg); continue
                if act == "select" and not self.busy: self.select()
                elif act == "shot" and not self.busy: self.shot_select()
                elif act == "pins_close": self.close_pins()
                elif act == "ocr" and not self.busy: self.select("ocr")
                elif act == "ocr_done": self.ocr_done(*arg)
                elif act == "code_done": self.code_done(*arg)
                elif act == "screen" and not self.busy: self.whole_screen()
                elif act == "settings": self.open_settings()
                elif act == "update_found": self.update_found(*arg)
                elif act == "update_data": self.apply_update(arg)
                elif act == "update_note": self.update_note(arg)
                elif act == "show": self.results.show()
                elif act == "error": self.toast(arg, kind="bad", secs=8)
                elif act == "quit":
                    if self.recorder:            # выход во время записи — сохраняем то, что записано
                        try: self.recorder.stop()
                        except Exception: pass
                    self.root.quit(); return
        except queue.Empty:
            pass
        self.root.after(50, self.poll)

    def set_clipboard(self, text):
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.root.update()

    @staticmethod
    def grab(mon_index=0):
        with _MSS() as sct:
            mon = sct.monitors[mon_index]
            shot = sct.grab(mon)
            return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX"), mon

    def _hide_own(self):
        """Прячем своё окно на время снимка, чтобы оно не попало в кадр."""
        w = self.results.win
        was = w.state() != "withdrawn"
        if was:
            w.withdraw(); self.root.update(); self.root.after(120); self.root.update()
        return was

    def whole_screen(self):
        was = self._hide_own()
        x, y = self.root.winfo_pointerxy()
        with _MSS() as sct:
            idx = next((i for i, m in enumerate(sct.monitors) if i and m["left"] <= x < m["left"] + m["width"] and m["top"] <= y < m["top"] + m["height"]), 1)
        img, _ = self.grab(idx)
        if was: self.results.win.deiconify()
        self.process(img, "весь экран")

    # ---------- выделение области: окно затемнения на каждый монитор ----------
    def _overlays(self, hint):
        """Отдельное окно затемнения на каждый монитор со снимком именно этого монитора.
        Одно окно на все мониторы Windows ужимает до размера главного экрана (на втором мониторе была картинка
        главного), а при разном масштабе мониторов координаты расходились."""
        shots = []
        with _MSS() as sct:
            mons = [dict(m) for m in sct.monitors[1:]] or [dict(sct.monitors[0])]
            for m in mons:
                s = sct.grab(m)
                shots.append((m, Image.frombytes("RGB", s.size, s.bgra, "raw", "BGRX")))
        px, py = self.root.winfo_pointerxy()
        ovs = []
        for m, img in shots:
            w, h = m["width"], m["height"]
            win = tk.Toplevel(self.root)
            win.overrideredirect(True); win.attributes("-topmost", True)
            try: win.maxsize(max(w, win.winfo_screenwidth()), max(h, win.winfo_screenheight()))
            except Exception: pass
            win.geometry(f"{w}x{h}{m['left']:+d}{m['top']:+d}")
            cv = tk.Canvas(win, highlightthickness=0, cursor="crosshair", width=w, height=h, bg="black")
            cv.pack(fill="both", expand=True)
            bg = ImageTk.PhotoImage(ImageEnhance.Brightness(img).enhance(0.45))
            cv.create_image(0, 0, image=bg, anchor="nw"); cv.bg = bg
            here = m["left"] <= px < m["left"] + w and m["top"] <= py < m["top"] + h
            hx, hy = (px - m["left"] + 18, py - m["top"] + 18) if here else (24, 24)
            hint_id = cv.create_text(hx, hy, text=hint, fill="white", font=(F_UI, 12), anchor="nw")
            x1, y1, x2, y2 = cv.bbox(hint_id)                 # подсказка целиком на этом мониторе
            cv.move(hint_id, min(0, w - 12 - x2), min(0, h - 12 - y2))
            ovs.append(types.SimpleNamespace(win=win, cv=cv, img=img, mon=m, here=here, hint=hint_id, items={}))
        if not any(o.here for o in ovs): ovs[0].here = True
        main = next(o for o in ovs if o.here)
        main.win.after(30, main.win.focus_force)
        return ovs

    @staticmethod
    def _show_sel(o, l, t, r, b, outline="#4f8bff", dash=None):
        """Рамка выделения: внутри — исходная яркость, над рамкой — размер в пикселях."""
        cv, it = o.cv, o.items
        if r - l > 2 and b - t > 2:
            it["lit_img"] = ImageTk.PhotoImage(o.img.crop((l, t, r, b)))
            if it.get("lit"): cv.itemconfigure(it["lit"], image=it["lit_img"]); cv.coords(it["lit"], l, t)
            else: it["lit"] = cv.create_image(l, t, image=it["lit_img"], anchor="nw")
        if it.get("rect"): cv.coords(it["rect"], l, t, r, b)
        else: it["rect"] = cv.create_rectangle(l, t, r, b, outline=outline, width=2, dash=dash, tags=("selrect",))
        label = f"{r - l} × {b - t}"
        ly = t - 22 if t > 26 else b + 6
        if it.get("size"): cv.itemconfigure(it["size"], text=label); cv.coords(it["size"], l, ly)
        else: it["size"] = cv.create_text(l, ly, text=label, fill="white", font=(F_MONO, 10), anchor="nw", tags=("selrect",))
        cv.tag_raise(it["rect"]); cv.tag_raise(it["size"])

    @staticmethod
    def _clear_sel(o):
        for k in ("lit", "rect", "size", "bar"):
            if o.items.get(k): o.cv.delete(o.items[k])
        o.items.clear()

    @staticmethod
    def _local(o, e):
        """Координаты в окне монитора; мышь могла уйти на соседний монитор — прижимаем к краю."""
        return min(max(e.x, 0), o.mon["width"]), min(max(e.y, 0), o.mon["height"])

    def select(self, mode="code"):
        """Обвести код или текст: распознавание сразу после отпускания кнопки мыши."""
        self.busy = True
        was = self._hide_own()
        ovs = self._overlays(("Обведите текст" if mode == "ocr" else "Обведите код или штрихкод")
                             + "  ·  клик без выделения — весь экран  ·  Esc — отмена")

        def close(_=None):
            for o in ovs:
                try: o.win.destroy()
                except Exception: pass
            self.busy = False
            if was: self.results.win.deiconify()  # окно убиралось только на время снимка

        def attach(o):
            st = {"x0": 0, "y0": 0}
            def press(e):
                o.win.focus_force()
                for x in ovs: x.cv.delete(x.hint)
                st["x0"], st["y0"] = self._local(o, e)
            def drag(e):
                x, y = self._local(o, e); x0, y0 = st["x0"], st["y0"]
                self._show_sel(o, min(x0, x), min(y0, y), max(x0, x), max(y0, y))
            def release(e):
                x, y = self._local(o, e); x0, y0 = st["x0"], st["y0"]
                l, t, r, b = min(x0, x), min(y0, y), max(x0, x), max(y0, y)
                img = o.img
                close()
                if r - l < 6 or b - t < 6:          # просто клик — весь этот монитор
                    crop, src = img, "весь экран"
                else:
                    pad = 10 if mode == "ocr" else 12   # небольшой запас: коду нужна «тихая зона», тексту — поле
                    crop = img.crop((max(0, l - pad), max(0, t - pad), min(img.width, r + pad), min(img.height, b + pad)))
                    src = "выделение"
                if mode == "ocr": self.root.after(10, lambda: self.ocr(crop, src))
                else: self.root.after(10, lambda: self.process(crop, src))
            o.cv.bind("<ButtonPress-1>", press)
            o.cv.bind("<B1-Motion>", drag)
            o.cv.bind("<ButtonRelease-1>", release)
            o.cv.bind("<Button-3>", close)
            o.win.bind("<Escape>", close)
        for o in ovs: attach(o)
        self._select_overlay = ovs   # для автотестов

    def _area_picker(self, hint, make_bar, on_done, keys=None, outline="#4f8bff", dash=None, min_px=6, on_double=None,
                     editable=False, multi=True):
        """Выделение областей с панелью кнопок у рамки (скриншот, запись экрана).
        - рамку можно растянуть за край или угол и передвинуть, потянув изнутри;
        - Shift + выделение — ещё одна область, все области склеиваются в один кадр (столбиком или в ряд);
        - editable — у рамки панель пометок, рисовать можно прямо на выделении.
        make_bar(frame, act) — наполнить панель; act(action) — завершить: окна закрываются,
        затем on_done(action, parts, layout), parts — [{"o", "box", "marks"}, …] в порядке выделения."""
        self.busy = True
        was = False  # скриншот и запись — окно сканера не прячем, его тоже можно снять (как в ShareX)
        wins = window_rects()                                 # до затемнения: потом сверху будут наши окна
        ovs = self._overlays(hint)
        sel = {"shape": "rect", "level": 0, "hover": None, "snap": None, "pts": None, "line": None, "start_bar": None,
               "regions": [], "active": None, "mode": None, "target": None, "start": None, "orig": None,
               "temp": None, "bar": None, "layout": getattr(self, "multi_layout", "column"),
               "o": None, "box": None, "ed": None}          # o/box/ed — активная область (для автотестов)

        def sync():
            a = sel["active"]
            sel["o"], sel["box"], sel["ed"] = (a.o, a.box, a.ed) if a else (None, None, None)

        def close(_=None):
            for o in ovs:
                try: o.win.destroy()
                except Exception: pass
            self.busy = False
            if was: self.results.win.deiconify()  # окно убиралось только на время снимка

        def finish(action):
            for r in sel["regions"]:
                if r.ed: r.ed.commit_text(ok=action != "cancel")
            parts = [{"o": r.o, "box": r.box, "marks": [dict(mk) for mk in r.ed.marks] if r.ed else [],
                      "shape": r.shape, "pts": r.pts}
                     for r in sel["regions"]]
            layout = sel["layout"]
            close()
            if action == "cancel" or not parts: return
            on_done(action, parts, layout)

        def act(action):   # окна затемнения уничтожаются в finish — не внутри обработки их же событий
            self.root.after_idle(lambda: finish(action))

        def tool_now():
            a = sel["active"]
            return a.ed.tool if a and a.ed else None

        # --- панели у активной области ---
        def hide_bars():
            if sel["bar"]:
                cv, bid = sel["bar"]
                try: cv.delete(bid)
                except Exception: pass
                sel["bar"] = None
            for r in sel["regions"]:
                if r.ed and r.ed.panel_id:
                    r.o.cv.itemconfigure(r.ed.panel_id, state="hidden"); r.o.cv.itemconfigure(r.ed.opts_id, state="hidden")
            for k in ("glue", "bgbtn"):
                if sel.get(k):
                    cv, bid, w_ = sel[k]; sel[k] = None
                    cv.delete(bid); w_.destroy()

        def toggle_layout():
            sel["layout"] = self.multi_layout = "row" if sel["layout"] == "column" else "column"
            show_bars()

        def shaped(): return editable and any(r.shape != "rect" for r in sel["regions"])

        def cycle_bg():
            """Фон вокруг овала и контура: авто → чёрный → белый. Выбор запоминается."""
            keys_ = [k for k, _ in SHAPE_BGS]
            v = keys_[(keys_.index(SHOT_SHAPE_BG) + 1) % len(keys_)] if SHOT_SHAPE_BG in keys_ else "auto"
            try: save_settings({"SHOT_SHAPE_BG": v})
            except Exception: pass                                # не записалось в файл — до выхода всё равно действует
            dlg = getattr(self, "settings_dlg", None)
            if dlg: dlg.base["shape_bg"] = v; dlg.shape_bg.set(v)   # открытые «Настройки» не вернут прежнее
            show_bars()

        def show_bars():
            hide_bars()
            a = sel["active"]
            if not a: return
            o, cv = a.o, a.o.cv
            W, H = o.mon["width"], o.mon["height"]
            fr = tk.Frame(cv, bg=UI["bar"], padx=4, pady=4, highlightthickness=1, highlightbackground=C["line"])
            grip = tk.Label(fr, text="⠿", bg=UI["bar"], fg=C["muted"], font=(F_UI, 12), cursor="fleur", padx=4)
            grip.pack(side="right"); Tooltip(grip, "Потяните — перенести панели\nДвойной щелчок — вернуть наверх")
            acts = tk.Frame(fr, bg=UI["bar"]); acts.pack(side="right")
            make_bar(acts, act)
            fr.update_idletasks()
            bw, bh = fr.winfo_reqwidth(), fr.winfo_reqheight()
            pw, ph = a.ed.panel_size() if a.ed else (0, -6)
            sel["bar"] = (cv, cv.create_window(0, 0, window=fr, anchor="ne"))
            glue = None
            if multi and len(sel["regions"]) > 1:            # как склеить области — отдельной кнопкой под панелью
                col = sel["layout"] == "column"
                glue = Tile(cv, toggle_layout, text=("⇕  Столбиком" if col else "⇔  В ряд"), height=34, style="outline", bg=C["surf"],
                            tip=f"Областей: {len(sel['regions'])} — склеиваются в один кадр.\nЩёлкните, чтобы склеить "
                                + ("в ряд" if col else "столбиком"))
                sel["glue"] = (cv, cv.create_window(0, 0, window=glue, anchor="ne"), glue)
            bgbtn = None
            if shaped():                                         # фон вокруг фигуры — там же, под панелью
                name = dict(SHAPE_BGS).get(SHOT_SHAPE_BG, "Авто")
                bgbtn = Tile(cv, cycle_bg, text=f"◐  Фон вокруг: {name.lower()}", height=34, style="outline", bg=C["surf"],
                             tip="Фон вокруг овала и контура.\nАвто: тёмная картинка — белый, светлая — чёрный.\nЩёлкните, чтобы сменить   4")
                sel["bgbtn"] = (cv, cv.create_window(0, 0, window=bgbtn, anchor="ne"), bgbtn)
            one = bool(a.ed) and pw + bw <= W - 8                # одна строка; на узком экране — две
            if a.ed:
                if not a.ed.panel_id: a.ed.place_panel(0, 0, "nw")
                if one: ph = bh = max(ph, bh)
                else: bw = pw = max(bw, pw)
                cv.itemconfigure(sel["bar"][1], width=bw, height=bh); cv.itemconfigure(a.ed.panel_id, width=pw, height=ph)
            full = pw + bw - 1 if one else max(bw, pw)
            rows = bh if one or not a.ed else ph + 6 + bh

            def place(right, top):
                """Панели — одним блоком в постоянном месте экрана, где бы ни была область."""
                right = max(min(right, W - 4), min(full + 4, W - 4))
                top = max(4, min(top, H - rows - 60))             # снизу остаётся место для толщины и шрифта
                low = top + rows + 6
                if a.ed:
                    cv.coords(a.ed.panel_id, right - full, top)
                    cv.itemconfigure(a.ed.panel_id, state="normal"); cv.tag_raise(a.ed.panel_id)
                    cv.coords(a.ed.opts_id, right - full, low); a.ed._show_opts(a.ed.opts_on)
                cv.coords(sel["bar"][1], right, top if one or not a.ed else top + ph + 6)
                if bgbtn: cv.coords(sel["bgbtn"][1], right, low); cv.tag_raise(sel["bgbtn"][1])
                if glue: cv.coords(sel["glue"][1], right - (bgbtn.W + 6 if bgbtn else 0), low)
                return right, top

            def remember(pos):
                try: save_settings({"PANEL_POS": pos})
                except Exception: pass

            def home():
                if len(PANEL_POS) == 2: return place(int(PANEL_POS[0] * W), int(PANEL_POS[1] * H))
                return place((W + full) // 2, 12)

            at = {"pos": home(), "from": None}
            def grab(e): at["from"] = (e.x_root, e.y_root, *at["pos"])
            def move(e):
                if at["from"]:
                    x0, y0, right, top = at["from"]
                    at["pos"] = place(right + e.x_root - x0, top + e.y_root - y0)
            def drop(e):
                if at["from"] and (e.x_root, e.y_root) != at["from"][:2]:
                    remember([round(at["pos"][0] / W, 4), round(at["pos"][1] / H, 4)])
                at["from"] = None
            def reset(e): at["from"] = None; remember([]); at["pos"] = home()
            grip.bind("<ButtonPress-1>", grab); grip.bind("<B1-Motion>", move)
            grip.bind("<ButtonRelease-1>", drop); grip.bind("<Double-Button-1>", reset)
            sel["grip"] = grip                                          # для автотестов
            cv.tag_raise(sel["bar"][1])

        # --- до выделения: подсказка и форма, окно под курсором, лупа ---
        SHAPES = (("rect", "▭  Прямоугольник"), ("ellipse", "◯  Овал"), ("free", "✎  От руки"))

        def hide_start():
            if sel["start_bar"]:
                cv, bid, fr = sel["start_bar"]; sel["start_bar"] = None
                cv.delete(bid); fr.destroy()

        def show_start():
            hide_start()
            for x_ in ovs: x_.cv.delete(x_.hint)
            o = next(x_ for x_ in ovs if x_.here)
            W = o.mon["width"]
            fr = tk.Frame(o.cv, bg=C["surf"], padx=8, pady=6, highlightthickness=1, highlightbackground=C["line"])
            if editable:
                row = tk.Frame(fr, bg=C["surf"]); row.pack(pady=(0, 4))
                for i, (key, label) in enumerate(SHAPES):
                    b = Tile(row, lambda k=key: set_shape(k), text=label, height=32, style="outline", tip=f"Клавиша {i + 1}")
                    b.pack(side="left", padx=2); b.set(selected=key == sel["shape"])
            tk.Label(fr, text=hint + "\nЩелчок — подсвеченное окно, колесо — крупнее или мельче  ·  стрелки — точно на пиксель"
                     "  ·  Tab — убрать панель", bg=C["surf"], fg=C["muted"], font=(F_UI, 9), wraplength=min(900, W - 60)).pack()
            fr.update_idletasks()
            bw = fr.winfo_reqwidth()
            right, top = (int(PANEL_POS[0] * W), int(PANEL_POS[1] * o.mon["height"])) if len(PANEL_POS) == 2 else ((W + bw) // 2, 12)
            top = max(4, min(top, o.mon["height"] - fr.winfo_reqheight() - 4))
            sel["start_bar"] = (o.cv, o.cv.create_window(max(bw + 4, min(right, W - 4)), top, window=fr, anchor="ne"), fr)

        def set_shape(key):
            """Форма выделения. Уже выделенное меняется между прямоугольником и овалом."""
            a = sel["active"]
            if a:
                if key == "free": return
                a.shape, a.pts = key, None; a.draw()
                if sel["bar"]: show_bars()                       # кнопка фона — только у овала и контура
            sel["shape"] = key
            if sel["start_bar"]: show_start()

        def snap_at(o, x, y):
            """Рамка окна или его части под курсором; колесо мыши выбирает крупнее или мельче."""
            gx, gy = x + o.mon["left"], y + o.mon["top"]
            hit = lambda r: r[0] <= gx < r[2] and r[1] <= gy < r[3]
            for box, kids in wins:
                if not hit(box): continue
                c = sorted({r for r in kids if hit(r)} | {box}, key=lambda r: (r[2] - r[0]) * (r[3] - r[1]))
                sel["level"] = max(0, min(sel["level"], len(c) - 1))
                l, t, r, b = c[sel["level"]]
                l, r = (min(max(0, v - o.mon["left"]), o.mon["width"]) for v in (l, r))
                t, b = (min(max(0, v - o.mon["top"]), o.mon["height"]) for v in (t, b))
                return (l, t, r, b) if r - l >= min_px and b - t >= min_px else None
            return None

        def hide_hover():
            if sel["hover"]: sel["hover"].destroy(); sel["hover"] = None

        def hide_loupe():
            for x_ in ovs:
                if x_.items.get("loupe"): x_.cv.itemconfigure("loupe", state="hidden")

        def loupe(o, x, y):
            """Увеличенные пиксели у курсора, координаты и цвет."""
            cv, it, half = o.cv, o.items, 9
            k = round(8 * ui_scale(cv)); S = (2 * half + 1) * k
            px, py = min(x, o.img.width - 1), min(y, o.img.height - 1)
            im = o.img.crop((px - half, py - half, px + half + 1, py + half + 1)).resize((S, S), Image.NEAREST)
            dr, c0, c1 = ImageDraw.Draw(im), half * k, (half + 1) * k
            for a, b in ((0, c0 - k), (c1 + k, S)):
                dr.line((a, S // 2, b, S // 2), fill=(79, 139, 255)); dr.line((S // 2, a, S // 2, b), fill=(79, 139, 255))
            dr.rectangle((c0 - 1, c0 - 1, c1, c1), outline=(255, 255, 255)); dr.rectangle((c0 - 2, c0 - 2, c1 + 1, c1 + 1), outline=(0, 0, 0))
            dr.rectangle((0, 0, S - 1, S - 1), outline=(79, 139, 255), width=2)
            it["loupe_img"] = ImageTk.PhotoImage(im)
            foot = round(22 * ui_scale(cv))
            lx = x + 24 if x + 28 + S < o.mon["width"] else x - 24 - S
            ly = y + 24 if y + 28 + S + foot < o.mon["height"] else y - 24 - S - foot
            text = f"{px + o.mon['left']}, {py + o.mon['top']}   #%02x%02x%02x" % o.img.getpixel((px, py))[:3]
            if not it.get("loupe"):
                it["loupe"] = (cv.create_image(0, 0, anchor="nw", tags=("loupe",)),
                               cv.create_rectangle(0, 0, 1, 1, fill="#15191f", outline="#4f8bff", tags=("loupe",)),
                               cv.create_text(0, 0, fill="white", font=(F_MONO, 9), tags=("loupe",)))
            a, b, c = it["loupe"]
            cv.itemconfigure(a, image=it["loupe_img"]); cv.coords(a, lx, ly)
            cv.coords(b, lx, ly + S, lx + S - 1, ly + S + foot)
            cv.itemconfigure(c, text=text); cv.coords(c, lx + S // 2, ly + S + foot // 2)
            cv.itemconfigure("loupe", state="normal"); cv.tag_raise("loupe")

        def aim(o, x, y, shift=False):
            """Кнопка мыши не нажата: подсветить окно под курсором и показать лупу, если сейчас выбирают область."""
            sel["at"] = (o, x, y)
            if sel["regions"] and not (multi and shift and not any(r.contains(x, y) for r in regions_on(o))):
                hide_hover(); hide_loupe(); return
            for x_ in ovs:
                if x_ is not o and x_.items.get("loupe"): x_.cv.itemconfigure("loupe", state="hidden")
            box, h = snap_at(o, x, y), sel["hover"]
            if not (h and h.o is o and h.box == box):
                hide_hover()
                if box: sel["hover"] = Region(o, box, outline, dash); sel["hover"].draw(handles=False)
            loupe(o, x, y)

        def nudge(e):
            """Стрелки: курсор на пиксель, пока область выбирают; потом — рамка (Shift — размер, Ctrl — по 10)."""
            step = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}.get(e.keysym.lower())
            if not step: return False
            k = 10 if e.state & 0x4 else 1
            dx, dy = step[0] * k, step[1] * k
            r = sel["active"]
            if sel["mode"] == "new" or (not r and not sel["mode"]):
                if IS_WIN:
                    x, y = self.root.winfo_pointerxy(); ctypes.windll.user32.SetCursorPos(x + dx, y + dy)
                return True
            if sel["mode"] or not r: return True
            W, H = r.o.mon["width"], r.o.mon["height"]
            l, t, rr, b = r.box
            if e.state & 0x1: r.box = (l, t, max(l + 4, min(W, rr + dx)), max(t + 4, min(H, b + dy)))
            else:
                dx, dy = min(max(dx, -l), W - rr), min(max(dy, -t), H - b)
                r.box = (l + dx, t + dy, rr + dx, b + dy)
            r.draw(); sync(); return True

        # --- области ---
        def renumber():
            many = len(sel["regions"]) > 1
            for i, r in enumerate(sel["regions"]):
                r.num = i + 1 if many else None
                r.draw()

        def activate(r, bars=False):
            prev = sel["active"]
            if prev is not r and prev and prev.ed and r.ed:
                r.ed.adopt(prev.ed)                                 # тот же инструмент, цвет и толщина
            sel["active"] = r; sync()
            if bars and prev is not r: show_bars()                  # панель — у той области, где рисуем

        def add_region(o, box, shape="rect", pts=None):
            r = Region(o, box, outline, dash)
            r.shape, r.pts = shape, pts
            if editable and box[2] - box[0] > 2 and box[3] - box[1] > 2:
                r.ed = InlineEditor(self, r.crop(), o.cv, box[0], box[1], o.win)
            sel["regions"].append(r)
            activate(r)
            renumber()

        def remove_region(r):
            r.destroy(); sel["regions"].remove(r)
            sel["active"] = sel["regions"][-1] if sel["regions"] else None; sync()
            renumber(); show_bars()
            if not sel["regions"]: show_start()

        def clear_all():
            hide_bars()
            for r in sel["regions"]: r.destroy()
            sel["regions"].clear(); sel["active"] = None; sync()

        def regions_on(o):
            a = sel["active"]
            return sorted((r for r in sel["regions"] if r.o is o), key=lambda r: r is not a)

        def attach(o):
            def press(e):
                if is_double_click(e) and double(e): return
                for r in sel["regions"]:                          # щелчок мимо поля подписи — подпись готова
                    if r.ed and r.ed.text_edit:
                        if r.ed._grip_at(e):                     # …или за ручку — растянуть поле
                            sel.update(mode="draw", target=r); r.ed._press(e, dbl=False); return
                        r.ed.commit_text(); return
                o.win.focus_force()
                x, y = self._local(o, e)
                hide_start(); hide_hover(); hide_loupe()
                sel["snap"], sel["pts"] = snap_at(o, x, y), [(x, y)]
                tool = tool_now()
                regs = regions_on(o)
                for r in regs:                                    # край или угол — растянуть / сузить
                    h = r.handle_at(x, y)
                    if h:
                        activate(r); hide_bars()
                        sel.update(mode="resize", target=r, handle=h, start=(x, y), orig=r.box); return
                for r in regs:                                    # рисуем, двигаем нарисованное, тянем ручку подписи
                    if not r.ed or not (r.ed.inside(e) or r.ed._grip_at(e)): continue
                    if r is not sel["active"]:
                        activate(r, bars=True)                    # область получает текущий инструмент, цвет, толщину
                    if r.ed.wants(e):
                        sel.update(mode="draw", target=r); r.ed._press(e, dbl=False); return
                    break
                tool = tool_now()
                shift_add = multi and e.state & 0x1 and sel["regions"] and not any(r.contains(x, y) for r in regs)
                if shift_add:                                     # Shift мимо областей — ещё одна область, при любом
                    hide_bars()                                   # инструменте и уже нарисованных пометках
                    sel.update(mode="new", target=o, start=(x, y), temp=None); return
                if tool is not None: return                      # инструмент выбран — мимо областей не реагируем
                for r in regs:                                    # внутри рамки — передвинуть её
                    if r.contains(x, y):
                        activate(r); hide_bars()
                        sel.update(mode="move", target=r, start=(x, y), orig=r.box); return
                if not (multi and e.state & 0x1 and sel["regions"]):   # Shift — ещё одна область
                    clear_all()
                else:
                    hide_bars()
                sel.update(mode="new", target=o, start=(x, y), temp=None)

            def drag(e):
                mode, r = sel["mode"], sel["target"]
                if mode == "draw": r.ed._drag(e); return
                x, y = self._local(o, e)
                if mode == "new":
                    if sel["target"] is not o: return
                    x0, y0 = sel["start"]
                    if sel["shape"] == "free":                  # от руки — линия за курсором
                        if sel["pts"][-1] != (x, y): sel["pts"].append((x, y))
                        flat = [c for p in sel["pts"] for c in p]
                        if len(flat) >= 4:
                            if sel["line"]: o.cv.coords(sel["line"], *flat)
                            else: sel["line"] = o.cv.create_line(*flat, fill=outline, width=2, tags=("selrect",))
                        loupe(o, x, y); return
                    box = (min(x0, x), min(y0, y), max(x0, x), max(y0, y))
                    if not sel["temp"]: sel["temp"] = Region(o, box, outline, dash); sel["temp"].shape = sel["shape"]
                    sel["temp"].box = box; sel["temp"].draw(handles=False)
                    loupe(o, x, y); return
                if mode not in ("move", "resize"): return
                W, H = o.mon["width"], o.mon["height"]
                dx, dy = x - sel["start"][0], y - sel["start"][1]
                l, t, rr, b = sel["orig"]
                if mode == "move":
                    w, h = rr - l, b - t
                    nl, nt = min(max(0, l + dx), W - w), min(max(0, t + dy), H - h)
                    r.box = (nl, nt, nl + w, nt + h)
                else:
                    hd = sel["handle"]
                    if "w" in hd: l = min(max(0, l + dx), W)
                    if "e" in hd: rr = min(max(0, rr + dx), W)
                    if "n" in hd: t = min(max(0, t + dy), H)
                    if "s" in hd: b = min(max(0, b + dy), H)
                    l, rr = min(l, rr), max(l, rr); t, b = min(t, b), max(t, b)
                    r.box = (l, t, max(rr, l + 4), max(b, t + 4))
                r.draw(handles=False)
                if mode == "resize": loupe(o, x, y)

            def release(e):
                mode, r = sel["mode"], sel["target"]
                sel["mode"] = None
                hide_loupe()
                if mode == "draw": r.ed._release(e); return
                if mode in ("move", "resize"):
                    r.draw(); sync(); show_bars(); return
                if mode != "new" or sel["target"] is not o: return
                x, y = self._local(o, e); x0, y0 = sel["start"]
                l, t, rr, b = min(x0, x), min(y0, y), max(x0, x), max(y0, y)
                if sel["temp"]: sel["temp"].destroy(); sel["temp"] = None
                shape, pts = sel["shape"], None
                if sel["line"]: o.cv.delete(sel["line"]); sel["line"] = None
                if shape == "free":
                    xs, ys = zip(*sel["pts"], (x, y)); l, t, rr, b = min(xs), min(ys), max(xs), max(ys)
                if rr - l < min_px or b - t < min_px:              # щелчок — окно под курсором
                    shape = "rect"
                    if sel["snap"]: l, t, rr, b = sel["snap"]
                    elif sel["regions"]: show_bars(); return      # случайный щелчок с Shift — ничего не меняем
                    else: l, t, rr, b = 0, 0, o.mon["width"], o.mon["height"]   # мимо окон — весь этот монитор
                elif shape == "free":
                    pts = [((px - l) / (rr - l), (py - t) / (b - t)) for px, py in sel["pts"]]
                add_region(o, (l, t, rr, b), shape, pts)
                show_bars()

            def motion(e):
                if sel["mode"]: return
                x, y = self._local(o, e)
                aim(o, x, y, bool(e.state & 0x1))
                regs = regions_on(o)
                for r in regs:
                    h = r.handle_at(x, y)
                    if h:
                        if o.cv.cget("cursor") != Region.CURSORS[h]: o.cv.configure(cursor=Region.CURSORS[h])
                        return
                tool = tool_now()
                for r in regs:
                    if r.ed and (r.ed._grip_at(e) or r.ed.inside(e)):
                        if tool is not None and r is not sel["active"]:      # чужая область: рисовать там можно
                            cur = "xterm" if tool == "text" else ("arrow" if tool == "select" else "crosshair")
                            if o.cv.cget("cursor") != cur: o.cv.configure(cursor=cur)
                            return
                        if r.ed.wants(e):
                            r.ed._hover(e); return
                        break
                cur = "fleur" if tool is None and any(r.contains(x, y) for r in regs) else "crosshair"
                if o.cv.cget("cursor") != cur: o.cv.configure(cursor=cur)

            def right(e):
                x, y = self._local(o, e)
                for r in regions_on(o):
                    if r.ed and r.ed.inside(e) and r.ed.mark_menu(e):
                        return                                    # правый клик по пометке — меню: слои, удалить
                if len(sel["regions"]) > 1:
                    for r in regions_on(o):
                        if r.contains(x, y): remove_region(r); return   # лишнюю область — убрать
                close()

            def double(e):
                """Двойной щелчок: по подписи — править её; по выделению без инструмента — скопировать.
                True — обработан (обычное нажатие не нужно)."""
                if any(r.ed and r.ed.text_edit for r in sel["regions"]): return False
                for r in regions_on(o):
                    mk = r.ed.text_at(e) if r.ed and r.ed.inside(e) else None
                    if mk:
                        activate(r); show_bars(); r.ed._text_entry(e, mk["p1"], mk); return True
                if not sel["regions"] or not on_double or tool_now() is not None: return False
                if any(r.ed and r.ed.wants(e) for r in regions_on(o)): return False
                x, y = self._local(o, e)
                if not any(r.contains(x, y) for r in regions_on(o)): return False
                act(on_double); return True

            def on_key(e):
                if isinstance(e.widget, (tk.Entry, tk.Spinbox, tk.Text)): return   # пишут подпись или номер
                if nudge(e): return "break"
                if e.keysym == "Tab": hide_start(); return "break"
                if editable and e.keysym in ("1", "2", "3") and not sel["mode"]: set_shape(SHAPES[int(e.keysym) - 1][0]); return
                if not sel["regions"]: return
                if e.keysym == "4" and not sel["mode"] and shaped(): cycle_bg(); return
                a = sel["active"]
                if a and a.ed and a.ed.key(e): return
                if keys: keys(e, act)

            o.cv.bind("<ButtonPress-1>", press)
            o.cv.bind("<B1-Motion>", drag)
            o.cv.bind("<ButtonRelease-1>", release)
            def wheel(e):
                if sel["mode"] or not sel["hover"]: return
                sel["level"] = max(0, sel["level"] + (1 if e.delta > 0 else -1))
                aim(o, *self._local(o, e), bool(e.state & 0x1))

            def leave(e):
                if not sel["mode"]: hide_hover(); hide_loupe()

            sel["key"] = on_key                                    # для автотестов
            o.cv.bind("<MouseWheel>", wheel)
            o.cv.bind("<Leave>", leave)
            o.cv.bind("<Motion>", motion)
            o.cv.bind("<Button-3>", right)
            o.win.bind("<Escape>", lambda e: None if isinstance(e.widget, (tk.Entry, tk.Text)) else close())
            o.win.bind("<KeyPress>", on_key)
        for o in ovs: attach(o)
        show_start()
        here = next(o for o in ovs if o.here)                      # подсветка и лупа — сразу, не дожидаясь движения мыши
        x, y = self.root.winfo_pointerxy(); x, y = x - here.mon["left"], y - here.mon["top"]
        if 0 <= x < here.mon["width"] and 0 <= y < here.mon["height"]: aim(here, x, y)
        return ovs, sel, finish

    # ---------- скриншоты ----------
    def close_pins(self):
        for p in list(self.pins): p.close()

    def flash_near(self, win, text):
        """Короткая подпись над закреплённым окном (масштаб, прозрачность)."""
        try:
            if getattr(self, "_tip", None): self._tip.destroy()
            tip = self._tip = tk.Toplevel(self.root)
            tip.overrideredirect(True); tip.attributes("-topmost", True)
            tk.Label(tip, text=text, bg=C["ink"], fg="#ffffff", font=(F_UI, 9), padx=8, pady=2).pack()
            tip.geometry(f"+{win.winfo_x()}+{max(0, win.winfo_y() - 26)}")
            tip.after(700, lambda: tip.winfo_exists() and tip.destroy())
        except Exception:
            pass

    def shot_select(self):
        """Скриншот области: выделение мышью, затем панель действий (закрепить / копировать / сохранить / распознать)."""
        def make_bar(fr, act):
            def more():
                popup(b_more, [("Распознать весь текст", "T", lambda: act("text")),
                               ("Распознать кусок текста", "O", lambda: self._shot_overlay[1]["ed"].set_tool("ocr")),
                               ("Распознать код", "D", lambda: act("code")), None,
                               ("Записать видео", "GIF" if REC_FORMAT == "gif" else "MP4", lambda: act("rec")),
                               ("Окно редактора", "E", lambda: act("edit"))])
            for label, icon, cmd, tip in (("Сохранить", "save", lambda: act("save"), "Сохранить в папку скриншотов   Ctrl+S"),
                                          ("Закрепить", "pin", lambda: act("pin"), "Закрепить поверх окон   P"),
                                          ("Ещё", "more", more, "Распознать текст или код, видео, окно редактора")):
                b_more = Tile(fr, cmd, icon=icon, text=label, vertical=True, width=68, height=48, font_size=8, tip=tip)
                b_more.pack(side="left", padx=1)
            Tile(fr, lambda: act("copy"), icon="copy", text="Копировать", height=40, style="primary", tip="Скопировать картинку   Enter"
                 ).pack(side="left", padx=(6, 4))
            Tile(fr, lambda: act("cancel"), text="✕", width=34, height=40, tip="Отмена   Esc").pack(side="left")

        def keys(e, act):
            k = e.keycode if IS_WIN else None
            sym = e.keysym.lower()
            ctrl = e.state & 0x4
            if sym in ("return", "kp_enter"): act("copy")
            elif ctrl and (k == 83 or sym in ("s", "cyrillic_yeru")): act("save")
            elif ctrl and (k == 67 or sym in ("c", "cyrillic_es")): act("copy")
            elif not ctrl and (k == 80 or sym in ("p", "cyrillic_ze")): act("pin")
            elif not ctrl and (k == 68 or sym in ("d", "cyrillic_ve")): act("code")
            elif not ctrl and (k == 84 or sym in ("t", "cyrillic_ie")): act("text")
            elif not ctrl and (k == 69 or sym in ("e", "cyrillic_u")): act("edit")

        def done(action, parts, layout):
            if action == "rec":  # та же область (или несколько) — сразу в запись экрана
                if self.recorder or self.rec_saving: return
                if not ffmpeg_exe():
                    self.toast("Запись экрана недоступна: не найден ffmpeg\nПереустановите программу", kind="bad", secs=8); return
                boxes = [(p["box"][0] + p["o"].mon["left"], p["box"][1] + p["o"].mon["top"],
                          p["box"][2] + p["o"].mon["left"], p["box"][3] + p["o"].mon["top"]) for p in parts]
                fmt = REC_FORMAT if REC_FORMAT in ("mp4", "gif") else "mp4"
                self.root.after(250, lambda: self.rec_start(boxes[0] if len(boxes) == 1 else boxes, fmt, layout))
                return
            # распознаванию нужен белый фон: коду — светлое поле вокруг
            bg = "white" if action in ("code", "text") else pick_shape_bg([(p["o"].img, p["box"], p["shape"], p["pts"]) for p in parts])
            raws = [shaped_crop(p["o"].img, p["box"], p["shape"], p["pts"], bg) for p in parts]
            # пометки — на каждой области отдельно, затем области склеиваются в один кадр
            crop = compose_regions([render_marks(im, p["marks"]) if p["marks"] else im for im, p in zip(raws, parts)],
                                   layout, bg=shape_bg(raws))
            raw = compose_regions(raws, layout)
            pos = layout_regions([im.size for im in raws], layout)[0]
            marks = [mk for p, (px, py) in zip(parts, pos) for mk in shift_marks(p["marks"], px, py)]
            o, (l, t, r, b) = parts[0]["o"], parts[0]["box"]
            img, mon = o.img, o.mon
            if SHOT_AUTOSAVE and action in ("pin", "copy"):
                try: save_shot(crop)
                except Exception: pass
            if action == "pin":
                PinWindow(self, crop, l + mon["left"], t + mon["top"])
                if len(self.pins) == 1 and not getattr(self, "_pin_hint_shown", False):
                    self._pin_hint_shown = True
                    self.toast("Закреплено поверх окон\nперетащить — мышью · колесо — масштаб\n"
                               "Ctrl+колесо — прозрачность · двойной клик — закрыть\nправая кнопка — меню", secs=6)
            elif action == "copy":
                ok = copy_image(crop)
                self.beep(ok)
                n = f" ({len(parts)} обл. в одном кадре)" if len(parts) > 1 else ""
                self.toast(f"Скриншот скопирован в буфер обмена{n}" if ok else "Не удалось скопировать картинку",
                           kind="ok" if ok else "bad", secs=2)
            elif action == "save":
                try:
                    path = save_shot(crop)
                    self.toast(f"Скриншот сохранён\n{path}", secs=4, on_click=lambda: reveal_file(path))
                except Exception as ex:
                    self.toast(f"Не удалось сохранить: {ex}", kind="bad", secs=6)
            elif action == "code":
                pad = 12
                src = raw if len(parts) > 1 or parts[0]["shape"] != "rect" else img.crop((max(0, l - pad), max(0, t - pad), min(img.width, r + pad),
                                                            min(img.height, b + pad)))
                self.root.after(10, lambda: self.process(src, "скриншот"))
            elif action == "text":
                self.root.after(10, lambda: self.ocr(raw, "скриншот"))
            elif action == "edit":
                ShotEditor(self, raw, origin=(l + mon["left"], t + mon["top"]), marks=marks,
                           parts=raws if len(raws) > 1 else None, layout=layout)

        self._shot_overlay = self._area_picker(
            "Скриншот: обведите область — рисовать можно сразу на ней  ·  Shift — ещё область в тот же кадр"
            "  ·  Esc — отмена",
            make_bar, done, keys=keys, on_double="copy", editable=True)   # для автотестов

    # ---------- запись экрана ----------
    def rec_select(self):
        """Запись экрана: обвести область → выбрать MP4 или GIF → запись с рамкой и панелью (время, пауза, стоп)."""
        if not ffmpeg_exe():
            self.toast("Запись экрана недоступна: не найден ffmpeg\nПереустановите программу", kind="bad", secs=8); return
        first = REC_FORMAT if REC_FORMAT in ("mp4", "gif") else "mp4"
        items = sorted([("mp4", "Записать видео (MP4)"), ("gif", "Записать GIF")], key=lambda it: it[0] != first)

        def make_bar(fr, act):
            for i, (fmt, label) in enumerate(items):
                Tile(fr, lambda f=fmt: act(f), icon="rec", text=label, height=32, style="primary" if i == 0 else "outline",
                     tip="Enter" if i == 0 else None).pack(side="left", padx=2)
            Tile(fr, lambda: act("cancel"), text="✕", width=34, height=32, style="outline", tip="Отмена   Esc").pack(side="left", padx=2)

        def keys(e, act):
            if e.keysym.lower() in ("return", "kp_enter"): act(first)

        def done(fmt, parts, layout):
            boxes = []
            for p in parts:
                (l, t, r, b), m = p["box"], p["o"].mon
                boxes.append((l + m["left"], t + m["top"], r + m["left"], b + m["top"]))
            box = boxes[0] if len(boxes) == 1 else boxes
            self.root.after(250, lambda: self.rec_start(box, fmt, layout))   # затемнение успевает исчезнуть с экрана

        self._rec_overlay = self._area_picker(
            "Запись экрана: обведите область  ·  Shift — ещё область в тот же кадр"
            "  ·  Esc — отмена",
            make_bar, done, keys=keys, outline="#ff3b30", dash=(6, 4), min_px=16)   # для автотестов

    def rec_start(self, box, fmt, layout="column"):
        global REC_FORMAT
        if fmt != REC_FORMAT:              # запоминаем выбор: в следующий раз он будет первым
            REC_FORMAT = fmt
            try: save_settings({})
            except Exception: pass
        fps = min(REC_FPS, 15) if fmt == "gif" else REC_FPS
        rec = ScreenRecorder(box, fps=fps, fmt=fmt, cursor=REC_CURSOR, layout=layout)
        try:
            rec.start()
        except Exception as ex:
            self.toast(f"Не удалось начать запись\n{ex}", kind="bad", secs=8); return
        self.recorder = rec
        self.hud = RecordingHud(self, rec)
        REC_STATE["on"] = True
        self._tray_refresh()

    def rec_stop(self, cancel=False):
        rec, self.recorder = self.recorder, None
        if not rec: return
        if self.hud: self.hud.close(); self.hud = None
        REC_STATE["on"] = False
        self._tray_refresh()
        self.rec_saving = not cancel
        if not cancel and rec.fmt == "gif": self.toast("Делаю GIF…", secs=30)
        def work():
            try: path, err = rec.stop(cancel=cancel), None
            except Exception as ex: path, err = None, str(ex)
            events.put(("rec_done", (rec, path, err, cancel)))
        threading.Thread(target=work, daemon=True).start()

    def rec_done(self, rec, path, err, cancel):
        self.rec_saving = False
        if cancel:
            self.toast("Запись отменена", kind="warn", secs=2); return
        if err:
            self.beep(False); self.toast(f"Запись не сохранена\n{err}", kind="bad", secs=10); return
        copied = copy_files([path])
        self.beep(True)
        size = os.path.getsize(path)
        lines = [f"Запись сохранена  ·  {fmt_duration(rec.duration)}  ·  {fmt_size(size)}", os.path.basename(path)]
        if copied: lines.append("Файл скопирован: Ctrl+V — вставить в чат или папку")
        lines.append("Щёлкните, чтобы открыть папку")
        self.toast("\n".join(lines), secs=8, on_click=lambda: reveal_file(path))

    def _tray_refresh(self):
        if not self.tray: return
        try:
            self.tray.icon = make_icon(64, rec=REC_STATE["on"], small=True)
            self.tray.update_menu()
        except Exception:
            pass

    def process(self, img, source):
        """Распознавание в фоновом потоке: поиск точечных кодов на большом скриншоте занимает пару секунд."""
        self.busy = True
        try: self.root.configure(cursor="watch"); self.results.win.configure(cursor="watch")
        except Exception: pass
        def work():
            try:
                res = decode(img); err = None; seen_codes()  # журнал читаем здесь, чтобы окно не ждало
            except Exception as ex:
                res, err = ([], 1, False), ex
            events.put(("code_done", (img, source, res, err)))
        threading.Thread(target=work, daemon=True).start()

    def code_done(self, img, source, res, err):
        self.busy = False
        try: self.root.configure(cursor=""); self.results.win.configure(cursor="")
        except Exception: pass
        if err:
            self.toast(f"Ошибка распознавания: {err}", kind="bad"); return
        codes, scale, dotted = res
        seen = [seen_before(b.text) for b in codes]          # до записи в журнал

        if SHOW_WINDOW:
            self.results.add(img, codes, scale, source, dotted, seen)
            self.results.show()

        if not codes:
            self.beep(False)
            if SHOW_TOAST or not SHOW_WINDOW:
                self.toast("Код не найден\nОбведите код плотнее, без бликов", kind="bad")
            return

        texts = [b.text for b in codes]
        gs1 = [is_gs1(b) for b in codes]
        fake = [not g and bool(fields_dict(b.text)) for g, b in zip(gs1, codes)]
        self.set_clipboard("\n".join(for_clipboard(t) for t in texts))
        warn = WARN_NOT_GS1 and any(fake)
        self.beep(not warn)
        self.log(texts, gs1)

        if SHOW_TOAST or not SHOW_WINDOW:
            n = len(texts)
            if warn:
                bad = sum(fake)
                lines = ["Скопировано, но НЕ GS1" + (f" ({bad} из {n})" if n > 1 else ""),
                         f"Нет FNC1 в начале (идентификатор {codes[fake.index(True)].symbology_identifier}, нужен ]d2)",
                         "Честный знак такой код не примет"]
            else:
                head = f"Скопировано: {n} код(а)" if n > 1 else "Скопировано"
                if all(gs1): head += "  ·  GS1 ✓"
                lines = [head]
                f = fields_dict(texts[0])
                if f.get("01"): lines.append(f"GTIN  {f['01']}")
                if f.get("21"): lines.append(f"S/N   {f['21']}")
                if not f:
                    t = texts[0].replace(GS, "␝")
                    lines.append(t if len(t) <= 60 else t[:57] + "…")
            old = [x for x in seen if x]
            if old: lines.append("Уже был: " + (f"{len(old)} из {n}" if n > 1 else f"{old[0][1][:16]}, раз: {old[0][0]}"))
            self.toast("\n".join(lines), kind="warn" if warn else "ok")

    def ocr(self, img, source):
        """Распознавание текста в отдельном потоке, чтобы окно не подвисало."""
        self.busy = True
        self._ocr_running = True
        def work():
            try:
                lines, lang = run_ocr(img); err = None
            except OcrError as ex:
                lines, lang, err = [], None, str(ex)
            except Exception as ex:
                lines, lang, err = [], None, f"Ошибка распознавания текста: {ex}"
            events.put(("ocr_done", (img, lines, lang, err, source)))
        threading.Thread(target=work, daemon=True).start()

    def ocr_done(self, img, lines, lang, err, source):
        self.busy = False
        self._ocr_running = False
        from_editor = source.startswith("редактор")       # из редактора: окно не перекрывает работу, текст — в уведомлении
        if SHOW_WINDOW:
            self.results.add_text(img, lines, lang, err, source)
            if not from_editor: self.results.show()
        if err or not lines:
            self.beep(False)
            if SHOW_TOAST or not SHOW_WINDOW or from_editor:
                self.toast(err or "Текст не найден", kind="bad", secs=8 if err else None)
            return
        self.set_clipboard(ocr_join(lines))
        self.beep(True)
        if from_editor:
            shown = "\n".join((l if len(l) <= 70 else l[:67] + "…") for l in lines[:4]) + ("\n…" if len(lines) > 4 else "")
            self.toast(f"Текст скопирован · строк: {len(lines)}\n{shown}\nЩёлкните — весь текст в окне результатов", secs=7)
            return
        if SHOW_TOAST or not SHOW_WINDOW:
            first = lines[0] if len(lines[0]) <= 60 else lines[0][:57] + "…"
            self.toast(f"Текст скопирован · строк: {len(lines)}\n{first}", kind="ok")

    def beep(self, ok):
        if BEEP and IS_WIN:
            try:
                import winsound
                winsound.MessageBeep(winsound.MB_OK if ok else winsound.MB_ICONHAND)
            except Exception:
                pass

    def log(self, texts, gs1=None):
        if not HISTORY_FILE: return
        try:
            seen = seen_codes()
            with open(os.path.join(DATA_DIR, HISTORY_FILE), "a", encoding="utf-8") as fh:
                ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                for i, t in enumerate(texts):
                    mark = "GS1" if gs1 and gs1[i] else ("НЕ_GS1" if fields_dict(t) else "-")
                    t = t.replace(GS, "<GS>"); fh.write(f"{ts}\t{mark}\t{t}\n")
                    seen[t] = (seen.get(t, (0,))[0] + 1, ts)
        except Exception:
            pass

    def toast(self, text, kind="ok", secs=None, on_click=None):
        if self.toast_win:
            try: self.toast_win.destroy()
            except Exception: pass
        w = tk.Toplevel(self.root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        try: w.attributes("-alpha", 0.95)
        except Exception: pass
        bg, fg = {"ok": ("#16261d", "#7ee2a8"), "bad": ("#2d1618", "#ff9aa0"), "warn": ("#2e2410", "#ffcf6e")}[kind]
        frm = tk.Frame(w, bg=bg, padx=16, pady=12, highlightthickness=1, highlightbackground=fg)
        frm.pack()
        first, *rest = text.split("\n")
        tk.Label(frm, text={"ok": "✓  ", "bad": "✕  ", "warn": "⚠  "}[kind] + first, bg=bg, fg=fg,
                 font=(F_UI, 11, "bold"), anchor="w", justify="left").pack(anchor="w")
        if rest:
            tk.Label(frm, text="\n".join(rest), bg=bg, fg="#e8ecef", font=(F_MONO, 10), anchor="w", justify="left").pack(anchor="w", pady=(4, 0))
        w.update_idletasks()
        sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
        w.geometry(f"+{sw - w.winfo_width() - 24}+{sh - w.winfo_height() - 72}")
        for el in (w, frm, *frm.winfo_children()):
            el.bind("<Button-1>", lambda e=None: (w.destroy(), on_click() if on_click else events.put(("show", None))))
        w.after(int((secs or TOAST_SECONDS) * 1000), lambda: w.winfo_exists() and w.destroy())
        self.toast_win = w


# ---------------------- трей ----------------------
def start_tray():
    try:
        import pystray
    except Exception:
        events.put(("error", "Значок в трее недоступен: установите pystray (install.bat)"))
        return None
    menu = pystray.Menu(
        pystray.MenuItem("Открыть окно результатов", lambda: events.put(("show", None)), default=True),
        pystray.MenuItem(lambda item: f"Выделить код\t{hotkey_label(HOTKEY_SELECT)}", lambda: events.put(("select", None))),
        pystray.MenuItem(lambda item: f"Весь экран\t{hotkey_label(HOTKEY_SCREEN)}", lambda: events.put(("screen", None))),
        pystray.MenuItem(lambda item: f"Распознать текст\t{hotkey_label(HOTKEY_OCR)}", lambda: events.put(("ocr", None))),
        pystray.MenuItem(lambda item: f"Скриншот\t{hotkey_label(HOTKEY_SHOT)}", lambda: events.put(("shot", None))),
        pystray.MenuItem(lambda item: ("■ Остановить запись" if REC_STATE["on"] else "Запись экрана")
                         + f"\t{hotkey_label(HOTKEY_REC)}", lambda: events.put(("rec", None))),
        pystray.MenuItem("Закрыть закреплённые скриншоты", lambda: events.put(("pins_close", None))),
        pystray.MenuItem("Настройки…", lambda: events.put(("settings", None))),
        pystray.MenuItem("Открыть журнал", lambda: open_history()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Выход", lambda icon: (icon.stop(), events.put(("quit", None)))),
    )
    icon = pystray.Icon("dm_hotkey", make_icon(64, small=True), f"{APP_TITLE} — {hotkey_label(HOTKEY_SELECT)}", menu)
    icon.run_detached()
    return icon

def history_lines(limit=50_000_000):
    """Записи журнала, новые сверху (предел — около полумиллиона кодов)."""
    try:
        with open(os.path.join(DATA_DIR, HISTORY_FILE), "rb") as fh:
            fh.seek(0, 2); n = fh.tell(); fh.seek(max(0, n - limit)); data = fh.read().decode("utf-8", "replace")
    except Exception:
        return []
    lines = data.replace("\r", "").split("\n")            # не splitlines: она рвёт строку и на разделителе GS
    if n > limit: lines = lines[1:]                          # первая строка могла попасть наполовину
    return [l.replace(GS, "<GS>") for l in reversed(lines) if l.strip()]

def shot_files():
    """[(когда, путь, размер)] всех сохранённых скриншотов, новые сверху. scandir отдаёт даты сразу — быстро и на тысячах файлов."""
    found, todo = [], [shot_dir()]
    while todo:
        try:
            with os.scandir(todo.pop()) as it:
                for e in it:
                    if e.is_dir(follow_symlinks=False): todo.append(e.path)
                    elif e.name.lower().endswith((".png", ".jpg", ".jpeg")):
                        x = e.stat(); found.append((datetime.datetime.fromtimestamp(x.st_mtime), e.path, x.st_size))
        except OSError: pass
    return sorted(found, reverse=True)

def saved_shots(): return [(w, p) for w, p, _ in shot_files()]

def old_shots(days, now=None):
    """[(путь, размер)] снимков старше стольких дней. Только файлы, которые назвал сам сканер, и дата — из имени:
    в папке могут лежать и чужие картинки, их не трогаем."""
    edge, out = (now or datetime.datetime.now()) - datetime.timedelta(days), []
    for _, p, size in shot_files():
        k = re.fullmatch(r"Скриншот (\d{4}-\d\d-\d\d \d\d-\d\d-\d\d)( \(\d+\))?\.png", os.path.basename(p))
        try:
            if k and datetime.datetime.strptime(k.group(1), "%Y-%m-%d %H-%M-%S") < edge: out.append((p, size))
        except ValueError: pass
    return out

def size_text(n):
    return f"{n / 1e9:.1f} ГБ".replace(".", ",") if n >= 1e9 else f"{max(1, round(n / 1e6))} МБ" if n >= 5e5 else f"{max(1, round(n / 1e3))} КБ" if n else "0"

def to_trash(paths):
    """Файлы — в корзину Windows. Если корзины на диске нет, Windows сама спросит, удалять ли насовсем."""
    class Op(ctypes.Structure):
        _fields_ = [("hwnd", ctypes.c_void_p), ("func", ctypes.c_uint), ("src", ctypes.c_void_p), ("dst", ctypes.c_void_p),
                    ("flags", ctypes.c_ushort), ("aborted", ctypes.c_int), ("maps", ctypes.c_void_p), ("title", ctypes.c_wchar_p)]
    buf = ctypes.create_unicode_buffer("\0".join(map(os.path.normpath, paths)) + "\0")     # второй ноль добавит сам буфер
    op = Op(func=3, src=ctypes.cast(buf, ctypes.c_void_p), flags=0x40 | 0x10 | 0x4000)       # в корзину, без вопросов; насовсем — спросить
    return ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op)) == 0 and not op.aborted

class ShotIndex:
    """Текст на скриншотах — для поиска. Читает их по одному в фоне одним потоком с низким приоритетом и ждёт,
    пока человек распознаёт сам или пишет видео. Текст лежит в shots_text.db рядом с настройками."""
    LOOK = str.maketrans("ёасеорхуктнвм01i|5", "eaceopxykthbmolll" + "s")   # похожие буквы и цифры — одно и то же

    def __init__(self): self.left, self.again, self.thread, self.lock, self.busy = 0, False, None, threading.Lock(), lambda: False

    @staticmethod
    def file(): return os.path.join(DATA_DIR, "shots_text.db")

    @classmethod
    def key(cls, s): return " ".join(s.lower().translate(cls.LOOK).split())

    def db(self):
        import sqlite3
        con = sqlite3.connect(self.file(), timeout=10)
        con.execute("create table if not exists shots(path text primary key, at real, text text)"); return con

    def search(self, query):
        """Пути снимков, где есть все слова запроса."""
        words = [w for w in self.key(query).split()]
        if not words or not os.path.exists(self.file()): return set()
        con = self.db()
        try: return {p for p, in con.execute("select path from shots where " + " and ".join(["instr(text, ?) > 0"] * len(words)), words)}
        finally: con.close()

    def kick(self):
        """Прочитать новые снимки (если поиск включён); уже идёт — проверит папку ещё раз в конце."""
        if not SHOT_SEARCH or not OCR_MODELS: return
        with self.lock:
            self.again = True
            if self.thread: return
            self.thread = threading.Thread(target=self.work, daemon=True); self.thread.start()

    def clear(self):
        with self.lock:
            if not self.thread and os.path.exists(self.file()): os.remove(self.file())    # идёт чтение — уберёт сам поток

    def work(self):
        if IS_WIN: ctypes.windll.kernel32.SetThreadPriority(ctypes.c_void_p(-2), -2)
        eng = None
        while True:
            with self.lock:
                if not self.again or not SHOT_SEARCH:
                    self.left, self.thread = 0, None; break
                self.again = False
            try:
                con = self.db()
                try:
                    have = dict(con.execute("select path, at from shots"))
                    todo = [(round(w.timestamp(), 2), p) for w, p in saved_shots() if have.get(p) != round(w.timestamp(), 2)]
                    self.left = len(todo)
                    for at, p in todo:
                        while self.busy() and SHOT_SEARCH: time.sleep(0.5)
                        if not SHOT_SEARCH: break
                        try:
                            with Image.open(p) as im: im = im.convert("RGB")
                            eng = eng or PaddleOcr(OCR_MODELS, fast=False, threads=1)
                            text = self.key("\n".join(ocr_row_text(x) for x in eng.lines(im, workers=1, limit=1600)))
                        except (OSError, ValueError): text = ""                # битый файл — второй раз не пробуем
                        con.execute("insert or replace into shots values(?, ?, ?)", (p, at, text)); con.commit()
                        self.left -= 1; time.sleep(0.1)
                finally: con.close()
            except Exception:                                            # нет места, занят файл — попробуем при следующем снимке
                with self.lock: self.left, self.thread = 0, None
                return
        if not SHOT_SEARCH: self.clear()

SHOT_INDEX = ShotIndex()

_seen = {"file": None, "codes": {}}

def seen_codes():
    """{код: (сколько раз, когда в последний раз)} по журналу. Читается один раз, дальше дополняется."""
    p = os.path.join(DATA_DIR, HISTORY_FILE)
    if _seen["file"] != p:
        d = {}
        for l in reversed(history_lines()):
            x = l.split("\t", 2)
            if len(x) == 3: d[x[2]] = (d.get(x[2], (0,))[0] + 1, x[0])
        _seen.update(file=p, codes=d)
    return _seen["codes"]

def seen_before(text):
    """Когда этот код уже сканировали: (раз, когда) или None. Штрихкод товара (EAN, UPC) у всех одинаков — не считаем."""
    if text.isdigit() and len(text) <= 14: return None
    return seen_codes().get(text.replace(GS, "<GS>"))

def journal_xlsx(path, lines):
    """Записи журнала — в книгу Excel. Всё пишется текстом: нули в начале GTIN не теряются, формулы не сработают."""
    import zipfile
    from xml.sax.saxutils import escape
    def cell(v, st=0): return f'<c t="inlineStr"{" s=" + chr(34) + "1" + chr(34) if st else ""}><is><t xml:space="preserve">{escape(re.sub("[\x00-\x08\x0b-\x1f]", " ", v))}</t></is></c>'
    head = ("Дата", "Время", "Проверка", "GTIN", "Серийный номер", "Код")
    rows = ["<row>" + "".join(cell(h, 1) for h in head) + "</row>"]
    for l in lines:
        x = l.split("\t", 2)
        if len(x) < 3: rows.append("<row>" + cell("") * 5 + cell(l) + "</row>"); continue
        f = fields_dict(x[2].replace("<GS>", GS)); d, _, t = x[0].partition(" ")
        rows.append("<row>" + "".join(map(cell, (d, t, {"НЕ_GS1": "не GS1"}.get(x[1], x[1]), f.get("01", ""), f.get("21", ""), x[2]))) + "</row>")
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'; top = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"; pk = "http://schemas.openxmlformats.org/package/2006"
    ct = "application/vnd.openxmlformats-officedocument.spreadsheetml."
    widths = "".join(f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>' for i, w in enumerate((12, 10, 11, 17, 24, 70), 1))
    parts = {
        "[Content_Types].xml": f'<Types xmlns="{pk}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            f'<Override PartName="/xl/workbook.xml" ContentType="{ct}sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="{ct}worksheet+xml"/>'
            f'<Override PartName="/xl/styles.xml" ContentType="{ct}styles+xml"/></Types>',
        "_rels/.rels": f'<Relationships xmlns="{pk}/relationships"><Relationship Id="r1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f'<workbook {ns} xmlns:r="{rel}"><sheets><sheet name="Коды" sheetId="1" r:id="r1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": f'<Relationships xmlns="{pk}/relationships"><Relationship Id="r1" Type="{rel}/worksheet" Target="worksheets/sheet1.xml"/>'
            f'<Relationship Id="r2" Type="{rel}/styles" Target="styles.xml"/></Relationships>',
        "xl/styles.xml": f'<styleSheet {ns}><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
            '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border/></borders>'
            '<cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="2"><xf numFmtId="49" xfId="0" applyNumberFormat="1"/><xf fontId="1" xfId="0" applyFont="1"/></cellXfs></styleSheet>',
        "xl/worksheets/sheet1.xml": f'<worksheet {ns}><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
            f'<cols>{widths}</cols><sheetData>{"".join(rows)}</sheetData><autoFilter ref="A1:F{len(rows)}"/></worksheet>'}
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for n, x in parts.items(): z.writestr(n, top + x)

def day_title(d):
    return f"{d.day} {MONTHS_OF[d.month - 1]} {d.year}, {WEEKDAYS[d.weekday()]}"

def open_file(path):
    """Открыть файл программой по умолчанию. Через проводник — чтобы она не получила права администратора от сканера."""
    if IS_WIN: subprocess.Popen(["explorer", os.path.normpath(path)])
    else: subprocess.Popen(["xdg-open", path])

def open_history():
    p = os.path.join(DATA_DIR, HISTORY_FILE)
    if not os.path.exists(p): open(p, "a").close()
    if IS_WIN: os.startfile(p)
    else:
        import subprocess; subprocess.Popen(["xdg-open", p])


def open_update_page():
    if IS_WIN: subprocess.Popen(["explorer", UPDATE_PAGE])  # через проводник — браузер откроется с обычными правами
    else:
        import webbrowser; webbrowser.open(UPDATE_PAGE)


def main():
    if "--update-watch" in sys.argv: update_watch(); return
    load_settings()
    if "--test" in sys.argv:  # распознать файл: python dm_hotkey.py --test картинка.png
        try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception: pass
        codes, _, dotted = decode(Image.open(sys.argv[-1]))
        if dotted: print("(точечная маркировка)")
        for b in codes:
            print(b.symbology_identifier, "GS1" if is_gs1(b) else ("НЕ GS1" if fields_dict(b.text) else "-"), repr(b.text))
        return

    if "--admin-setup" in sys.argv:  # перезапуск с правами администратора из настроек
        wait_previous(); release_lock()     # иначе already_running() ниже увидит собственный мьютекс
        if is_admin():
            try: admin_task_install()
            except Exception: pass
    elif IS_WIN and RUN_AS_ADMIN and not is_admin() and "--no-elevate" not in sys.argv:
        # обычный запуск (ярлык, автозапуск из реестра) — передаём эстафету заданию с правами администратора
        running = already_running()
        release_lock()
        if not running and task_exists():
            if "--settings" in sys.argv: send_command("settings")
            elif "--autostart" not in sys.argv: send_command("show")
            if _schtasks("/Run", "/TN", TASK_NAME): return
            take_command()

    if already_running():
        # передаём команду работающему экземпляру: ярлык «Настройки» — открыть настройки, иначе — показать окно
        cmd = "settings" if "--settings" in sys.argv else ("" if "--autostart" in sys.argv else "show")
        if not cmd or send_command(cmd):
            return
        r = tk.Tk(); r.withdraw()
        app = type("X", (), {})()
        app.root, app.toast_win = r, None
        App.toast(app, f"Сканер уже запущен\nЗначок в трее, {hotkey_label(HOTKEY_SELECT)} — сканировать", kind="warn", secs=4)
        r.after(4200, r.destroy)
        r.mainloop()
        return

    pending = take_command(max_age=20)  # свежая команда — от запуска через задание; старая не нужна
    app = App()
    failed = app.hotkeys.apply_current()
    tray = app.tray = start_tray()
    def poll_commands():
        cmd = take_command()
        if cmd == "settings": events.put(("settings", None))
        elif cmd == "show": events.put(("show", None))
        elif cmd == "quit": events.put(("quit", None))  # установщик обновляет программу
        app.root.after(400, poll_commands)
    app.root.after(400, poll_commands)
    if os.path.exists(UPD_WAIT):                             # нас запустил сторож обновления: сообщаем, что всё работает
        def started():
            with open(UPD_OK, "w") as fh: fh.write(APP_VERSION)
            app.toast(f"Обновлено до версии {APP_VERSION}", secs=6)
        app.root.after(2000, started)
    elif os.path.exists(UPD_FAILED):
        os.remove(UPD_FAILED)
        app.root.after(1500, lambda: app.toast(f"Новая версия не запустилась\nВернулась прежняя, {APP_VERSION}", kind="warn", secs=10))
    app.root.after(20000, app.update_loop)
    if "--autostart" not in sys.argv:  # при входе в Windows — без всплывающего окна
      app.toast(f"Сканер запущен\n{hotkey_label(HOTKEY_SELECT)} — код или штрихкод\n{hotkey_label(HOTKEY_SCREEN)} — весь экран\n"
              f"{hotkey_label(HOTKEY_OCR)} — распознать текст\nВыход — через значок в трее",
              kind="ok", secs=5)
    if failed:
        app.toast("Сочетание занято другой программой: " + ", ".join(hotkey_label(s) for s in failed)
                  + "\nВыберите другое в «Настройках»", kind="bad", secs=10)
        app.root.after(800, app.open_settings)
    if "--settings" in sys.argv or pending == "settings": app.root.after(500, app.open_settings)
    elif pending == "show": events.put(("show", None))
    if IS_WIN and RUN_AS_ADMIN:
        if is_admin():  # путь к программе мог измениться после обновления; автозапуск из реестра — в задание
            if "--admin-setup" not in sys.argv: threading.Thread(target=admin_task_install, daemon=True).start()
        elif "--no-elevate" not in sys.argv:
            app.toast("Права администратора не получены — горячие клавиши не сработают поверх окон администратора."
                      "\nВключите режим заново в «Настройках»", kind="warn", secs=8)
    if "--demo" in sys.argv:  # для проверки окна без экрана: --demo картинка.png ...
        for p in [a for a in sys.argv[1:] if not a.startswith("--")]:
            app.process(Image.open(p), os.path.basename(p))
    app.root.mainloop()
    if tray:
        try: tray.stop()
        except Exception: pass


if __name__ == "__main__":
    main()
