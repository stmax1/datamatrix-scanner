"""Автотесты логики сканера (без окна и без Windows): python -m pytest -q"""
import time
import os
import sys

import pytest
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import dm_hotkey as m  # noqa: E402

DATA = os.path.join(ROOT, "tests", "data")
SAMPLES = os.path.join(ROOT, "web", "samples")
GS = "\x1d"


def img(*p):
    return Image.open(os.path.join(*p))


# ---------- разбор GS1 ----------
def test_parse_gs1_with_gs():
    f, rest = m.parse_gs1("0104607012345677215Xk7!aB2qL9pR" + GS + "91EE11" + GS + "92abc=")
    assert f == [("01", "04607012345677"), ("21", "5Xk7!aB2qL9pR"), ("91", "EE11"), ("92", "abc=")]
    assert rest == ""


def test_parse_gs1_without_gs_guesses_serial_end():
    f, _ = m.parse_gs1("010460000000000821123456789012393AbC1")
    assert dict(f)["93"] == "AbC1"


def test_parse_gs1_brackets_form():
    f, _ = m.parse_gs1("(01)04600000000008(21)5TESTser01&-;(93)Ab1Q")
    assert f == [("01", "04600000000008"), ("21", "5TESTser01&-;"), ("93", "Ab1Q")]


def test_not_gs1_text():
    assert m.parse_gs1("hello") == ([], "")


@pytest.mark.parametrize("gtin,ok", [("04607012345677", True), ("04600000000008", True), ("04607012345678", False)])
def test_gtin_check_digit(gtin, ok):
    assert m.gtin_ok(gtin) is ok


def test_ki_without_crypto_tail():
    assert m.ki_of("0104607012345677215Xk7!aB2qL9pR" + GS + "93AbC1") == "0104607012345677215Xk7!aB2qL9pR"


def test_clipboard_gs_modes(monkeypatch):
    t = "01046070123456772112" + GS + "93ab12"
    monkeypatch.setattr(m, "GS_MODE", "tag")
    assert m.for_clipboard(t) == "01046070123456772112<GS>93ab12"
    monkeypatch.setattr(m, "GS_MODE", "none")
    assert m.for_clipboard(t) == "0104607012345677211293ab12"


# ---------- распознавание ----------
def test_gs1_datamatrix_has_fnc1():
    codes, _, dotted = m.decode(img(SAMPLES, "gs1.png"))
    assert codes and m.is_gs1(codes[0]) and codes[0].symbology_identifier == "]d2" and not dotted


def test_plain_datamatrix_is_not_gs1():
    codes, _, _ = m.decode(img(SAMPLES, "plain.png"))
    assert codes and not m.is_gs1(codes[0]) and codes[0].symbology_identifier == "]d1"
    assert m.fields_dict(codes[0].text)  # текст похож на код маркировки


def test_dotted_gs1_code():
    codes, _, dotted = m.decode(img(SAMPLES, "dots.png"))
    assert dotted and codes and m.is_gs1(codes[0])


def test_dotted_code_with_brackets():
    codes, _, dotted = m.decode(img(DATA, "dots-brackets.png"))
    assert dotted and codes
    b = codes[0]
    assert b.text.startswith("(01)") and not m.is_gs1(b)
    assert m.fields_dict(b.text)["01"] == "04600000000008"


def test_ean13(monkeypatch):
    monkeypatch.setattr(m, "SCAN_FORMATS", "all")
    codes, _, _ = m.decode(img(DATA, "ean13.png"))
    assert codes and codes[0].text == "4607012345677" and m.fmt_name(codes[0]) == "EAN-13"


def test_gs1_128_is_gs1(monkeypatch):
    monkeypatch.setattr(m, "SCAN_FORMATS", "all")
    codes, _, _ = m.decode(img(DATA, "gs1-128.png"))
    assert codes and m.is_gs1(codes[0]) and m.fields_dict(codes[0].text)["10"] == "AB123"


def test_only_datamatrix_skips_barcodes(monkeypatch):
    monkeypatch.setattr(m, "SCAN_FORMATS", "dm")
    codes, _, _ = m.decode(img(DATA, "ean13.png"))
    assert codes == []


# ---------- склейка распознанного текста ----------
def L(y0, y1, t):
    return (y0, y1, 0, t, [])


def test_ocr_merge_takes_fuller_line():
    # реальный случай: Windows обрывает строку на «(21», раздвинутый прогон дочитывает до конца
    ru = [L(0, 30, "код не наиден:"), L(40, 70, "(01)04600000000008 (21)")]
    en = [L(0, 30, "KOA He HanaeH.•"), L(40, 70, "(01)04600000000008")]
    sp = [L(40, 70, "Awe(01)04600000000008(21)5TESTsn4xLZA0(93)VW8V")]
    assert m.merge_ocr_passes([ru, en, sp], {0}) == ["код не наиден:", "(01)04600000000008(21)5TESTsn4xLZA0(93)VW8V"]


def test_ocr_merge_keeps_russian_text():
    ru = [L(0, 30, "Код не найден:"), L(40, 70, "Пиво светлое 0,45 л")]
    en = [L(0, 30, "Kog He HanAeH:"), L(40, 70, "Nnso cBeTnoe 0,45 n")]
    assert m.merge_ocr_passes([ru, en], {0}) == ["Код не найден:", "Пиво светлое 0,45 л"]


def test_ocr_merge_fills_missing_word():
    ru = [(0, 20, 5, "Партия шт.", [(5, 60, "Партия"), (300, 400, "шт.")])]
    en = [(0, 20, 5, "naptun AB-7781/2026 wt.", [(5, 60, "naptun"), (70, 280, "AB-7781/2026"), (300, 400, "wt.")])]
    assert m.merge_ocr_passes([ru, en], {0}) == ["Партия AB-7781/2026 шт."]


def test_vote_per_character():
    assert m._vote([("VWBV", "ru"), ("vwgv", "en-US"), ("VW8V", "en-US"), ("VW8V", "ru"), ("VWBV", "en-US"),
                    ("VW8V", "en-US")], True) == "VW8V"
    assert m._vote([("LcS", "ru"), ("Lcs", "ru"), ("LcS", "en-US"), ("LcS", "en-US")], True) == "LcS"


def test_spaced_layout_finds_char_gaps():
    lay = m.spaced_layout(img(DATA, "text.png").crop((0, 40, 620, 72)).convert("RGB"))
    assert lay and lay["ins"] and lay["spaces"]


# ---------- горячие клавиши ----------
def test_hotkey_parse_and_validate():
    assert m._parse_hotkey("ctrl+alt+d")[:2] == (0x3, ord("D"))
    assert m._parse_hotkey("win+shift+t")[:2] == (0xC, ord("T"))
    assert m.validate_hotkey("z")              # одна буква — нельзя
    assert m.validate_hotkey("ctrl+alt+d") is None
    assert m.validate_hotkey("f9") is None


def test_ocr_merge_tilted_monitor_photo():
    """Фото монитора под углом (реальные прогоны Windows из ocr_debug.txt, координаты — как на фото):
    строки наклонены, длинная строка по высоте перекрывает соседнюю."""
    def W(x0, x1, t):
        return (x0, x1, t)

    def line(y0, y1, x0, text, words=()):
        return (y0, y1, x0, text, list(words))
    # цвет ×2, ru — самый чистый прогон основного языка
    c2ru = [line(4, 20, 5, "Линия 2"), line(58, 86, 70, "Принтер VideoJet"), line(104, 126, 142, "Ошибка"),
            line(128, 140, 142, "заказ FFAUJOO-0012S8"),
            line(150, 192, 148, "Ошибка печати: Не удалось получить КМ из Роо1 по продукту,"),
            line(186, 212, 150, "Нет доступных КМ", [W(150, 190, "Нет"), W(196, 290, "доступных"), W(296, 330, "КМ")]),
            line(238, 254, 100, "Информация о заказе"), line(300, 316, 140, "Сброс ошиб«и")]
    s2ru = [line(4, 20, 5, "Линия 2"), line(58, 86, 70, "Принтер VideoJet"), line(104, 126, 142, "Ошибка"),
            line(118, 132, 380, "• • Run: • • Оборвп»«•"),
            line(150, 192, 148, "Ошибка печати: Не удалось получить КМ из Роо1 по продукту,"),
            line(186, 212, 150, "Нет доступных КМ"), line(238, 254, 100, "Информация о заказе"),
            line(300, 316, 140, "Сброс ошибки")]
    b2ru = [line(0, 14, 5, "• .рчдг». КМ"), line(58, 86, 70, "Принтер VideoJet"),
            line(150, 192, 148, "Ошибка печати: Не удалось получить КМ из Роо' ло продукту"),
            line(186, 212, 150, "Нет доступных КМ"), line(300, 316, 140, "Сброс ашАи")]
    c1ru = [line(58, 86, 70, "Принтер VideoJet"), line(240, 256, 100, "Информация о Заказе"),
            line(262, 276, 150, "троизволслва: 27.10.2026")]
    # английский прогон: та же длинная строка транслитом и с наклоном — по высоте задевает «Нет доступных КМ»
    c2en = [line(58, 86, 70, "npMHTep VideoJet"),
            line(160, 200, 148, "OLUM6Ka neqarw. He YAanocb nonygHTb KM «3 Pool no npqyrry,",
                 [W(148, 230, "OLUM6Ka"), W(236, 300, "neqarw."), W(306, 330, "He"), W(336, 420, "YAanocb"),
                  W(426, 520, "nonygHTb"), W(526, 556, "KM"), W(562, 590, "«3"), W(596, 640, "Pool"),
                  W(646, 670, "no"), W(676, 760, "npqyrry,")]),
            line(300, 316, 140, "C6poc OWH6«ø")]
    passes = [c1ru, c2ru, s2ru, b2ru, c2en]
    out = m.merge_ocr_passes(passes, {0, 1, 2, 3})
    assert "Ошибка печати: Не удалось получить КМ из Роо1 по продукту," in out
    assert "Нет доступных КМ" in out                       # без чужих слов из наклонной соседней строки
    assert not any("OLUM6Ka" in l or "npMHTep" in l for l in out)
    assert "Сброс ошибки" in out                           # выбрано по согласию прогонов
    assert not any("рчдг" in l or "Оборвп" in l for l in out)  # одиночный мусор не добавлен
    assert out.count("Принтер VideoJet") == 1


# ---------- скриншоты ----------
def test_save_shot_unique_names(tmp_path):
    img = Image.new("RGB", (40, 30), "white")
    a = m.save_shot(img, str(tmp_path))
    b = m.save_shot(img, str(tmp_path))
    assert a != b and os.path.exists(a) and os.path.exists(b) and a.endswith(".png")
    assert Image.open(a).size == (40, 30)


def test_shot_dir_default_and_custom(monkeypatch):
    monkeypatch.setattr(m, "SHOT_DIR", "")
    assert m.shot_dir() == m.default_shot_dir() and m.shot_dir().endswith("Скриншоты сканера")
    monkeypatch.setattr(m, "SHOT_DIR", "/tmp/x")
    assert m.shot_dir() == "/tmp/x"


def test_shot_hotkey_registered_in_settings():
    assert "HOTKEY_SHOT" in m.SETTING_KEYS and m.HotkeyManager.ACTIONS[4] == "shot"
    assert m.validate_hotkey(m.DEFAULTS["HOTKEY_SHOT"]) is None


# ---------- пометки на скриншоте ----------
def _px(im):
    """Пиксели RGB-картинки списком (без устаревшего Image.getdata)."""
    b = im.convert("RGB").tobytes()
    return [tuple(b[i:i + 3]) for i in range(0, len(b), 3)]


def _text_img():
    from PIL import ImageDraw
    im = Image.new("RGB", (300, 80), "white")
    ImageDraw.Draw(im).text((10, 25), "SECRET 0104607012345677", fill="black", font=m._mark_font(20))
    return im


def test_blackout_hides_completely():
    im = _text_img()
    out = m.render_marks(im, [{"tool": "blackout", "p1": (5, 20), "p2": (295, 60), "color": "#000000", "size": 2}])
    assert set(_px(out.crop((5, 20, 295, 60)))) == {(0, 0, 0)}


def test_pixelate_destroys_detail():
    im = _text_img()
    out = m.render_marks(im, [{"tool": "pixelate", "p1": (5, 20), "p2": (295, 60), "color": "#000000", "size": 2}])
    reg = out.crop((5, 20, 295, 60))
    assert reg.tobytes() != im.crop((5, 20, 295, 60)).tobytes()
    # крупные блоки: в каждом ряду мало разных цветов по сравнению с исходным текстом
    assert len(set(_px(reg))) < len(set(_px(im.crop((5, 20, 295, 60)))))


def test_highlight_keeps_text_dark():
    im = _text_img()
    out = m.render_marks(im, [{"tool": "highlight", "p1": (5, 20), "p2": (295, 60), "color": "#fdd835", "size": 2}])
    darkest = min(sum(p) for p in _px(out.crop((5, 20, 295, 60))))
    assert darkest < 120                                    # текст под маркером остался тёмным
    r, g, b = out.getpixel((290, 22))
    assert r > 200 and g > 180 and b < 160                  # фон стал жёлтым


def test_arrow_and_step_drawn():
    im = Image.new("RGB", (200, 120), "white")
    out = m.render_marks(im, [{"tool": "arrow", "p1": (10, 100), "p2": (180, 20), "color": "#e53935", "size": 2},
                              {"tool": "step", "p1": (40, 40), "p2": (40, 40), "n": 3, "color": "#1e88e5", "size": 2}])
    assert out.getpixel((176, 23))[0] > 200 and out.getpixel((176, 23))[1] < 100   # наконечник стрелки
    r, g, b = out.getpixel((40 - 8, 40))                                          # внутри кружка с номером
    assert abs(r - 30) < 25 and abs(g - 136) < 25 and abs(b - 229) < 25


