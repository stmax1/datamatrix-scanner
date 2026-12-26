#!/usr/bin/env python3
"""
Сборка веб-версии сканера в один HTML-файл, который работает без интернета.

Берёт web/src/template.html, встраивает в него библиотеку zxing-wasm (JS и WebAssembly)
и примеры из web/samples/. Результат: web/index.html — можно открыть двойным кликом
или опубликовать через GitHub Pages.

Запуск из корня репозитория:  python tools/build_web.py
"""
import base64
import io
import os
import tarfile
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ZXING_WASM = "2.2.4"
TGZ = f"https://registry.npmjs.org/zxing-wasm/-/zxing-wasm-{ZXING_WASM}.tgz"
CDN_TAG = f'<script src="https://cdn.jsdelivr.net/npm/zxing-wasm@{ZXING_WASM}/dist/iife/reader/index.js"></script>'


def b64(path):
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode()


def main():
    cache = os.path.join(ROOT, "build", "cache", f"zxing-wasm-{ZXING_WASM}.tgz")
    if not os.path.exists(cache):
        os.makedirs(os.path.dirname(cache), exist_ok=True)
        print("[web] скачиваю", TGZ)
        with urllib.request.urlopen(TGZ, timeout=300) as r, open(cache, "wb") as f:
            f.write(r.read())
    with tarfile.open(cache, "r:gz") as t:
        lib = t.extractfile("package/dist/iife/reader/index.js").read().decode("utf-8")
        wasm = t.extractfile("package/dist/reader/zxing_reader.wasm").read()

    t = open(os.path.join(ROOT, "web", "src", "template.html"), encoding="utf-8").read()
    samples = os.path.join(ROOT, "web", "samples")
    t = (t.replace("__WASM__", base64.b64encode(wasm).decode())
          .replace("__SAMPLE_GS1__", b64(os.path.join(samples, "gs1.png")))
          .replace("__SAMPLE_PLAIN__", b64(os.path.join(samples, "plain.png")))
          .replace("__SAMPLE_DOTS__", b64(os.path.join(samples, "dots.png"))))
    assert CDN_TAG in t, "в шаблоне не найден тег подключения zxing-wasm"
    t = t.replace(CDN_TAG, "<script>" + lib.replace("</script", "<\\/script") + "</script>")
    page = ('<!doctype html><html lang="ru"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            + t.replace('<div class="wrap">', '</head><body style="margin:0"><div class="wrap">', 1)
            + "</body></html>")
    out = os.path.join(ROOT, "web", "index.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(page)
    print(f"[web] готово: {out} ({len(page) / 1e6:.1f} МБ)")


if __name__ == "__main__":
    main()
