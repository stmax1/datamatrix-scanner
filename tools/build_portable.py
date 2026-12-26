#!/usr/bin/env python3
"""
Сборка переносной версии: dist/DataMatrixScanner-portable-<версия>.zip
(dm_hotkey.py + .bat-файлы; нужен установленный Python 3.10+, см. README.txt внутри).

Запуск из корня репозитория:  python tools/build_portable.py
"""
import os
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from build_installer import fetch_models  # noqa: E402


def main():
    src = open(os.path.join(ROOT, "src", "dm_hotkey.py"), encoding="utf-8").read()
    version = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', src, re.M).group(1)
    os.makedirs(os.path.join(ROOT, "dist"), exist_ok=True)
    out = os.path.join(ROOT, "dist", f"DataMatrixScanner-portable-{version}.zip")
    folder = "DataMatrixScanner"
    files = [("src/dm_hotkey.py", "dm_hotkey.py"), ("src/requirements.txt", "requirements.txt")]
    files += [(f"portable/{n}", n) for n in sorted(os.listdir(os.path.join(ROOT, "portable")))]
    models = os.path.join(ROOT, "build", "ocr-models")
    fetch_models(os.path.join(ROOT, "build", "cache"), models)
    files += [(os.path.join(models, n), f"ocr-models/{n}") for n in sorted(os.listdir(models))]
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for s, d in files:
            z.write(os.path.join(ROOT, s), f"{folder}/{d}")
    print(f"[portable] готово: {out}")


if __name__ == "__main__":
    main()