def test_render_scaled_matches_size():
    im = Image.new("RGB", (400, 200), "white")
    marks = [{"tool": "rect", "p1": (20, 20), "p2": (380, 180), "color": "#e53935", "size": 2}]
    assert m.render_marks(im.resize((200, 100)), marks, 0.5).size == (200, 100)


def test_hit_and_snap():
    marks = [{"tool": "line", "p1": (0, 50), "p2": (200, 50), "color": "#e53935", "size": 2},
             {"tool": "rect", "p1": (50, 0), "p2": (150, 30), "color": "#e53935", "size": 2}]
    assert m.hit_mark(marks, 100, 52) == 0 and m.hit_mark(marks, 100, 15) == 1 and m.hit_mark(marks, 100, 90) is None
    assert m.snap_point((0, 0), (100, 7), "line")[1] == pytest.approx(0, abs=1e-6)
    assert m.snap_point((0, 0), (40, -90), "rect") == (90, -90)


def test_arrow_shape():
    poly = m.arrow_polygon((0, 0), (200, 0), 5)
    assert poly[3] == (200, 0)                                   # остриё — в конечной точке
    assert poly[2][1] == pytest.approx(-poly[4][1])               # наконечник симметричен
    assert abs(poly[0][1]) < abs(poly[1][1]) < abs(poly[2][1])    # древко сужается к хвосту, наконечник шире
    assert poly[1][0] > poly[2][0]                                # вырез: древко входит глубже основания крыльев


def test_arrow_antialiased():
    im = Image.new("RGB", (220, 120), "white")
    out = m.render_marks(im, [{"tool": "arrow", "p1": (10, 100), "p2": (200, 20), "color": "#e53935", "size": 2}])
    reds = {p for p in _px(out) if p[0] > 150 and p[1] < 200}
    assert len(reds) > 10                                         # сглаженные края — много промежуточных оттенков


# ---------- размытие и перемещение пометок ----------
def test_blur_hides_text():
    im = _text_img()
    out = m.render_marks(im, [{"tool": "blur", "p1": (5, 20), "p2": (295, 60), "color": "#000000", "size": 2}])
    darkest = min(sum(p) for p in _px(out.crop((5, 20, 295, 60))))
    assert darkest > 300                       # чёрных букв больше нет — всё размыто в светлое
    assert out.getpixel((2, 2)) == (255, 255, 255)   # вне области картинка не тронута


def test_grab_and_move_marks():
    arrow = {"tool": "arrow", "p1": (0, 100), "p2": (200, 100), "color": "#e53935", "size": 2}
    rect = {"tool": "rect", "p1": (300, 50), "p2": (400, 150), "color": "#e53935", "size": 2}
    step = {"tool": "step", "p1": (500, 100), "p2": (500, 100), "n": 1, "color": "#e53935", "size": 2}
    marks = [arrow, rect, step]
    assert m.grab_mark(marks, 100, 101) == (0, "move")
    assert m.grab_mark(marks, 199, 100) == (0, "p2") and m.grab_mark(marks, 1, 100) == (0, "p1")
    assert m.grab_mark(marks, 300, 100) == (1, "move")      # за край рамки
    assert m.grab_mark(marks, 350, 100) is None             # внутри рамки — можно рисовать
    assert m.grab_mark(marks, 503, 97) == (2, "move")
    mv = m.moved_mark(arrow, "move", 10, -5)
    assert mv["p1"] == (10, 95) and mv["p2"] == (210, 95) and arrow["p1"] == (0, 100)   # исходная не меняется
    assert m.moved_mark(arrow, "p2", 0, 0, (150, 30))["p2"] == (150, 30)


# ---------- запись экрана ----------
def test_rec_hotkey_and_settings():
    assert m.HotkeyManager.ACTIONS[5] == "rec"
    for k in ("HOTKEY_REC", "REC_FORMAT", "REC_FPS", "REC_CURSOR", "REC_DIR"):
        assert k in m.SETTING_KEYS
    assert m.validate_hotkey(m.DEFAULTS["HOTKEY_REC"]) is None
    assert len({m.DEFAULTS[k] for k in ("HOTKEY_SELECT", "HOTKEY_SCREEN", "HOTKEY_OCR", "HOTKEY_SHOT", "HOTKEY_REC")}) == 5


def test_rec_dir_default_and_custom(monkeypatch):
    monkeypatch.setattr(m, "REC_DIR", "")
    assert m.rec_dir().endswith("Записи сканера")
    monkeypatch.setattr(m, "REC_DIR", "/tmp/мои записи")
    assert m.rec_dir() == "/tmp/мои записи"


def test_duration_and_size_text():
    assert m.fmt_duration(0) == "0:00" and m.fmt_duration(75.9) == "1:15" and m.fmt_duration(3725) == "1:02:05"
    assert m.fmt_size(3_400_000) == "3,4 МБ" and m.fmt_size(15_300) == "15 КБ"


def test_recorder_even_size_and_cursor():
    rec = m.ScreenRecorder((10, 20, 10 + 641, 20 + 401), fps=30, out_dir="/tmp", cursor_fn=lambda: (60, 70, True))
    assert (rec.mon["width"], rec.mon["height"]) == (640, 400)          # H.264 требует чётные размеры
    w, h = 100, 80
    buf = bytearray(b"\xff\xff\xff\xff" * w * h)                          # белый кадр BGRA
    rec.mon = {"left": 0, "top": 0, "width": w, "height": h}
    rec._draw_cursor(buf, w, h)
    im = Image.frombytes("RGBA", (w, h), bytes(buf), "raw", "BGRA").convert("RGB")
    assert sum(im.getpixel((62, 75))) < 100                              # чёрный указатель
    r, g, b = im.getpixel((48, 70))
    assert r > 200 and b < 200                                           # жёлтый кружок щелчка
    assert im.getpixel((5, 5)) == (255, 255, 255)                        # остальной кадр не тронут


@pytest.mark.skipif(not m.ffmpeg_exe() or not os.environ.get("DISPLAY") and sys.platform != "win32",
                    reason="нужны ffmpeg и экран")
@pytest.mark.parametrize("fmt", ["mp4", "gif"])
def test_record_file(tmp_path, fmt):
    import time
    rec = m.ScreenRecorder((0, 0, 160, 120), fps=15, fmt=fmt, out_dir=str(tmp_path), cursor_fn=lambda: None)
    rec.start(); time.sleep(0.8); rec.paused = True; time.sleep(0.4); rec.paused = False; time.sleep(0.4)
    path = rec.stop()
    assert path.endswith("." + fmt) and os.path.getsize(path) > 100
    assert 1.0 <= rec.duration <= 1.6                                    # пауза в запись не попала
    assert not os.path.exists(rec.tmp)


@pytest.mark.skipif(not m.ffmpeg_exe() or not os.environ.get("DISPLAY") and sys.platform != "win32",
                    reason="нужны ffmpeg и экран")
def test_record_cancel(tmp_path):
    import time
    rec = m.ScreenRecorder((0, 0, 64, 64), out_dir=str(tmp_path)); rec.start(); time.sleep(0.3)
    assert rec.stop(cancel=True) is None and os.listdir(tmp_path) == [] and not os.path.exists(rec.tmp)


# ---------- значки панели редактора ----------
@pytest.mark.parametrize("name", ["arrow", "line", "rect", "highlight", "pixelate", "blur", "blackout", "text", "step",
                                  "undo", "redo", "copy", "save", "save_as", "pin", "rec", "select", "ocr"])
def test_toolbar_icons_drawn(name):
    im = m.draw_icon(name, "#1f4fd1", 20)
    assert im.size == (20, 20)
    alpha = im.getchannel("A")
    assert alpha.getextrema()[1] > 200                                   # значок не пустой
    assert len(set(alpha.getdata() if not hasattr(alpha, "get_flattened_data") else alpha.get_flattened_data())) > 3


# ---------- несколько мониторов ----------
@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_overlay_per_monitor(monkeypatch):
    """На каждый монитор — своё окно затемнения со своим снимком; координаты второго монитора — глобальные."""
    A = {"left": 0, "top": 0, "width": 800, "height": 600}
    B = {"left": 800, "top": 0, "width": 640, "height": 480}
    class Fake(m._MSS):
        @property
        def monitors(self):
            return [{"left": 0, "top": 0, "width": 1440, "height": 600}, A, B]
    monkeypatch.setattr(m, "_MSS", Fake)
    app = m.App()
    try:
        started = {}
        app.rec_start = lambda box, fmt, layout="column": started.update(box=box)
        app.rec_select(); app.root.update()
        ovs, sel, finish = app._rec_overlay
        assert [o.img.size for o in ovs] == [(800, 600), (640, 480)]
        assert ovs[1].win.geometry().endswith("+800+0")
        cv = ovs[1].cv
        cv.event_generate("<ButtonPress-1>", x=40, y=50)
        cv.event_generate("<B1-Motion>", x=440, y=350, state=256)
        cv.event_generate("<ButtonRelease-1>", x=440, y=350, state=256)
        app.root.update()
        import time
        finish("mp4"); end = time.time() + 5                    # ждём сам результат, а не фиксированные 0,4 с
        while not started and time.time() < end: app.root.update(); time.sleep(0.02)
        assert started["box"] == (840, 50, 1240, 350)
    finally:
        app.root.destroy()


# ---------- редактор: вставка текста в подпись, Enter — копировать ----------
@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_editor_text_paste_and_enter_copies(monkeypatch):
    app = m.App(); r = app.root
    try:
        ed = m.ShotEditor(app, Image.new("RGB", (400, 200), "white"), origin=(0, 0)); r.update()
        r.clipboard_clear(); r.clipboard_append("строка 1\nстрока 2")
        ed.set_tool("text"); ed.cv.event_generate("<ButtonPress-1>", x=50, y=50)
        ed.cv.event_generate("<ButtonRelease-1>", x=50, y=50); r.update()
        ent = ed.text_edit["widget"]
        ent.focus_force(); r.update()
        # только код клавиши: при русской раскладке буквы v на клавиатуре нет
        ent.event_generate("<Control-KeyPress>", state=4, **({"keycode": 86} if m.IS_WIN else {"keysym": "v", "keycode": 55})); r.update()
        assert ent.get("1.0", "end-1c") == "строка 1\nстрока 2"              # многострочная подпись
        ent.event_generate("<Return>"); r.update()
        assert ed.marks[-1]["text"] == "строка 1\nстрока 2"
        copied = []
        monkeypatch.setattr(m, "copy_image", lambda im: copied.append(im.size) or True)
        ed.win.focus_force(); r.update()
        ed.win.event_generate("<KeyPress>", keysym="Return"); r.update()
        assert copied == [(400, 200)] and ed not in app.editors
    finally:
        r.destroy()


# ---------- пометки прямо на выделении ----------
@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_inline_marks_on_selection(monkeypatch):
    app = m.App(); r = app.root
    try:
        copied = []
        monkeypatch.setattr(m, "copy_image", lambda im: copied.append(im) or True)
        app.shot_select(); r.update()
        ovs, sel, finish = app._shot_overlay
        cv = ovs[0].cv
        def drag(a, b):
            cv.event_generate("<ButtonPress-1>", x=a[0], y=a[1])
            cv.event_generate("<B1-Motion>", x=b[0], y=b[1], state=256)
            cv.event_generate("<ButtonRelease-1>", x=b[0], y=b[1], state=256); r.update()
        drag((100, 100), (500, 400))
        ed = sel["ed"]
        assert ed is not None and ed.tool is None and ed.panel_id
        ed.set_tool("blackout"); drag((150, 150), (300, 250))       # рисуем на выделении
        drag((700, 700), (800, 800))                                # мимо рамки с инструментом — ничего
        assert sel["box"] == (100, 100, 500, 400) and len(ed.marks) == 1
        ed.undo(); assert ed.marks == []; ed.do_redo()
        ovs[0].win.event_generate("<KeyPress>", keysym="Return"); r.update()
        r.after(200, r.quit); r.mainloop()
        im = copied[0]
        assert im.size == (400, 300) and im.getpixel((100, 100)) == (0, 0, 0)   # закрашено в скопированной картинке
        # клик без выделения — весь экран, панели внутри экрана
        app.shot_select(); r.update()
        ovs, sel, finish = app._shot_overlay
        cv = ovs[0].cv
        cv.event_generate("<ButtonPress-1>", x=50, y=50); cv.event_generate("<ButtonRelease-1>", x=50, y=50); r.update()
        H = ovs[0].mon["height"]
        x, y = cv.coords(sel["ed"].panel_id)
        assert sel["box"][2:] == (ovs[0].mon["width"], H) and 0 <= y < H - 100
        finish("cancel")
    finally:
        r.destroy()


# ---------- папки по месяцам и дням ----------
def test_dated_folders(monkeypatch, tmp_path):
    import datetime
    d = datetime.datetime(2026, 11, 1, 14, 30)
    monkeypatch.setattr(m, "DATED_FOLDERS", True)
    assert m.dated_dir("/x", d) == os.path.join("/x", "2026-11 Ноябрь", "2026-11-01")
    assert m.dated_dir("/x", datetime.datetime(2027, 1, 9)) == os.path.join("/x", "2027-01 Январь", "2027-01-09")
    monkeypatch.setattr(m, "SHOT_DIR", str(tmp_path))
    p = m.save_shot(Image.new("RGB", (10, 10)))
    today = datetime.datetime.now()
    assert os.path.dirname(p) == m.dated_dir(str(tmp_path), today) and os.path.exists(p)
    monkeypatch.setattr(m, "DATED_FOLDERS", False)
    assert m.dated_dir("/x", d) == "/x"
    assert os.path.dirname(m.save_shot(Image.new("RGB", (10, 10)))) == str(tmp_path)


# ---------- несколько областей в одном кадре, изменение рамки ----------
def test_layout_and_compose_regions():
    pos, size = m.layout_regions([(100, 50), (60, 80)], "column", gap=8)
    assert pos == [(0, 0), (0, 58)] and size == (100, 138)
    pos, size = m.layout_regions([(100, 50), (60, 80)], "row", gap=8)
    assert pos == [(0, 0), (108, 0)] and size == (168, 80)
    out = m.compose_regions([Image.new("RGB", (100, 50), "red"), Image.new("RGB", (60, 80), "blue")], "row")
    assert out.size == (168, 80) and out.getpixel((10, 10)) == (255, 0, 0) and out.getpixel((120, 70)) == (0, 0, 255)
    assert out.getpixel((104, 10)) == (255, 255, 255)                     # промежуток между областями
    oval = m.shaped_crop(Image.new("RGB", (100, 50), "red"), (0, 0, 100, 50), "ellipse")
    out = m.compose_regions([oval, Image.new("RGB", (60, 80), "blue")], "row")
    assert out.getpixel((1, 1)) == out.getpixel((104, 10)) == (0, 0, 0)    # рядом с овалом промежуток тоже чёрный


def test_region_handles():
    r = m.Region(None, (100, 100, 300, 200))
    assert r.handle_at(100, 100) == "nw" and r.handle_at(300, 200) == "se" and r.handle_at(200, 101) == "n"
    assert r.handle_at(299, 150) == "e" and r.handle_at(200, 150) is None and r.handle_at(50, 50) is None


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_multi_region_resize_and_copy(monkeypatch):
    app = m.App(); r = app.root
    try:
        copied = []
        monkeypatch.setattr(m, "copy_image", lambda im: copied.append(im) or True)
        app.shot_select(); r.update()
        ovs, sel, finish = app._shot_overlay
        cv = ovs[0].cv
        def drag(a, b, st=0):
            cv.event_generate("<ButtonPress-1>", x=a[0], y=a[1], state=st)
            cv.event_generate("<B1-Motion>", x=b[0], y=b[1], state=256 | st)
            cv.event_generate("<ButtonRelease-1>", x=b[0], y=b[1], state=256 | st); r.update()
        drag((100, 100), (300, 200))
        drag((400, 300), (500, 360), st=1)                                # Shift — вторая область
        assert [g.box for g in sel["regions"]] == [(100, 100, 300, 200), (400, 300, 500, 360)]
        drag((500, 360), (560, 400))                                       # угол второй — растянуть
        assert sel["regions"][1].box == (400, 300, 560, 400)
        drag((150, 150), (170, 160))                                       # изнутри первой — передвинуть
        assert sel["regions"][0].box == (120, 110, 320, 210)
        app.multi_layout = sel["layout"] = "column"
        finish("copy"); r.after(200, r.quit); r.mainloop()
        assert copied[0].size == (200, 100 + 8 + 100)                      # столбиком: 200×100 и 160×100
    finally:
        r.destroy()


@pytest.mark.skipif(not m.ffmpeg_exe() or not os.environ.get("DISPLAY") and sys.platform != "win32",
                    reason="нужны ffmpeg и экран")
def test_record_two_regions(tmp_path):
    import time
    rec = m.ScreenRecorder([(0, 0, 101, 81), (200, 200, 261, 241)], fps=15, out_dir=str(tmp_path),
                           cursor_fn=lambda: None, layout="row")
    assert (rec.W, rec.H) == (170, 82)                                    # 101 + 8 + 61 = 170, высота 81 → чётная
    rec.start(); time.sleep(0.6)
    path = rec.stop()
    assert path.endswith(".mp4") and os.path.getsize(path) > 100


# ---------- оформление подписей ----------
def _ink(im, box):
    return sum(1 for p in _px(im.crop(box)) if sum(p) < 600)

def test_text_styles_render():
    base = Image.new("RGB", (500, 120), "white")
    mk = {"tool": "text", "p1": (10, 10), "p2": (10, 10), "text": "Пример текста", "color": "#000000", "size": 2}
    old = m.render_marks(base, [mk])                                       # старые подписи — прежний вид
    assert _ink(old, (0, 0, 500, 120)) > 200
    plain = m.render_marks(base, [{**mk, "fs": 30, "bold": False, "outline": False}])
    bold = m.render_marks(base, [{**mk, "fs": 30, "bold": True, "outline": False}])
    assert _ink(bold, (0, 0, 500, 120)) > _ink(plain, (0, 0, 500, 120))     # жирный — толще
    under = m.render_marks(base, [{**mk, "fs": 30, "bold": False, "outline": False, "underline": True}])
    assert _ink(under, (0, 0, 500, 120)) > _ink(plain, (0, 0, 500, 120))    # подчёркивание добавило линию
    two = {**mk, "text": "строка 1\nстрока 2", "fs": 30}
    l, t, r, b = m.mark_bbox(two)
    assert b - t > 60                                                      # две строки — вдвое выше
    plate = m.render_marks(base, [{**mk, "fs": 30, "bg": "fill", "color": "#1e88e5"}])
    assert plate.getpixel((8, 12))[2] > 200 and plate.getpixel((8, 12))[0] < 100   # плашка цвета текста


def test_text_fonts_and_sizes():
    for key, *_ in m.TEXT_FONTS:
        f = m.text_font(key, 24, bold=True, italic=True)
        assert f.getbbox("Аб")[2] > 0
    mono = m.text_font("consolas", 30)
    assert abs(mono.getlength("iiii") - mono.getlength("WWWW")) < 1        # моноширинный


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_text_color_and_style_apply_while_typing():
    app = m.App(); r = app.root
    try:
        ed = m.ShotEditor(app, Image.new("RGB", (600, 300), "white"), origin=(0, 0)); r.update()
        ed.set_tool("text")
        ed.cv.event_generate("<ButtonPress-1>", x=40, y=40); ed.cv.event_generate("<ButtonRelease-1>", x=40, y=40); r.update()
        t = ed.text_edit["widget"]; t.insert("end", "Подпись")
        ed.set_color("#1e88e5"); ed.set_text_style(font="times", fs=40, italic=True)   # во время набора
        assert t.cget("fg") == "#1e88e5"
        t.event_generate("<Return>"); r.update()
        mk = ed.marks[-1]
        assert (mk["text"], mk["color"], mk["font"], mk["fs"], mk["italic"]) == ("Подпись", "#1e88e5", "times", 40, True)
        # щелчок «Текстом» по подписи — правка
        x, y = int(mk["p1"][0] * ed.scale) + 10, int(mk["p1"][1] * ed.scale) + 10
        ed.cv.event_generate("<ButtonPress-1>", x=x, y=y); ed.cv.event_generate("<ButtonRelease-1>", x=x, y=y); r.update()
        assert ed.text_edit and ed.text_edit["mk"] is mk
        ed.set_color("#000000"); ed.commit_text()
        assert mk["color"] == "#000000" and len(ed.marks) == 1
        ed.undo(); assert mk["color"] == "#1e88e5"
    finally:
        r.destroy()


# ---------- слои и подпись-рамка ----------
def test_text_box_wraps_and_grows():
    mk = {"tool": "text", "p1": (10, 10), "p2": (10, 10), "text": "Так называется по умолчанию служба",
          "color": "#43a047", "size": 2, "fs": 20, "bg": "fill", "w": 150, "h": 30}
    st, f, lines, asc, lh, sw, box = m.text_layout(mk)
    assert len(lines) >= 3 and all(w <= 150 for *_, w in lines)          # перенос по ширине рамки
    assert box[0] == 10 and box[2] == 160 and box[3] - box[1] > 30       # рамка не уже заданной и растёт вниз
    wide = m.text_layout({**mk, "w": 600})
    assert len(wide[2]) == 1                                               # шире — в одну строку
    tall = m.text_layout({**mk, "w": 600, "h": 200})[-1]
    assert tall[3] - tall[1] == 200                                        # высоту тоже можно задать


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_layers_order_menu_and_resize():
    app = m.App(); r = app.root
    try:
        ed = m.ShotEditor(app, Image.new("RGB", (600, 300), "white"), origin=(0, 0)); r.update()
        cv, k = ed.cv, ed.scale
        def drag(a, b):
            cv.event_generate("<ButtonPress-1>", x=int(a[0] * k), y=int(a[1] * k))
            cv.event_generate("<B1-Motion>", x=int(b[0] * k), y=int(b[1] * k), state=256)
            cv.event_generate("<ButtonRelease-1>", x=int(b[0] * k), y=int(b[1] * k), state=256); r.update()
        ed.set_tool("text"); drag((50, 50), (250, 90))                        # протянуть — подпись-рамка
        assert ed.text_edit and round(ed.text_edit["w"]) == 200
        ed.text_edit["widget"].insert("end", "Подпись"); ed.commit_text()
        txt = ed.marks[-1]
        ed.set_tool("arrow"); drag((500, 250), (120, 70))                    # стрелка легла поверх подписи
        assert [mk["tool"] for mk in ed.marks] == ["text", "arrow"]
        ed.reorder(txt, "top")
        assert [mk["tool"] for mk in ed.marks] == ["arrow", "text"]
        ed.undo(); assert ed.marks[0] is txt
        ed.do_redo(); assert ed.marks[-1] is txt
        # правый клик по подписи — меню
        ev = type("E", (), {"x": int(60 * k), "y": int(60 * k), "x_root": 100, "y_root": 100})()
        assert ed.mark_menu(ev) and ed.sel_mark is txt
        for w in ed.cv.winfo_children():
            if isinstance(w, m.tk.Menu): w.unpost()
        # ручка в углу выбранной подписи — растянуть
        l, t, rr, b = ed._mark_screen_box(txt)
        cv.event_generate("<ButtonPress-1>", x=int(rr + 2), y=int(b + 2))
        cv.event_generate("<B1-Motion>", x=int(rr + 2 + 100 * k), y=int(b + 2 + 50 * k), state=256)
        cv.event_generate("<ButtonRelease-1>", x=int(rr + 2 + 100 * k), y=int(b + 2 + 50 * k), state=256); r.update()
        assert round(txt["w"]) == 300 and txt["h"] > 40
        ed.undo(); assert round(txt["w"]) == 200                            # растягивание отменяется Ctrl+Z
        # Del удаляет выбранную пометку
        ed.sel_mark = txt
        ed.layer_key(type("E", (), {"keycode": 46, "keysym": "Delete", "state": 0})())
        assert txt not in ed.marks
    finally:
        r.destroy()


# ---------- инструмент «Выбрать», свои пометки, быстрые щелчки ----------
@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_select_tool_and_own_kind_grab():
    app = m.App(); r = app.root
    try:
        ed = m.ShotEditor(app, Image.new("RGB", (600, 300), "white"), origin=(0, 0)); r.update()
        cv, k = ed.cv, ed.scale
        t0 = [1000]
        def click(x, y):
            t0[0] += 2000                                   # щелчки не подряд — не двойной
            cv.event_generate("<ButtonPress-1>", x=int(x * k), y=int(y * k), when="now")
            cv.event_generate("<ButtonRelease-1>", x=int(x * k), y=int(y * k)); r.update()
        def drag(a, b):
            cv.event_generate("<ButtonPress-1>", x=int(a[0] * k), y=int(a[1] * k))
            cv.event_generate("<B1-Motion>", x=int(b[0] * k), y=int(b[1] * k), state=256)
            cv.event_generate("<ButtonRelease-1>", x=int(b[0] * k), y=int(b[1] * k), state=256); r.update()
        assert ed.TOOLS[0][0] == "select"
        ed.set_tool("arrow"); drag((500, 250), (100, 50))
        arrow = ed.marks[0]
        m._last_click["t"] = 0
        ed.set_tool("text"); click(300, 150)                  # «Текст» на древке стрелки — новая подпись, не стрелка
        assert ed.text_edit and arrow["p1"] == (500, 250)
        ed.text_edit["widget"].insert("end", "ывф"); ed.commit_text()
        txt = ed.marks[-1]
        ed.sel_mark = None; m._last_click["t"] = 0
        l, t, rr, b = ed._mark_screen_box(txt)
        cx, cy = (l + rr) / 2 / k, (t + b) / 2 / k
        click(cx, cy); assert ed.sel_mark is txt and not ed.text_edit   # 1-й щелчок — выбрать
        m._last_click["t"] = 0
        click(cx, cy); assert ed.text_edit                              # 2-й — править
        ed.commit_text()
        ed.set_tool("select"); m._last_click["t"] = 0
        click(260, 130)                                        # «Выбрать» — любую пометку (стрелку)
        assert ed.sel_mark is arrow
    finally:
        r.destroy()


def test_double_click_detection():
    E = lambda x, y, t: type("E", (), {"x": x, "y": y, "time": t})()
    m._last_click.update(t=0, x=-99, y=-99)
    assert not m.is_double_click(E(10, 10, 5000))
    assert m.is_double_click(E(12, 11, 5300))                 # быстро и рядом — двойной
    assert not m.is_double_click(E(12, 11, 5400))             # третий щелчок — снова одинарный
    assert not m.is_double_click(E(200, 11, 5500))            # далеко — одинарный (номера подряд не теряются)


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_clicked_mark_comes_to_top():
    app = m.App(); r = app.root
    try:
        ed = m.ShotEditor(app, Image.new("RGB", (600, 300), "white"), origin=(0, 0)); r.update()
        cv, k = ed.cv, ed.scale
        def drag(a, b):
            m._last_click["t"] = 0
            cv.event_generate("<ButtonPress-1>", x=int(a[0] * k), y=int(a[1] * k))
            cv.event_generate("<B1-Motion>", x=int(b[0] * k), y=int(b[1] * k), state=256)
            cv.event_generate("<ButtonRelease-1>", x=int(b[0] * k), y=int(b[1] * k), state=256); r.update()
        ed.set_tool("text"); drag((100, 100), (100, 100))
        ed.text_edit["widget"].insert("end", "Подпись"); ed.commit_text()
        txt = ed.marks[-1]
        ed.set_tool("arrow"); drag((500, 250), (110, 110))                  # стрелка легла поверх подписи
        assert ed.marks[-1]["tool"] == "arrow"
        ed.set_tool("select")
        l, t, rr, b = ed._mark_screen_box(txt)
        cx, cy = (rr - 6) / k, (t + b) / 2 / k
        drag((cx, cy), (cx, cy))                                             # щелчок по подписи (мимо стрелки)
        assert ed.marks[-1] is txt                                           # последняя выбранная — поверх
        ed.undo(); assert ed.marks[-1]["tool"] == "arrow"                    # Ctrl+Z возвращает порядок
    finally:
        r.destroy()


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_shift_adds_region_after_drawing():
    app = m.App(); r = app.root
    try:
        app.shot_select(); r.update()
        ovs, sel, finish = app._shot_overlay
        cv = ovs[0].cv
        def drag(a, b, st=0):
            m._last_click["t"] = 0
            cv.event_generate("<ButtonPress-1>", x=a[0], y=a[1], state=st)
            cv.event_generate("<B1-Motion>", x=b[0], y=b[1], state=256 | st)
            cv.event_generate("<ButtonRelease-1>", x=b[0], y=b[1], state=256 | st); r.update()
        drag((100, 100), (400, 300))
        sel["ed"].set_tool("arrow"); drag((350, 250), (150, 150))           # пометка на первой области
        drag((500, 400), (700, 550), st=1)                                    # Shift — ещё область, инструмент выбран
        assert len(sel["regions"]) == 2 and len(sel["regions"][0].ed.marks) == 1
        assert sel["regions"][1].ed.tool == "arrow"                          # инструмент переходит на новую область
        drag((520, 420), (650, 500))                                          # и сразу рисуем на ней
        assert len(sel["regions"][1].ed.marks) == 1
        finish("cancel")
    finally:
        r.destroy()


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_panel_follows_region_being_drawn():
    app = m.App(); r = app.root
    try:
        app.shot_select(); r.update()
        ovs, sel, finish = app._shot_overlay
        cv = ovs[0].cv
        def drag(a, b, st=0):
            m._last_click["t"] = 0
            cv.event_generate("<ButtonPress-1>", x=a[0], y=a[1], state=st)
            cv.event_generate("<B1-Motion>", x=b[0], y=b[1], state=256 | st)
            cv.event_generate("<ButtonRelease-1>", x=b[0], y=b[1], state=256 | st); r.update()
        visible = lambda: [g for g in sel["regions"] if cv.itemcget(g.ed.panel_id, "state") != "hidden"]
        drag((100, 100), (400, 300)); sel["ed"].set_tool("arrow"); drag((350, 250), (150, 150))
        drag((500, 400), (800, 600), st=1)
        r1, r2 = sel["regions"]
        assert visible() == [r2]
        drag((120, 120), (300, 200))                                         # рисуем снова на первой
        assert visible() == [r1] and len(r1.ed.marks) == 2                    # панель перешла к первой
        r1.ed.set_tool("rect"); drag((130, 210), (380, 280))                  # инструмент с видимой панели — на первой
        assert [mk["tool"] for mk in r1.ed.marks] == ["arrow", "arrow", "rect"] and r2.ed.marks == []
        finish("cancel")
    finally:
        r.destroy()


# ---------- изогнутый код: восстановление сетки ----------
def test_bent_datamatrix_grid_recovery():
    """Синтетический код на «мятой упаковке»: обычное распознавание не видит, восстановление сетки читает."""
    import zxingcpp
    im = Image.open(os.path.join(DATA, "bent-dm.png"))
    plain = [b for b in zxingcpp.read_barcodes(im, formats=zxingcpp.BarcodeFormat.DataMatrix, try_rotate=True,
                                               try_invert=True) if b.valid]
    assert not plain
    for rot in (0, 90, 180, 270):
        codes, k, dotted = m.decode(im.rotate(rot, expand=True))
        assert codes and codes[0].text == "0104600000000017215ABCdefGH12ij93Zx9Q"
        assert getattr(codes[0], "recovered", False)
        p = codes[0].position
        xs = [q.x for q in (p.top_left, p.top_right, p.bottom_right, p.bottom_left)]
        assert max(xs) - min(xs) > 150                                       # обводка — вокруг всего кода


def test_polyfit_and_otsu():
    f = m._polyfit([0, 1, 2, 3, 4], [1, 3, 5, 7, 9], 1)
    assert abs(f(10) - 21) < 1e-6
    g = Image.new("L", (100, 10), 30); g.paste(220, (50, 0, 100, 10))
    assert 30 <= m._otsu_level(g) < 220


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_draw_on_first_region_when_tool_chosen_on_second():
    """Как на записи: 1-я область без инструмента, Shift — 2-я, инструмент выбран на панели 2-й, стрелки на 2-й,
    затем рисуем на 1-й — должно получиться."""
    app = m.App(); r = app.root
    try:
        app.shot_select(); r.update()
        ovs, sel, finish = app._shot_overlay
        cv = ovs[0].cv
        def drag(a, b, st=0):
            m._last_click["t"] = 0
            cv.event_generate("<ButtonPress-1>", x=a[0], y=a[1], state=st)
            cv.event_generate("<B1-Motion>", x=b[0], y=b[1], state=256 | st)
            cv.event_generate("<ButtonRelease-1>", x=b[0], y=b[1], state=256 | st); r.update()
        drag((50, 50), (400, 400))
        drag((600, 50), (900, 400), st=1)
        r1, r2 = sel["regions"]
        assert r1.ed.tool is None
        sel["active"].ed.set_tool("arrow"); drag((850, 100), (650, 300)); drag((850, 350), (650, 200))
        assert len(r2.ed.marks) == 2
        drag((350, 100), (100, 300))                                         # стрелка на 1-й
        assert len(r1.ed.marks) == 1 and r1.ed.marks[0]["tool"] == "arrow"
        assert cv.itemcget(r1.ed.panel_id, "state") != "hidden"
        sel["active"].ed.set_tool("rect"); drag((620, 60), (700, 120))          # рамка — уже на 2-й
        assert r2.ed.marks[-1]["tool"] == "rect"
        finish("cancel")
    finally:
        r.destroy()


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_editor_window_layout_toggle():
    app = m.App(); r = app.root
    try:
        a, b = Image.new("RGB", (300, 100), "red"), Image.new("RGB", (200, 150), "blue")
        img = m.compose_regions([a, b], "column")
        mk = {"tool": "arrow", "p1": (180, 200), "p2": (20, 120), "color": "#000000", "size": 2}   # на 2-й области
        ed = m.ShotEditor(app, img, origin=(0, 0), marks=[mk], parts=[a, b], layout="column"); r.update()
        assert set(ed.layout_btns) == {"column", "row"} and ed.img.size == (300, 258)
        arrow = ed.marks[0]
        ed.set_layout("row"); r.update()
        assert ed.img.size == (508, 150)
        assert arrow["p1"] == (180 + 308, 200 - 108) and arrow["p2"] == (20 + 308, 120 - 108)   # уехала со 2-й областью
        assert ed.img.getpixel((400, 10)) == (0, 0, 255)
        ed.undo(); assert ed.layout == "column" and arrow["p1"] == (180, 200) and ed.img.size == (300, 258)
        ed.do_redo(); assert ed.layout == "row" and arrow["p1"] == (488, 92)
    finally:
        r.destroy()


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_ocr_tool_in_editor_and_on_selection():
    app = m.App(); r = app.root
    try:
        sent = []
        app.ocr = lambda im, src: sent.append((im.size, src))
        img = Image.new("RGB", (600, 300), "white")
        ed = m.ShotEditor(app, img, origin=(0, 0)); r.update()
        cv, k = ed.cv, ed.scale
        def drag(c, a, b):
            m._last_click["t"] = 0
            c.event_generate("<ButtonPress-1>", x=int(a[0]), y=int(a[1]))
            c.event_generate("<B1-Motion>", x=int(b[0]), y=int(b[1]), state=256)
            c.event_generate("<ButtonRelease-1>", x=int(b[0]), y=int(b[1]), state=256); r.update()
        assert any(t[0] == "ocr" for t in ed.TOOLS)
        ed.set_tool("ocr"); drag(cv, (100 * k, 50 * k), (300 * k, 100 * k))
        assert sent[-1] == ((212, 62), "редактор скриншота") and ed.marks == []     # кусок с полем 6 px, пометок нет
        drag(cv, (10 * k, 10 * k), (10 * k, 10 * k))
        assert sent[-1][0] == (600, 300)                                           # щелчок — весь скриншот
        # прямо на выделении
        app.shot_select(); r.update()
        ovs, sel, finish = app._shot_overlay
        c2 = ovs[0].cv
        drag(c2, (100, 100), (500, 400))
        sel["ed"].set_tool("ocr"); drag(c2, (150, 150), (350, 200))
        assert sent[-1] == ((212, 62), "редактор скриншота")
        finish("cancel")
    finally:
        r.destroy()


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_area_marks_resize_and_move():
    app = m.App(); r = app.root
    try:
        ed = m.ShotEditor(app, Image.new("RGB", (800, 400), "white"), origin=(0, 0)); r.update()
        cv, k = ed.cv, ed.scale
        def drag(a, b, st=0):
            m._last_click["t"] = 0
            cv.event_generate("<ButtonPress-1>", x=int(a[0] * k), y=int(a[1] * k), state=st)
            cv.event_generate("<B1-Motion>", x=int(b[0] * k), y=int(b[1] * k), state=256 | st)
            cv.event_generate("<ButtonRelease-1>", x=int(b[0] * k), y=int(b[1] * k), state=256 | st); r.update()
        ed.set_tool("blur"); drag((100, 100), (300, 200))
        bl = ed.marks[-1]
        assert ed.sel_mark is bl                                             # только что нарисованное — выбрано
        drag((301, 201), (400, 260))                                         # угол — растянуть
        assert bl["p1"] == (100, 100) and abs(bl["p2"][0] - 399) <= 2 and abs(bl["p2"][1] - 259) <= 2
        drag((99, 180), (50, 180))                                           # левая ручка — шире
        assert abs(bl["p1"][0] - 50) <= 2 and abs(bl["p2"][0] - 399) <= 2
        ed.set_tool("select"); drag((250, 150), (270, 170))                  # «Выбрать» изнутри — передвинуть
        assert abs(bl["p1"][0] - 70) <= 2 and abs(bl["p1"][1] - 120) <= 2
        ed.undo(); assert abs(bl["p1"][0] - 50) <= 2                         # отмена переноса
        ed.undo(); assert bl["p1"] == (100, 100)                              # и растягивания
    finally:
        r.destroy()


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_click_makes_any_mark_active():
    app = m.App(); r = app.root
    try:
        ed = m.ShotEditor(app, Image.new("RGB", (800, 400), "white"), origin=(0, 0)); r.update()
        cv, k = ed.cv, ed.scale
        def drag(a, b):
            m._last_click["t"] = 0
            cv.event_generate("<ButtonPress-1>", x=int(a[0] * k), y=int(a[1] * k))
            cv.event_generate("<B1-Motion>", x=int(b[0] * k), y=int(b[1] * k), state=256)
            cv.event_generate("<ButtonRelease-1>", x=int(b[0] * k), y=int(b[1] * k), state=256); r.update()
        ed.set_tool("blur"); drag((100, 100), (300, 200)); bl = ed.marks[-1]
        ed.set_tool("arrow"); drag((600, 300), (450, 150))
        assert ed.sel_mark is ed.marks[-1] and ed.marks[-1]["tool"] == "arrow"
        drag((200, 150), (200, 150))                                          # щелчок «Стрелкой» по размытию
        assert ed.sel_mark is bl and len(ed.marks) == 2                       # активно, новой стрелки нет
        drag((301, 201), (380, 260))                                          # ручка — растянуть
        assert abs(bl["p2"][0] - 379) <= 2 and abs(bl["p2"][1] - 259) <= 2
        drag((200, 150), (260, 190))                                          # изнутри «Стрелкой» — новая стрелка,
        assert len(ed.marks) == 3 and ed.marks[-1]["tool"] == "arrow"         # размытие на месте
        assert bl["p1"] == (100, 100)
        ed.set_tool("select"); ed.sel_mark = bl
        drag((330, 230), (360, 250))                                          # «Выбрать» изнутри — передвинуть
        assert abs(bl["p1"][0] - 130) <= 2 and abs(bl["p1"][1] - 120) <= 2
        drag((780, 380), (780, 380))                                          # щелчок по пустому — выбор снят
        assert ed.sel_mark is None
    finally:
        r.destroy()



@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_arrow_selected_with_end_dots():
    app = m.App(); r = app.root
    try:
        ed = m.ShotEditor(app, Image.new("RGB", (800, 400), "gray"), origin=(0, 0)); r.update()
        cv, k = ed.cv, ed.scale
        def drag(a, b):
            m._last_click["t"] = 0
            cv.event_generate("<ButtonPress-1>", x=int(a[0] * k), y=int(a[1] * k))
            cv.event_generate("<B1-Motion>", x=int(b[0] * k), y=int(b[1] * k), state=256)
            cv.event_generate("<ButtonRelease-1>", x=int(b[0] * k), y=int(b[1] * k), state=256); r.update()
        ed.set_tool("blur"); drag((200, 50), (500, 350))
        ed.set_tool("arrow"); drag((250, 100), (400, 250))                   # стрелка внутри свежего размытия
        ar = ed.marks[-1]
        assert ar["tool"] == "arrow" and ed.sel_mark is ar
        items = cv.find_withtag("msel")
        assert items and all(cv.type(i) == "oval" for i in items)            # точки, без рамки
        drag((400, 250), (450, 330))                                          # остриё — повернуть, удлинить
        assert ar["p1"] == (250, 100) and abs(ar["p2"][0] - 450) <= 1 and abs(ar["p2"][1] - 330) <= 1
        drag((350, 215), (300, 215))                                          # середина — перенести целиком
        assert abs(ar["p1"][0] - 200) <= 1 and abs(ar["p2"][0] - 400) <= 1
    finally:
        r.destroy()


def test_ocr_merge_prefers_line_with_letters_not_lost():
    """Таблица с цветными строками (реальные прогоны из ocr_debug.txt): Windows на ×1 и в сером «съел» буквы р
    («олд создан», «игге каме ы»), полный вариант был только в цвете ×2 — его и надо брать.
    Строку таблицы, разрезанную на два куска на одной высоте, — собрать в одну."""
    def l(y0, y1, x0, t):
        return (y0, y1, x0, t, [])
    c1 = [l(0, 14, 30, "Результат / данные"), l(20, 34, 30, "Решение ПЛК: МОК — отбраковать"),
          l(40, 54, 30, "Начат сдув: решений в импульсе:"), l(60, 74, 30, "олд создан по датчи , счётчик"),
          l(60, 74, 330, "103138211; асчетная отметка отб аковки 103139111"),
          l(80, 94, 30, "Выдан игге каме ы; сиеиик")]
    s1 = [l(0, 14, 30, "Результат / аанные"), l(40, 54, 30, "Начат сдув: решений в импульсе:"),
          l(60, 74, 30, "лд создан по датчи , счётчик"), l(80, 94, 30, "Выдан игге каме ы; сиёТиик"),
          l(100, 114, 30, "отменен: аковка об ботана либо")]
    c2 = [l(0, 14, 30, "Результат / данные"), l(20, 34, 30, "Решение ПЛК: NOk — отбраковать"),
          l(40, 54, 30, "Начат сдув; решений в импульсе: 1"), l(60, 74, 30, "Холдер создан по датчи , счётчик"),
          l(60, 74, 330, "103138211; расчётная отметка отбраковки 103139111"),
          l(80, 94, 30, "Выдан триггер камеры; счётчик"), l(80, 94, 280, "103138211"),
          l(100, 114, 30, "бор отменен: аковка обработана либо потерян порядок сканеров; проверьте код ошибки точки")]
    s2 = [l(0, 14, 30, "Результат / данные"), l(0, 14, 590, "У"), l(20, 34, 30, "Решение ПЛК: NOk — отбраковать"),
          l(40, 54, 30, "Начат сдув; решений в импульсе: 1"), l(60, 74, 30, "олд создан по датчи , счетчик"),
          l(60, 74, 330, "103138211; асчетная отметка отбраковки 103139111"),
          l(80, 94, 30, "Выдан триггер камеры; счётчик"), l(80, 94, 280, "103138211"),
          l(100, 114, 30, "60 отменен: аковка об аботана либо поте ян порядок сканеров; п ве ьте код ошибки точки"),
          l(120, 134, 30, "Кадр отброшен: сбор заблокирован до сброса • 0104600000000008215TESTsn00Q6cn93Ab1Q")]
    out = m.merge_ocr_passes([c1, s1, c2, s2], {0, 1, 2, 3})
    assert out[0] == "Результат / данные У"                                   # заголовок и колонка «У» — одна строка
    assert "Холдер создан по датчи , счётчик 103138211; расчётная отметка отбраковки 103139111" in out
    assert any(x.startswith("Выдан триггер камеры; счётчик") for x in out)
    assert any("обработана либо потерян порядок сканеров; проверьте" in x for x in out)
    assert not any("олд создан" in x and "Холдер" not in x for x in out)
    assert len(out) == 7


def test_covers_rule():
    assert m._covers("Холдер создан по датчи , счётчик", "олд создан по датчи , счётчик")
    assert m._covers("Выдан триггер камеры; счётчик", "Выдан игге каме ы; сиёТиик")
    assert not m._covers("Кадр отброшен • ...|", "Кадр отброшен")              # добавлен только мусор
    assert not m._covers("Совсем другая строка текста", "Кадр отброшен")


def test_admin_task_xml():
    import xml.etree.ElementTree as ET
    ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
    x = m.task_xml(r"C:\Prog & Co\DataMatrixScanner.exe", r'"C:\Prog & Co\app\dm_hotkey.py"', True, r"PC\Maxim")
    root = ET.fromstring(x.split("\n", 1)[1])
    assert root.find("t:Principals/t:Principal/t:RunLevel", ns).text == "HighestAvailable"
    assert root.find("t:Triggers/t:LogonTrigger/t:UserId", ns).text == r"PC\Maxim"
    assert root.find("t:Settings/t:ExecutionTimeLimit", ns).text == "PT0S"
    assert root.find("t:Settings/t:DisallowStartIfOnBatteries", ns).text == "false"
    ex = root.find("t:Actions/t:Exec", ns)
    assert ex.find("t:Command", ns).text == r"C:\Prog & Co\DataMatrixScanner.exe"
    assert ex.find("t:Arguments", ns).text.endswith("--autostart")
    # без автозапуска — задание без триггеров, его запускают по требованию (schtasks /Run)
    root2 = ET.fromstring(m.task_xml("a.exe", '"b.py"', False).split("\n", 1)[1])
    assert root2.find("t:Triggers", ns) is None


def test_take_command_max_age(tmp_path, monkeypatch):
    import os, time
    f = tmp_path / "command.txt"
    monkeypatch.setattr(m, "COMMAND_FILE", str(f))
    f.write_text("show", encoding="utf-8")
    assert m.take_command(max_age=20) == "show" and not f.exists()
    f.write_text("show", encoding="utf-8")
    old = time.time() - 60
    os.utime(f, (old, old))
    assert m.take_command(max_age=20) is None and not f.exists()
    assert "RUN_AS_ADMIN" in m.SETTING_KEYS and m.DEFAULTS["RUN_AS_ADMIN"] is False


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_shot_bar_video_button(monkeypatch):
    app = m.App(); r = app.root
    try:
        started = []
        monkeypatch.setattr(m, "ffmpeg_exe", lambda: "ffmpeg")
        monkeypatch.setattr(app, "rec_start", lambda box, fmt, layout="column": started.append((box, fmt, layout)))
        monkeypatch.setattr(m, "REC_FORMAT", "gif")
        app.shot_select(); r.update()
        ovs, sel, finish = app._shot_overlay
        cv = ovs[0].cv
        cv.event_generate("<ButtonPress-1>", x=100, y=100)
        cv.event_generate("<B1-Motion>", x=500, y=400, state=256)
        cv.event_generate("<ButtonRelease-1>", x=500, y=400, state=256); r.update()
        finish("rec")
        r.after(400, r.quit); r.mainloop()
        mon = ovs[0].mon
        assert started == [((100 + mon["left"], 100 + mon["top"], 500 + mon["left"], 400 + mon["top"]), "gif", "column")]
    finally:
        r.destroy()


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_panels_stay_in_one_place(monkeypatch, tmp_path):
    monkeypatch.setattr(m, "SETTINGS_FILE", str(tmp_path / "s.json")); monkeypatch.setattr(m, "PANEL_POS", [])
    app = m.App(); r = app.root
    try:
        app.shot_select(); r.update()
        ovs, sel, finish = app._shot_overlay; o = ovs[0]; cv = o.cv
        W, H = o.mon["width"], o.mon["height"]
        def drag(a, b, st=0):
            m._last_click["t"] = 0
            cv.event_generate("<ButtonPress-1>", x=a[0], y=a[1], state=st)
            cv.event_generate("<B1-Motion>", x=b[0], y=b[1], state=256 | st)
            cv.event_generate("<ButtonRelease-1>", x=b[0], y=b[1], state=256 | st); r.update()
        where = lambda: (tuple(cv.coords(sel["ed"].panel_id)), tuple(cv.coords(sel["bar"][1])))
        drag((20, H - 300), (200, H - 100)); first = where()
        seen = {first}
        for n, (a, b) in enumerate((((W - 300, H - 300), (W - 50, H - 60)), ((300, H // 2), (700, H // 2 + 90)))):
            drag(a, b, st=1); seen.add(where())
        for tool in ("text", "step", "arrow", "rect"):
            sel["ed"].set_tool(tool); r.update(); drag((320, H // 2 + 10), (500, H // 2 + 60)); seen.add(where())
        assert seen == {first}                                                # ни области, ни инструменты не сдвигают
        g = sel["grip"]
        g.event_generate("<ButtonPress-1>", x=3, y=3, rootx=500, rooty=100)
        g.event_generate("<B1-Motion>", x=3, y=3, rootx=600, rooty=250, state=256)
        g.event_generate("<ButtonRelease-1>", x=3, y=3, rootx=600, rooty=250, state=256); r.update()
        moved = where(); assert moved != first and len(m.PANEL_POS) == 2
        assert moved[1][0] - first[1][0] == 100 and moved[1][1] - first[1][1] == 150
        finish("cancel"); r.update()
        monkeypatch.setattr(m, "PANEL_POS", []); m.load_settings()             # как после перезапуска
        app.shot_select(); r.update(); ovs, sel, finish = app._shot_overlay; cv = ovs[0].cv
        drag((20, H - 300), (200, H - 100))
        assert all(abs(a - b) <= 1 for x, y in zip(where(), moved) for a, b in zip(x, y))
        finish("cancel")
    finally:
        r.destroy()


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_restyle_drawn_marks():
    """Цвет, толщина и шрифт меняются у уже нарисованного — без удаления."""
    app = m.App(); r = app.root
    try:
        ed = m.ShotEditor(app, Image.new("RGB", (600, 300), "white"), origin=(0, 0)); r.update()
        cv, k = ed.cv, ed.scale
        def drag(a, b):
            m._last_click["t"] = 0
            cv.event_generate("<ButtonPress-1>", x=int(a[0] * k), y=int(a[1] * k))
            cv.event_generate("<B1-Motion>", x=int(b[0] * k), y=int(b[1] * k), state=256)
            cv.event_generate("<ButtonRelease-1>", x=int(b[0] * k), y=int(b[1] * k), state=256); r.update()
        blue, green = "#1e88e5", "#43a047"
        for tool in ("arrow", "line", "rect", "highlight", "blackout", "step"):
            while ed.marks: ed.delete_mark(ed.marks[-1])
            ed.size = 2; ed.set_tool(tool); drag((100, 60), (400, 200))
            mk = ed.marks[-1]; was = dict(mk); before = ed.result().tobytes()
            ed.set_color(blue); assert mk["color"] == blue and len(ed.marks) == 1 and ed.swatches[blue].selected
            assert ed.result().tobytes() != before                            # видно на картинке
            if tool in ("arrow", "line", "rect", "step"):
                thick = ed.result().tobytes()
                ed.set_size(1); assert mk["size"] == 1 and ed.size_btns[1].selected and ed.result().tobytes() != thick
                ed.undo(); assert mk["size"] == 2 and mk["color"] == blue
            ed.undo(); assert mk == was
            ed.do_redo(); assert mk["color"] == blue
        while ed.marks: ed.delete_mark(ed.marks[-1])
        ed.set_tool("arrow"); drag((100, 60), (400, 200)); arrow = ed.marks[0]; col = arrow["color"]
        ed.set_tool("rect"); ed.set_color(green); assert arrow["color"] == col   # другой инструмент — старое не трогаем
        drag((50, 220), (300, 290)); assert ed.marks[-1]["color"] == green
        ed.set_tool("select"); drag((250, 130), (250, 130)); assert ed.sel_mark is arrow
        assert ed.swatches[col].selected                                      # панель показывает выбранное
        ed.set_color(blue); ed.set_size(3); assert (arrow["color"], arrow["size"]) == (blue, 3)
        ed.set_tool("text"); drag((420, 40), (420, 40)); ed.text_edit["widget"].insert("end", "Подпись"); ed.commit_text()
        txt = ed.marks[-1]; fs = txt["fs"]
        ed.set_color(green); ed.set_text_style(bold=not txt["bold"]); b = txt["bold"]
        ed.text_size_step(1); ed.text_size_step(1)
        assert txt["color"] == green and txt["fs"] > fs and txt["text"] == "Подпись"
        ed.undo(); assert txt["fs"] == fs and txt["bold"] == b                 # два щелчка размера — одна отмена
        ed.undo(); assert txt["bold"] != b
    finally:
        r.destroy()


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_restyle_on_selection_keeps_panel(monkeypatch):
    monkeypatch.setattr(m, "PANEL_POS", [])
    app = m.App(); r = app.root
    try:
        app.shot_select(); r.update(); ovs, sel, finish = app._shot_overlay; cv = ovs[0].cv
        def drag(a, b):
            m._last_click["t"] = 0
            cv.event_generate("<ButtonPress-1>", x=a[0], y=a[1]); cv.event_generate("<B1-Motion>", x=b[0], y=b[1], state=256)
            cv.event_generate("<ButtonRelease-1>", x=b[0], y=b[1], state=256); r.update()
        where = lambda: (tuple(cv.coords(sel["ed"].panel_id)), tuple(cv.coords(sel["bar"][1])))
        drag((200, 400), (600, 650)); first = where(); ed = sel["ed"]
        ed.set_tool("arrow"); drag((250, 450), (500, 600)); mk = ed.marks[0]
        ed.set_tool("arrow"); assert ed.tool is None                          # инструмент выключен — стрелка выбрана
        ed.set_color("#1e88e5"); ed.set_size(1); assert (mk["color"], mk["size"]) == ("#1e88e5", 1)
        for tool in ("text", "step"):                                         # рамку тянут при другом инструменте
            ed.set_tool(tool); r.update(); drag((600, 650), (620, 670)); assert where() == first
        finish("cancel")
    finally:
        r.destroy()


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_panels_and_tools_same_width(monkeypatch):
    monkeypatch.setattr(m, "PANEL_POS", [])
    app = m.App(); r = app.root
    try:
        app.shot_select(); r.update(); ovs, sel, finish = app._shot_overlay; cv = ovs[0].cv
        def drag(a, b, st=0):
            m._last_click["t"] = 0
            cv.event_generate("<ButtonPress-1>", x=a[0], y=a[1], state=st)
            cv.event_generate("<B1-Motion>", x=b[0], y=b[1], state=256 | st)
            cv.event_generate("<ButtonRelease-1>", x=b[0], y=b[1], state=256 | st); r.update()
        def edges():
            x = lambda i: (cv.bbox(i)[0], cv.bbox(i)[2])
            return x(sel["ed"].panel_id), x(sel["bar"][1])
        drag((200, 400), (500, 600)); first = edges()
        ys = lambda i: (cv.bbox(i)[1], cv.bbox(i)[3])
        if ovs[0].mon["width"] >= 1400:                                       # одна строка: встык и одной высоты
            assert abs(first[0][1] - first[1][0]) <= 1 and ys(sel["ed"].panel_id) == ys(sel["bar"][1])
        assert len({b.winfo_width() for b in sel["ed"].tool_btns.values()}) == 1
        drag((600, 400), (900, 600), st=1); assert edges() == first           # появилась «Столбиком»
        for tool in ("text", "step", "arrow"):
            sel["ed"].set_tool(tool); r.update(); assert edges() == first
        finish("cancel")
    finally:
        r.destroy()


# ---------- выделение как в ShareX: окна, лупа, стрелки, форма ----------
def _picker(app, m):
    app.shot_select(); app.root.update()
    ovs, sel, finish = app._shot_overlay
    cv = ovs[0].cv
    def mouse(path, st=0):
        m._last_click["t"] = 0
        cv.event_generate("<ButtonPress-1>", x=path[0][0], y=path[0][1], state=st)
        for x, y in path[1:]: cv.event_generate("<B1-Motion>", x=x, y=y, state=256 | st)
        cv.event_generate("<ButtonRelease-1>", x=path[-1][0], y=path[-1][1], state=256 | st); app.root.update()
    def key(sym, state=0): sel["key"](type("E", (), {"widget": None, "keysym": sym, "state": state, "keycode": 0})())
    return ovs[0], sel, finish, mouse, key


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_snap_to_window(monkeypatch):
    app = m.App(); r = app.root
    try:
        with m._MSS() as sct: mon = (sct.monitors[1:] or sct.monitors)[0]
        L, T = mon["left"], mon["top"]
        at = lambda l, t, rr, b: (l + L, t + T, rr + L, b + T)
        monkeypatch.setattr(m, "window_rects", lambda: [(at(300, 200, 700, 500), [at(320, 240, 500, 400)]),
                                                        (at(100, 100, 900, 600), [])])
        o, sel, finish, mouse, key = _picker(app, m)
        o.cv.event_generate("<Motion>", x=400, y=300); assert sel["hover"].box == (320, 240, 500, 400)
        assert o.cv.itemcget("loupe", "state") == "normal"
        o.cv.event_generate("<MouseWheel>", x=400, y=300, delta=120); assert sel["hover"].box == (300, 200, 700, 500)
        o.cv.event_generate("<Motion>", x=150, y=150); assert sel["hover"].box == (100, 100, 900, 600)
        mouse([(150, 150)]); assert sel["box"] == (100, 100, 900, 600) and sel["hover"] is None
        assert o.cv.itemcget("loupe", "state") == "hidden"
        finish("cancel")
        o, sel, finish, mouse, key = _picker(app, m)
        mouse([(350, 300), (650, 450)]); assert sel["box"] == (350, 300, 650, 450)   # тянуть — своя рамка
        finish("cancel")
        o, sel, finish, mouse, key = _picker(app, m)
        mouse([(20, 20)]); assert sel["box"] == (0, 0, mon["width"], mon["height"])   # мимо окон — весь экран
        finish("cancel")
    finally:
        r.destroy()


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_arrow_keys_move_and_resize():
    app = m.App(); r = app.root
    try:
        o, sel, finish, mouse, key = _picker(app, m)
        mouse([(200, 200), (400, 300)])
        sel["ed"].set_tool("arrow"); mouse([(220, 220), (380, 280)]); mk = sel["ed"].marks[0]; p = mk["p1"]
        key("Right"); key("Down"); assert sel["box"] == (201, 201, 401, 301)
        assert mk["p1"] == (p[0] - 1, p[1] - 1)                                # пометка осталась на месте экрана
        key("Left", 4); assert sel["box"] == (191, 201, 391, 301)
        key("Right", 1); key("Up", 1); assert sel["box"] == (191, 201, 392, 300)
        for _ in range(30): key("Left", 4)
        assert sel["box"][0] == 0 and sel["box"][2] == 201                     # за край не уходит
        finish("cancel")
    finally:
        r.destroy()


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_shape_background(monkeypatch, tmp_path):
    """Фон вокруг овала: сам под картинку или выбранный; выбор запоминается, кнопка — только у овала и контура."""
    monkeypatch.setattr(m, "SETTINGS_FILE", str(tmp_path / "s.json")); monkeypatch.setattr(m, "SHOT_SHAPE_BG", "auto")
    app = m.App(); r = app.root; got = []; dark, light = (20, 30, 50), (235, 238, 245)
    monkeypatch.setattr(m, "copy_image", lambda im: got.append(im) or True)
    def shot(color, prep=lambda *a: None, action="copy"):
        o, sel, finish, mouse, key = _picker(app, m)
        o.img.paste(color, (0, 0, *o.img.size)); key("2"); mouse([(200, 200), (400, 300)]); prep(o, sel, mouse, key)
        finish(action); return got.pop() if action == "copy" else None
    try:
        assert shot(dark).getpixel((2, 2)) == (255, 255, 255) and shot(light).getpixel((2, 2)) == (0, 0, 0)   # контраст
        def press(o, sel, mouse, key):
            assert "авто" in sel["bgbtn"][2].text
            sel["bgbtn"][2].command(); assert m.SHOT_SHAPE_BG == "black" and "чёрный" in sel["bgbtn"][2].text
            key("1"); assert sel["bgbtn"] is None                               # прямоугольнику фон не нужен
            key("4"); assert m.SHOT_SHAPE_BG == "black"; key("2"); assert sel["bgbtn"]
        assert shot(dark, press).getpixel((2, 2)) == (0, 0, 0)
        assert m.json.load(open(m.SETTINGS_FILE, encoding="utf-8"))["SHOT_SHAPE_BG"] == "black"
        monkeypatch.setattr(app.hotkeys, "apply", lambda keys: []); monkeypatch.setattr(app.hotkeys, "apply_current", lambda: [])
        app.open_settings(); r.update(); dlg = app.settings_dlg; assert dlg.shape_bg.get() == "black"
        assert shot(light, lambda o, sel, mouse, key: key("4")).getpixel((2, 2)) == (255, 255, 255)   # клавишей — белый
        assert dlg.shape_bg.get() == "white" and not dlg.dirty()                # открытые настройки не отстали
        dlg.shape_bg.set("auto"); assert dlg.dirty(); dlg.save(); assert m.SHOT_SHAPE_BG == "auto"
        # две области: фон один на весь кадр, в углах и промежутке; редактор перекладывает с тем же фоном
        def two(o, sel, mouse, key):
            key("1"); key("2"); mouse([(500, 200), (600, 300)], 1); assert len(sel["regions"]) == 2
        app.multi_layout = "row"; im = shot(dark, two); assert im.size == (308, 100)
        assert {im.getpixel(p) for p in ((2, 2), (204, 50), (210, 2))} == {(255, 255, 255)}
        eds = []; monkeypatch.setattr(m, "ShotEditor", lambda *a, _E=m.ShotEditor, **k: eds.append(_E(*a, **k)) or eds[-1])
        shot(dark, two, "edit"); r.update(); ed = eds[0]
        ed.set_layout("column"); assert ed.img.size == (200, 208)
        assert {ed.img.getpixel(p) for p in ((2, 2), (100, 104), (150, 150))} == {(255, 255, 255)}
        ed.close(force=True)
    finally:
        app.multi_layout = "column"; r.destroy()


def test_auto_background_looks_at_the_edge(monkeypatch):
    """Авто смотрит на край фигуры, а не на середину и не на то, что за ней."""
    monkeypatch.setattr(m, "SHOT_SHAPE_BG", "auto")
    from PIL import ImageDraw
    im = Image.new("RGB", (400, 400), "white"); d = ImageDraw.Draw(im)
    d.ellipse((100, 100, 300, 300), fill="black"); d.ellipse((130, 130, 270, 270), fill="white")
    oval = lambda box: (im, box, "ellipse", None)
    assert m.pick_shape_bg([oval((100, 100, 300, 300))]) == "white" and m.pick_shape_bg([oval((130, 130, 270, 270))]) == "black"
    assert m.pick_shape_bg([(im, (0, 0, 50, 50), "rect", None)]) == "white" and m.pick_shape_bg([]) == "white"
    assert m.pick_shape_bg([(im, (150, 105, 250, 125), "free", [(0, 0), (1, 0), (1, 1), (0, 1)])]) == "white"
    monkeypatch.setattr(m, "SHOT_SHAPE_BG", "black"); assert m.pick_shape_bg([oval((100, 100, 300, 300))]) == "black"


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_ellipse_and_freehand(monkeypatch):
    monkeypatch.setattr(m, "SHOT_SHAPE_BG", "auto")
    app = m.App(); r = app.root; got = []
    monkeypatch.setattr(m, "copy_image", lambda im: got.append(im) or True)
    try:
        for sym, path in (("2", [(200, 200), (400, 300)]), ("3", [(300, 200), (400, 300), (200, 300), (300, 205)])):
            o, sel, finish, mouse, key = _picker(app, m)
            o.img.paste((150, 200, 240), (0, 0, *o.img.size))
            key(sym); mouse(path); assert sel["box"] == (200, 200, 400, 300)
            finish("copy"); im = got.pop()
            assert im.size == (200, 100) and im.getpixel((100, 60)) == (150, 200, 240)
            assert im.getpixel((2, 2)) == im.getpixel((197, 2)) == (0, 0, 0)         # за контуром — чёрное: картинка светлая
            for action, name in (("code", "process"), ("text", "ocr")):               # распознаванию — белое
                o, sel, finish, mouse, key = _picker(app, m)
                monkeypatch.setattr(app, name, lambda im, *a, **k: got.append(im))
                o.img.paste((150, 200, 240), (0, 0, *o.img.size)); key(sym); mouse(path); finish(action)
                end = time.time() + 3
                while not got and time.time() < end: r.update()
                im = got.pop(); assert im.getpixel((2, 2)) == (255, 255, 255) and im.getpixel((100, 60)) == (150, 200, 240)
        o, sel, finish, mouse, key = _picker(app, m)
        o.img.paste((150, 200, 240), (0, 0, *o.img.size)); mouse([(200, 200), (400, 300)])
        key("2"); assert sel["active"].shape == "ellipse"                      # выделенное — в овал и обратно
        key("1"); finish("copy"); assert got.pop().getpixel((2, 2)) == (150, 200, 240)
    finally:
        r.destroy()


# ---------- новый вид: темы, журнал, скриншоты ----------
@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_themes_keep_cards(monkeypatch, tmp_path):
    monkeypatch.setattr(m, "SETTINGS_FILE", str(tmp_path / "s.json")); monkeypatch.setattr(m, "THEME", "dark")
    app = m.App(); r = app.root
    try:
        res = app.results; im = img(DATA, "gs1-128.png"); codes, k, dotted = m.decode(im)
        res.add(im, codes, k, "тест", dotted); res.add_text(im, ["строка"], "ru", None, "тест")
        n = len(res.all_codes); assert n == len(codes) and len(res.cards) == 2
        for name in ("light", "hacker", "dark"):
            app.set_theme(name); r.update()
            assert m.CUR["theme"] == name and res.win.cget("bg") == m.THEMES[name]["C"]["bg"]
            assert len(res.cards) == 2 and len(res.all_codes) == n               # разбор не потерялся
            assert m.json.load(open(m.SETTINGS_FILE, encoding="utf-8"))["THEME"] == name
            res.show_page("settings"); r.update(); assert not app.settings_dlg.dirty(); res.show_page("results")
        for name, th in m.THEMES.items(): assert set(th["C"]) == set(m.C) and set(th["UI"]) == set(m.UI)
    finally:
        m.THEME = "dark"; m.apply_theme(); r.destroy()


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_journal_and_shots_pages(monkeypatch, tmp_path):
    monkeypatch.setattr(m, "DATA_DIR", str(tmp_path)); monkeypatch.setattr(m, "SHOT_DIR", str(tmp_path / "shots"))
    (tmp_path / m.HISTORY_FILE).write_text("первый 111\nвторой 222" + GS + "9\n", encoding="utf-8")
    assert m.history_lines() == ["второй 222<GS>9", "первый 111"] and m.saved_shots() == []
    app = m.App(); r = app.root
    try:
        res = app.results
        res.show_page("journal"); r.update()
        txt = next(w for w in res.pages["journal"].winfo_children() if isinstance(w, m.tk.Text))
        ent = next(w for w in res.pages["journal"].winfo_children() if isinstance(w, m.tk.Entry))
        assert txt.get("1.0", "end-1c").startswith("второй")
        ent.insert(0, "111"); r.update(); assert txt.get("1.0", "end-1c") == "первый 111"
        res.show_page("shots"); r.update()                                    # пустая папка — без ошибок
        path = m.save_shot(Image.new("RGB", (300, 200), "red")); assert [p for _, p in m.saved_shots()] == [path]
        res.show_page("shots")
        for _ in range(20): r.update()
        assert len(res.scroller.inner.winfo_children()) == 1
        res.add(Image.new("RGB", (50, 50)), [], 1, "тест"); assert res.page == "results"   # новое сканирование — сразу видно
    finally:
        r.destroy()


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_options_appear_when_needed(monkeypatch):
    monkeypatch.setattr(m, "PANEL_POS", [])
    app = m.App(); r = app.root
    try:
        o, sel, finish, mouse, key = _picker(app, m)
        mouse([(200, 400), (600, 650)]); ed = sel["ed"]
        shown = lambda: o.cv.itemcget(ed.opts_id, "state") != "hidden"
        assert not shown()
        for tool, want in (("arrow", True), ("blur", False), ("text", True), ("step", True), ("highlight", False)):
            ed.set_tool(tool); r.update(); assert shown() == want, tool
        assert ed.hide_btn.selected is False; ed.set_tool("blackout"); assert ed.hide_btn.selected
        finish("cancel")
    finally:
        r.destroy()


# ---------- обновление ----------
def _release(m, ver="9.0.0", data=None, **kw):
    import hashlib
    data = data if data is not None else open(m.__file__, "rb").read().replace(b'APP_VERSION = "' + m.APP_VERSION.encode(), b'APP_VERSION = "9.0.0')
    a = {"name": "dm_hotkey.py", "browser_download_url": f"{m.UPDATE_PAGE}/download/v{ver}/dm_hotkey.py",
         "digest": "sha256:" + hashlib.sha256(data).hexdigest(), **kw}
    return data, {"tag_name": "v" + ver, "assets": [a]}


def test_find_and_download_update(monkeypatch):
    def serve(data, rel): monkeypatch.setattr(m, "_fetch", lambda url, limit: m.json.dumps(rel).encode() if url == m.UPDATE_API else data)
    data, rel = _release(m); serve(data, rel)
    info = m.find_update(); assert info["ver"] == "9.0.0" and m.download_update(info) == data
    serve(data + b"#", rel)
    with pytest.raises(m.UpdateError): m.download_update(info)                       # файл подменён или скачан не весь
    for bad in (_release(m, ver="0.1")[1], _release(m, ver=m.APP_VERSION)[1], _release(m, digest=None)[1],
                _release(m, browser_download_url="https://example.com/dm_hotkey.py")[1], {"tag_name": "v9", "assets": []}):
        serve(data, bad); assert m.find_update() is None
    assert m.ver_tuple("v1.14.0") > m.ver_tuple("1.9.9") and m.ver_tuple("что-то") == ()


def test_check_update_file():
    data = _release(m)[0]; assert m.check_update_file(data) == "9.0.0"
    rt = f"RUNTIME = {m.RUNTIME}".encode()
    for bad in (b"", b"print(1)", data[:len(data) // 2], data[:data.index(b"def update_watch(")] + b"def update_watch(): pass\n", data.replace(b"\n" + rt, b"\nRUNTIME = 99")):
        with pytest.raises(m.UpdateError): m.check_update_file(bad)
    with pytest.raises(m.UpdateError): m.check_update_file(data, "9.0.1")


@pytest.mark.parametrize("new,good", [("import time;open(r'{ok}','w').close();time.sleep(1)", True), ("raise SystemExit(3)", False),
                                      ("import time;time.sleep(60)", False)])
def test_update_watch_rolls_back(monkeypatch, tmp_path, new, good):
    for k, n in (("TARGET", "dm_hotkey.py"), ("PREV", "prev.py"), ("NEW", "new.py"), ("UPD_WAIT", "w"), ("UPD_OK", "ok"),
                 ("UPD_FAILED", "failed"), ("COMMAND_FILE", "cmd")): monkeypatch.setattr(m, k, str(tmp_path / n))
    monkeypatch.setattr(m, "wait_previous", lambda secs=0: True); monkeypatch.setattr(m, "release_lock", lambda: None)
    monkeypatch.setattr(m, "HERE", str(tmp_path)); monkeypatch.setattr(m, "INSTALLED", False)
    old = f"open(r'{tmp_path / 'old_ran'}','w').close()"
    (tmp_path / "dm_hotkey.py").write_text(old); (tmp_path / "prev.py").write_text(old)
    new = new.replace("{ok}", str(tmp_path / "ok")); (tmp_path / "new.py").write_text(new)
    assert m.update_watch(secs=3) is good
    assert (tmp_path / "dm_hotkey.py").read_text() == (new if good else old)
    assert (tmp_path / "failed").exists() is not good and not (tmp_path / "w").exists()
    if not good:
        for _ in range(50):
            if (tmp_path / "old_ran").exists(): break
            m.time.sleep(0.1)
        assert (tmp_path / "old_ran").exists()                                 # прежняя версия снова запущена


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_update_button(monkeypatch, tmp_path):
    monkeypatch.setattr(m, "SETTINGS_FILE", str(tmp_path / "s.json")); monkeypatch.setattr(m, "UPDATE_SEEN", "")
    app = m.App(); r = app.root
    try:
        tiles = lambda: [w for w in app.results.upd_box.winfo_children() if isinstance(w, m.Tile)]
        toasts = []; monkeypatch.setattr(app, "toast", lambda text, **kw: toasts.append(text))
        assert not tiles()
        info = {"ver": "9.0.0", "url": "x", "sha": "0"}
        app.update_found(info, False); app.update_found(info, False); r.update()
        assert tiles()[0].text == "Обновить до 9.0.0" and len(toasts) == 1            # сообщаем о версии один раз
        app.results.rebuild(); assert tiles()                                        # смена темы кнопку не теряет
        started = []; monkeypatch.setattr(m, "start_update", started.append); monkeypatch.setattr(m, "download_update", lambda i: b"new")
        app.recorder = object(); app.install_update(); assert not app.updating; app.recorder = None
        app.install_update(); r.after(400, r.quit); r.mainloop(); assert started == [b"new"]
    finally:
        r.destroy()


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_settings_page(monkeypatch, tmp_path):
    monkeypatch.setattr(m, "SETTINGS_FILE", str(tmp_path / "s.json"))
    for k in ("THEME", "BEEP", "HOTKEY_REC"): monkeypatch.setattr(m, k, m.DEFAULTS[k])
    app = m.App(); r = app.root; res = app.results
    try:
        monkeypatch.setattr(app.hotkeys, "apply", lambda keys: []); monkeypatch.setattr(app.hotkeys, "apply_current", lambda: [])
        paused = []; monkeypatch.setattr(app.hotkeys, "pause", lambda: paused.append(1))
        wins = lambda: [w for w in r.winfo_children() if isinstance(w, m.tk.Toplevel)]
        n = len(wins()); app.open_settings(); r.update(); dlg = app.settings_dlg
        assert len(wins()) == n and res.page == "settings" and res.navs["settings"].selected   # отдельного окна нет
        assert not dlg.dirty() and not dlg.unsaved.winfo_ismapped()
        dlg.v_beep.set(False); dlg.set_key("HOTKEY_REC", "ctrl+f9"); r.update(); assert dlg.unsaved.winfo_ismapped()
        dlg.start_capture("HOTKEY_SHOT"); res.show_page("journal"); assert paused and dlg.capturing is None
        res.show_page("settings"); assert app.settings_dlg is dlg and dlg.v_beep.get() is False   # введённое не пропало
        app.set_theme("light"); r.update(); dlg = app.settings_dlg
        assert dlg.keys["HOTKEY_REC"] == "ctrl+f9" and not dlg.v_beep.get() and m.CUR["theme"] == "light" and dlg.dirty()
        assert m.BEEP is True
        dlg.save(); r.update()
        assert m.BEEP is False and m.HOTKEY_REC == "ctrl+f9" and m.THEME == "light" and not app.settings_dlg.dirty()
        app.settings_dlg.v_beep.set(True); app.settings_dlg.cancel(); assert app.settings_dlg.v_beep.get() is False
        app.set_theme("hacker"); r.update()
        assert m.CUR["theme"] == "hacker" and res.page == "settings" and not app.settings_dlg.dirty()
    finally:
        for k in ("THEME", "BEEP", "HOTKEY_REC"): setattr(m, k, m.DEFAULTS[k])
        m.apply_theme(); r.destroy()


def test_new_ocr_rows_and_tidy():
    """Новый движок: сборка строк и поправки текста — без моделей."""
    p = lambda y, x0, x1, t: (y, y + 20, x0, x1, t, 0.9)
    rows = m.ocr_rows([p(52, 10, 90, "вторая"), p(11, 300, 380, "справа"), p(10, 10, 90, "слева")])
    assert [m.ocr_row_text(r) for r in rows] == ["слева  справа", "вторая"]
    assert m.ocr_row_text([p(0, 0, 90, "Esc —"), p(0, 85, 200, "- отменить")]) == "Esc — отменить"
    assert m.ocr_tidy("Ошибка Ох80070005") == "Ошибка 0x80070005"
    assert m.ocr_tidy("Файл C:ProgramData|Agent)config.json") == "Файл C:\\ProgramData\\Agent\\config.json"
    assert m.ocr_tidy("(О1 + GTIN) и О0О «Мир»") == "(01 + GTIN) и ООО «Мир»"
    for same in ("https://example.com/a", "(01)04600000000008(21)A(93)b", "в 10:45", "C: диск", "if (a) {b}"):
        assert m.ocr_tidy(same) == same


def test_new_ocr_reads_and_falls_back(monkeypatch):
    """Русский, английский и смесь читаются без ошибок, наклон до 4° тоже; сломался движок — читает встроенный."""
    pytest.importorskip("onnxruntime")
    if not m.OCR_MODELS: pytest.skip("нет моделей")
    from PIL import ImageDraw, ImageFont
    try: ft = ImageFont.truetype("segoeui.ttf", 18)
    except OSError: pytest.skip("нет шрифта Windows")
    want = ["Служба печати остановлена (код 1067)", "Подключение к SQL Server 2019 завершено"]
    im = Image.new("RGB", (460, 90), "#1e1e1e"); d = ImageDraw.Draw(im)
    for i, l in enumerate(want): d.text((14, 12 + 34 * i), l, font=ft, fill="#ddd")
    monkeypatch.setattr(m, "OCR_ENGINE", "new"); monkeypatch.setattr(m, "ocr_debug", lambda *a: None)
    assert m.run_ocr(im) == (want, "ru+en")
    assert m.run_ocr(im.rotate(4, Image.BICUBIC, expand=True, fillcolor="#1e1e1e"))[0] == want
    assert m.run_ocr(Image.new("RGB", (200, 80), "white"))[0] == []
    monkeypatch.setattr(m, "run_system_ocr", lambda img: (["старый"], "ru"))
    monkeypatch.setattr(m, "run_paddle", lambda img: 1 / 0); assert m.run_ocr(im) == (["старый"], "ru")
    monkeypatch.setattr(m, "run_paddle", lambda img: ["новый"]); monkeypatch.setattr(m, "OCR_ENGINE", "system")
    assert m.run_ocr(im) == (["старый"], "ru")


def test_icon():
    """Значок рисуется во всех размерах; во время записи — красная точка в углу."""
    for z in (16, 24, 32, 64, 256):
        ico = m.make_icon(z); assert ico.size == (z, z) and ico.getpixel((0, 0))[3] < 8
        red, plain = m.make_icon(z, rec=True).getpixel((z * 3 // 4, z * 3 // 4)), ico.getpixel((z * 3 // 4, z * 3 // 4))
        assert red[0] > 200 and red[1] < 110 and red != plain


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_shots_by_day_and_double_click(monkeypatch, tmp_path):
    import datetime as dt
    monkeypatch.setattr(m, "DATA_DIR", str(tmp_path)); monkeypatch.setattr(m, "SHOT_DIR", str(tmp_path / "s")); (tmp_path / "s").mkdir()
    stamp = {"a": (2026, 12, 25, 10), "b": (2026, 12, 25, 9), "c": (2026, 12, 22, 9), "d": (2026, 11, 13, 9)}
    for n, w in stamp.items():
        p = tmp_path / "s" / f"{n}.png"; Image.new("RGB", (60, 40), "red").save(p); ts = dt.datetime(*w).timestamp(); os.utime(p, (ts, ts))
    opened, menus = [], []
    monkeypatch.setattr(m, "open_file", lambda p: opened.append(os.path.basename(p)))
    app = m.App(); r = app.root
    try:
        res = app.results; monkeypatch.setattr(res, "shot_menu", lambda w, p: menus.append(os.path.basename(p)))
        def tiles():
            for _ in range(30): r.update(); time.sleep(.003)
            return res.scroller.inner.winfo_children()
        def btn(text):
            todo = [res.pages["shots"]]
            while todo:
                w = todo.pop(); todo += w.winfo_children()
                if isinstance(w, m.Tile) and w.text and w.text.startswith(text): return w
        res.show_page("shots"); assert len(tiles()) == 4 and not btn("›").enabled
        btn("‹").command(); assert res.shot_day == dt.date(2026, 12, 25) and len(tiles()) == 2 and btn("25 декабря 2026, пятница  ·  2")
        btn("‹").command(); assert len(tiles()) == 1 and btn("22 декабря")
        btn("‹").command(); assert btn("13 ноября") and not btn("‹").enabled
        btn("›").command(); assert btn("22 декабря"); btn("Все даты").command(); assert res.shot_day is None
        c = tiles()[0]
        c.event_generate("<ButtonPress-1>", x=3, y=3); c.event_generate("<ButtonRelease-1>", x=3, y=3)
        end = time.time() + .6
        while time.time() < end: r.update(); time.sleep(.01)
        assert menus == ["a.png"] and opened == []                            # один щелчок — меню
        c = tiles()[2]
        for _ in range(2): c.event_generate("<ButtonPress-1>", x=3, y=3); c.event_generate("<ButtonRelease-1>", x=3, y=3)
        end = time.time() + .6
        while time.time() < end: r.update(); time.sleep(.01)
        assert opened == ["c.png"] and menus == ["a.png"]                     # двойной — файл, без меню
    finally:
        r.destroy()


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_day_picker():
    """Архив за несколько лет: месяц → год → месяц → день; пустые дни не нажимаются, дальше архива не листается."""
    import datetime as dt
    D = dt.date; days = {D(2024, 3, 5): 30, D(2026, 11, 30): 2, D(2026, 12, 25): 21}; got = []
    r = m.tk.Tk(); m.apply_theme(r)
    try:
        b = m.tk.Label(r, text="дата"); b.pack(); r.update()
        def click(p, text):
            i = next(i for i in p.cv.find_all() if p.cv.type(i) == "text" and p.cv.itemcget(i, "text") == text)
            x, y = p.cv.coords(i); p._click(types.SimpleNamespace(x=x, y=y))
        import types
        p = m.DayPicker(b, days, None, got.append); assert (p.y, p.m) == (2026, 12) and not p.can(1)
        click(p, "24"); assert got == []                                       # пустой день
        click(p, "‹"); assert (p.y, p.m) == (2026, 11)
        click(p, "Ноябрь 2026  ▾"); click(p, "‹"); click(p, "‹"); assert p.y == 2024 and not p.can(-1)
        click(p, "Апрель"); assert p.years                                     # в апреле снимков нет
        click(p, "Март"); click(p, "5"); assert got == [D(2024, 3, 5)] and not p.winfo_exists()
        p = m.DayPicker(b, days, D(2024, 3, 5), got.append); click(p, "Последний день"); assert got[-1] == D(2026, 12, 25)
        p = m.DayPicker(b, days, D(2024, 3, 5), got.append); click(p, "Все даты"); assert got[-1] is None
    finally:
        r.destroy()


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_journal_by_day(monkeypatch, tmp_path):
    """Журнал по дням; поиск не теряется при смене дня; большой журнал читается целиком, показывается тысяча строк."""
    import datetime as dt
    monkeypatch.setattr(m, "DATA_DIR", str(tmp_path)); D = dt.date
    app = m.App(); r = app.root
    try:
        res = app.results; page = res.pages["journal"]
        def text(): return next(w for w in page.winfo_children() if isinstance(w, m.tk.Text)).get("1.0", "end-1c").split("\n")
        def ent(): return next(w for w in page.winfo_children() if isinstance(w, m.tk.Entry))
        res.show_page("journal"); assert text() == [""]                        # журнала ещё нет
        (tmp_path / m.HISTORY_FILE).write_text("правка руками\n" + "".join(f"2024-03-05 10:00:00\tGS1\told{i}\n" for i in range(12000))
                                               + "2026-12-25 09:00:00\tGS1\tnew1\n2026-12-25 09:01:00\t-\tnew2\n", encoding="utf-8")
        app.log(["010460\x1d93"], [True])                                      # запись сегодняшнего кода
        res.show_page("journal"); assert len(text()) == 1000 and text()[0].endswith("010460<GS>93")
        res.log_day = D(2026, 12, 25); res.show_page("journal"); assert [l.split("\t")[2] for l in text()] == ["new2", "new1"]
        ent().insert(0, "old7"); r.update(); assert text() == [""]
        res.log_day = D(2024, 3, 5); res.show_page("journal"); assert ent().get() == "old7" and len(text()) == 1000
        ent().insert("end", "77"); r.update(); assert len(text()) == 11 and text()[-1] == "2024-03-05 10:00:00\tGS1\told777"
        ent().delete(0, "end"); res.log_day = D(1999, 1, 1); res.show_page("journal"); assert res.log_day is None
    finally:
        r.destroy()


def test_seen_before(monkeypatch, tmp_path):
    """Повтор кода: по журналу и по новым записям; штрихкод товара не считается; другая папка — другой журнал."""
    monkeypatch.setattr(m, "DATA_DIR", str(tmp_path)); code = "0104600000000008215TEST" + GS + "93Ab1Q"
    assert m.seen_before(code) is None
    log = m.App.log
    log(None, [code, "4607012345677"], [True, False]); n, at = m.seen_before(code); assert n == 1 and at[:2] == "20"
    log(None, [code], [True]); assert m.seen_before(code)[0] == 2 and m.seen_before("4607012345677") is None
    m._seen["file"] = None; assert m.seen_before(code)[0] == 2                 # то же самое из файла
    (tmp_path / "b").mkdir(); monkeypatch.setattr(m, "DATA_DIR", str(tmp_path / "b")); assert m.seen_before(code) is None


def test_journal_xlsx(tmp_path):
    import zipfile, xml.etree.ElementTree as ET
    p = str(tmp_path / "к.xlsx")
    m.journal_xlsx(p, ["2026-12-25 09:01:00\tGS1\t0104600000000008215A&<b<GS>93Ab1Q", "2026-12-25 09:00:00\t-\t=1+1", "правка"])
    with zipfile.ZipFile(p) as z:
        for n in z.namelist(): ET.fromstring(z.read(n))
        s = ET.fromstring(z.read("xl/worksheets/sheet1.xml")); q = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    rows = [["".join(c.itertext()) for c in row] for row in s.iter(q + "row")]
    assert rows[1] == ["2026-12-25", "09:01:00", "GS1", "04600000000008", "5A&<b", "0104600000000008215A&<b<GS>93Ab1Q"]
    assert rows[2][5] == "=1+1" and rows[3][5] == "правка"


def test_shot_index(monkeypatch, tmp_path):
    """Поиск по снимкам: читает новые, похожие буквы не мешают, выключили — текст удалён."""
    monkeypatch.setattr(m, "DATA_DIR", str(tmp_path)); monkeypatch.setattr(m, "SHOT_DIR", str(tmp_path / "s")); monkeypatch.setattr(m, "DATED_FOLDERS", False)
    monkeypatch.setattr(m, "OCR_MODELS", "нет"); read = []
    class Fake:
        def __init__(self, *a, **k): pass
        def lines(self, im, **k): read.append(im.size); return [[(0, 9, 0, 50, {40: "Ошибка 1067 в cлужбе", 50: "Отчёт за декабрь"}[im.width], 1)]]
    monkeypatch.setattr(m, "PaddleOcr", Fake); ix = m.ShotIndex(); monkeypatch.setattr(m, "SHOT_INDEX", ix)
    def wait():
        end = time.time() + 10
        while ix.thread and time.time() < end: time.sleep(.01)
        assert ix.thread is None
    a = m.save_shot(Image.new("RGB", (40, 20))); wait(); assert read == []     # поиск выключен — ничего не читаем
    monkeypatch.setattr(m, "SHOT_SEARCH", True); ix.kick(); wait(); b = m.save_shot(Image.new("RGB", (50, 20))); wait()
    assert read == [(40, 20), (50, 20)]; ix.kick(); wait(); assert len(read) == 2
    assert ix.search("службе 1O67") == {a} and ix.search("ОТЧЕТ") == {b} and ix.search("отчёт 1067") == set() and ix.search(" ") == set()
    (tmp_path / "s" / "bad.png").write_bytes(b"x"); ix.kick(); wait(); n = len(read); ix.kick(); wait(); assert len(read) == n
    monkeypatch.setattr(m, "SHOT_SEARCH", False); ix.clear(); assert not os.path.exists(ix.file())


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_shots_page_search(monkeypatch, tmp_path):
    monkeypatch.setattr(m, "DATA_DIR", str(tmp_path)); monkeypatch.setattr(m, "SHOT_DIR", str(tmp_path / "s")); monkeypatch.setattr(m, "OCR_MODELS", "есть")
    monkeypatch.setattr(m, "SETTINGS_FILE", str(tmp_path / "set.json")); ix = m.ShotIndex(); monkeypatch.setattr(ix, "kick", lambda: None); monkeypatch.setattr(m, "SHOT_INDEX", ix)
    ps = [m.save_shot(Image.new("RGB", (60, 40), c)) for c in ("red", "green", "blue")]; monkeypatch.setattr(m, "SHOT_SEARCH", False)
    app = m.App(); r = app.root
    def find(kind, text=None):
        todo = [app.results.pages["shots"]]
        while todo:
            w = todo.pop(); todo += w.winfo_children()
            if isinstance(w, kind) and (text is None or w.text == text): return w
    def tiles(sec=.5):
        end = time.time() + sec
        while time.time() < end: r.update(); time.sleep(.005)
        return len(app.results.scroller.inner.winfo_children())
    try:
        res = app.results; res.show_page("shots"); assert tiles() == 3 and not find(m.tk.Entry)
        find(m.Tile, "Включить поиск").command(); assert m.SHOT_SEARCH and find(m.tk.Entry) and tiles() == 3
        monkeypatch.setattr(ix, "search", lambda q: {ps[1]} if q == "акт" else set())
        find(m.tk.Entry).insert(0, "акт"); assert tiles() == 1
        find(m.tk.Entry).insert("end", "ы"); assert tiles() == 0
        find(m.tk.Entry).delete(0, "end"); assert tiles() == 3
        res.add(Image.new("RGB", (50, 50)), [], 1, "тест"); r.update()
    finally:
        r.destroy()


def test_old_shots(monkeypatch, tmp_path):
    """Уборка: возраст — по имени файла, чужие картинки не попадают."""
    import datetime as dt
    monkeypatch.setattr(m, "SHOT_DIR", str(tmp_path)); now = dt.datetime(2026, 12, 26)
    for n in ("Скриншот 2026-12-20 10-00-00.png", "Скриншот 2026-10-01 10-00-00.png", "Скриншот 2025-01-01 10-00-00 (2).png",
              "Отпуск 2019.jpg", "Скриншот 2020.png", "Скриншот 2020-13-45 10-00-00.png"): (tmp_path / n).write_bytes(b"x" * 10)
    names = lambda d: sorted(os.path.basename(p) for p, _ in m.old_shots(d, now))
    assert names(30) == ["Скриншот 2025-01-01 10-00-00 (2).png", "Скриншот 2026-10-01 10-00-00.png"] and names(365) == ["Скриншот 2025-01-01 10-00-00 (2).png"]
    assert [m.size_text(n) for n in (0, 900, 2_400_000, 1_530_000_000)] == ["0", "1 КБ", "2 МБ", "1,5 ГБ"]
    if sys.platform == "win32" and os.environ.get("CI"):                       # настоящая корзина — только на сервере сборки
        p = [str(tmp_path / n) for n in ("Отпуск 2019.jpg", "Скриншот 2020.png")]
        assert m.to_trash(p) and not any(map(os.path.exists, p)) and len(os.listdir(tmp_path)) == 4


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform != "win32", reason="нужен экран")
def test_settings_tabs(monkeypatch, tmp_path):
    from tkinter import messagebox
    monkeypatch.setattr(m, "SHOT_DIR", str(tmp_path)); p = tmp_path / "Скриншот 2020-01-01 10-00-00.png"; p.write_bytes(b"x" * 2000)
    monkeypatch.setattr(m, "SETTINGS_FILE", str(tmp_path / "set.json"))
    app = m.App(); r = app.root
    try:
        res = app.results; res.show_page("settings"); dlg = app.settings_dlg; r.update()
        shown = lambda: [k for k, b in app.settings_dlg.bodies.items() if b.winfo_manager()]
        assert shown() == ["keys"]; dlg.v_beep.set(not dlg.v_beep.get()); want = dlg.v_beep.get()
        for k in dlg.tabs: dlg.tabs[k].command(); r.update(); assert shown() == [k] and dlg.dirty()
        dlg.show_tab("shots"); assert dlg.usage.cget("text") == "Снимков: 1, занято 2 КБ"
        app.set_theme("light"); r.update(); assert shown() == ["shots"] and app.settings_dlg.v_beep.get() is want   # вкладка и ввод на месте
        gone = []; monkeypatch.setattr(m, "to_trash", lambda x: gone.extend(x) or True); dlg = app.settings_dlg
        monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: False); dlg.drop_old(m.old_shots(30), "месяца"); assert gone == []
        monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: True); dlg.drop_old(m.old_shots(30), "месяца"); assert gone == [str(p)]
        app.set_theme("dark"); r.update()
    finally:
        r.destroy()
