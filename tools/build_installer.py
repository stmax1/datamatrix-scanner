#!/usr/bin/env python3
"""
Сборка установщика DataMatrixScanner-Setup-<версия>.exe.

Что делает:
  1. Скачивает Python 3.12 для Windows x64 с Tcl/Tk и зависимостями из conda-forge
     (там есть tkinter, в отличие от «embeddable» Python с python.org).
  2. Скачивает колёса под win_amd64 / cp312 с PyPI (zxing-cpp, Pillow, mss, pystray, imageio-ffmpeg, winrt-*, onnxruntime)
     и раскладывает их в site-packages.
  3. Удаляет лишнее (тесты, заголовки, .pdb), добавляет DataMatrixScanner.exe (копия pythonw.exe).
  4. Собирает установщик NSIS (installer/setup.nsi).

Работает на Linux и Windows. Нужны: Python 3.9+, NSIS (makensis), доступ в интернет.
  pip install zstandard packaging
  Linux:   sudo apt install nsis
  Windows: winget install NSIS.NSIS

Запуск из корня репозитория:
  python tools/build_installer.py
Результат: dist/DataMatrixScanner-Setup-<версия>.exe
"""
import argparse
import glob
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONDA = "https://conda.anaconda.org/conda-forge/win-64"
PY_SERIES = "3.12"
# Версии закреплены: именно с ними программа проверена на Windows (winrt 4.x устроен иначе).
WHEELS = ["zxing-cpp==3.1.1", "pillow==13.0.0", "mss==10.2.0", "pystray==0.19.5", "six==1.17.0", "imageio-ffmpeg==0.6.0",
          "winrt-runtime==3.2.1", "winrt-Windows.Media.Ocr==3.2.1", "winrt-Windows.Graphics.Imaging==3.2.1",
          "winrt-Windows.Storage.Streams==3.2.1", "winrt-Windows.Globalization==3.2.1",
          "winrt-Windows.Foundation==3.2.1", "winrt-Windows.Foundation.Collections==3.2.1",
          "numpy==2.5.5", "onnxruntime==1.32.0"]
# Модели распознавания текста PP-OCRv5 (PaddleOCR, Apache-2.0): версия и контрольная сумма закреплены
HF = "https://huggingface.co/PaddlePaddle"
REC, DET = (f"{HF}/eslav_PP-OCRv5_mobile_rec_onnx/resolve/9a32171fc5718746875e1a261818884517975013",
            f"{HF}/PP-OCRv5_mobile_det_onnx/resolve/e6f4fa85f00e168c862bc462aebca69eef9b3d3d")
OCR_MODELS = {
    "det.onnx": (DET + "/inference.onnx", "a431985659dc921974177a95adcfbb90fd9e51989a5e04d70d0b75f597b6e61d"),
    "rec.onnx": (REC + "/inference.onnx", "b3018ef2b09a0250b6e0c8e871c927098363e5fd4df890cc68e8358eb0aaf1bd"),
    "rec.yml": (REC + "/inference.yml", "025039bac23eb4a308efcefa4d58eab3af440767815c6ba6938468bf6353ee5a")}
SKIP_WHEELS = ("python_xlib", "sympy", "mpmath", "protobuf", "flatbuffers", "packaging")   # для Linux и для обучения моделей
SKIP_CONDA = {"ucrt", "vc", "python_abi", "pip", "tzdata", "ca-certificates"}


def log(*a):
    print("[build]", *a, flush=True)


def download(url, dst):
    if os.path.exists(dst) and os.path.getsize(dst) > 0:
        return dst
    log("скачиваю", url)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp = dst + ".part"
    with urllib.request.urlopen(url, timeout=600) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)
    os.replace(tmp, dst)
    return dst


def app_version():
    src = open(os.path.join(ROOT, "src", "dm_hotkey.py"), encoding="utf-8").read()
    m = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', src, re.M)
    if not m:
        sys.exit("Не найдена APP_VERSION в src/dm_hotkey.py")
    return m.group(1)


# ---------------------- conda-forge: Python + Tcl/Tk ----------------------
def _ver(s):
    from packaging.version import Version, InvalidVersion
    try:
        return Version(s.replace("_", "."))
    except InvalidVersion:
        return Version("0")


def _match(ver, spec):
    """Упрощённая проверка conda-ограничения версии (>=, <, ==, x.*, перечисления через | и ,)."""
    if not spec:
        return True
    for alt in spec.split("|"):
        ok = True
        for c in alt.split(","):
            c = c.strip()
            m = re.match(r"(>=|<=|==|!=|>|<)?(.+)", c)
            op, val = m.group(1), m.group(2)
            if op is None:
                base = val[:-2] if val.endswith(".*") else val.rstrip("*")
                ok &= ver == base or ver.startswith(base + ".") or ("*" in val and ver.startswith(base))
            else:
                b = val[:-2] if val.endswith("a0") else val.rstrip(".*")
                a, b = _ver(ver), _ver(b)
                ok &= {">=": a >= b, "<=": a <= b, "==": a == b, "!=": a != b, ">": a > b, "<": a < b}[op]
        if ok:
            return True
    return False


def resolve_conda(cache):
    import zstandard
    rd = download(f"{CONDA}/repodata.json.zst", os.path.join(cache, "repodata.json.zst"))
    log("читаю индекс conda-forge")
    with open(rd, "rb") as f:
        data = json.loads(zstandard.ZstdDecompressor().stream_reader(f).read())
    pk = {**data.get("packages", {}), **data.get("packages.conda", {})}
    byname = {}
    for fn, v in pk.items():
        byname.setdefault(v["name"], []).append((fn, v))
    want = {}

    def resolve(name, spec="", build=None):
        if name in SKIP_CONDA or name.startswith("__") or name in want:
            return
        c = [(fn, v) for fn, v in byname.get(name, [])
             if _match(v["version"], spec) and (build is None or v["build"] == build)]
        if name == "python":
            c = [x for x in c if "cpython" in x[1]["build"]]
        if not c:
            sys.exit(f"conda-forge: не найден пакет {name} {spec} {build or ''}")
        c.sort(key=lambda x: (_ver(x[1]["version"]), x[1].get("timestamp", 0)))
        fn, v = c[-1]
        want[name] = fn
        for dep in v["depends"]:
            p = dep.split()
            resolve(p[0], p[1] if len(p) > 1 else "", p[2] if len(p) > 2 else None)

    resolve("python", PY_SERIES + ".*")
    for n, fn in sorted(want.items()):
        log(f"  {n:<16} {fn}")
    return want


def extract_conda(want, cache, dst):
    import zstandard
    for fn in want.values():
        p = download(f"{CONDA}/{fn}", os.path.join(cache, "pkgs", fn))
        if fn.endswith(".conda"):
            z = zipfile.ZipFile(p)
            for nm in z.namelist():
                if nm.startswith("pkg-") and nm.endswith(".tar.zst"):
                    stream = zstandard.ZstdDecompressor().stream_reader(io.BytesIO(z.read(nm)))
                    with tarfile.open(fileobj=stream, mode="r|") as t:
                        _safe_extract(t, dst)
        else:
            with tarfile.open(p, "r:bz2") as t:
                _safe_extract(t, dst)


def _safe_extract(t, dst):
    if sys.version_info >= (3, 12):
        t.extractall(dst, filter="data")
    else:
        t.extractall(dst)


def trim_runtime(rt):
    """Убираем то, что программе не нужно: −60 МБ."""
    for pat in ["**/*.pdb", "**/__pycache__"]:
        for p in glob.glob(os.path.join(rt, pat), recursive=True):
            shutil.rmtree(p, ignore_errors=True) if os.path.isdir(p) else os.remove(p)
    for d in ["include", "libs", "Tools", "Scripts", "etc", "conda-meta", "Library/include", "Library/share",
              "Library/lib/cmake", "Library/lib/pkgconfig", "Lib/test", "Lib/idlelib", "Lib/lib2to3",
              "Lib/ensurepip", "Lib/turtledemo", "Lib/tkinter/test", "Lib/unittest/test", "Lib/venv"]:
        shutil.rmtree(os.path.join(rt, d), ignore_errors=True)
    for p in glob.glob(os.path.join(rt, "Lib", "site-packages", "pip*")):
        shutil.rmtree(p, ignore_errors=True)
    for pat in ["Library/lib/*.lib", "Library/lib/*.sh", "Library/bin/openssl.exe", "Library/bin/c_rehash.pl",
                "Library/bin/tclsh*.exe", "Library/bin/wish*.exe", "DLLs/_test*.pyd", "DLLs/_ctypes_test.pyd"]:
        for p in glob.glob(os.path.join(rt, pat)):
            os.remove(p)


# ---------------------- PyPI: колёса под Windows ----------------------
def install_wheels(cache, rt):
    wd = os.path.join(cache, "wheels")
    os.makedirs(wd, exist_ok=True)
    log("скачиваю колёса под win_amd64 / cp312")
    subprocess.run([sys.executable, "-m", "pip", "download", "-q", "--disable-pip-version-check",
                    "--platform", "win_amd64", "--python-version", PY_SERIES, "--implementation", "cp",
                    "--abi", "cp" + PY_SERIES.replace(".", ""), "--only-binary=:all:", "-d", wd, *WHEELS],
                   check=True)
    sp = os.path.join(rt, "Lib", "site-packages")
    for w in sorted(glob.glob(os.path.join(wd, "*.whl"))):
        if any(s in os.path.basename(w) for s in SKIP_WHEELS):
            continue
        log("  ", os.path.basename(w))
        with zipfile.ZipFile(w) as z:
            for nm in z.namelist():
                if nm.endswith("/"):
                    continue
                parts = nm.split("/")
                if parts[0].endswith(".data"):           # wheel/*.data/purelib|platlib/...
                    if len(parts) > 2 and parts[1] in ("purelib", "platlib"):
                        rel = parts[2:]
                    else:
                        continue
                else:
                    rel = parts
                out = os.path.join(sp, *rel)
                os.makedirs(os.path.dirname(out), exist_ok=True)
                with open(out, "wb") as f:
                    f.write(z.read(nm))


def trim_wheels(rt):
    """Из numpy и onnxruntime — только то, что нужно для работы: без тестов, обучения и заголовков."""
    sp = os.path.join(rt, "Lib", "site-packages")
    for d in ["onnxruntime/transformers", "onnxruntime/quantization", "onnxruntime/tools", "onnxruntime/datasets",
              "onnxruntime/backend", "numpy/_core/include", "numpy/_core/lib", "numpy/f2py", "numpy/random/lib"]:
        shutil.rmtree(os.path.join(sp, d), ignore_errors=True)
    for p in glob.glob(os.path.join(sp, "numpy", "**", "tests"), recursive=True):
        shutil.rmtree(p, ignore_errors=True)


def fetch_models(cache, dst):
    os.makedirs(dst, exist_ok=True)
    for name, (url, sha) in OCR_MODELS.items():
        p = download(url, os.path.join(cache, "ocr-models", name))
        with open(p, "rb") as f:
            if hashlib.sha256(f.read()).hexdigest() != sha:
                os.remove(p)
                sys.exit(f"контрольная сумма не сошлась: {name}")
        shutil.copy2(p, os.path.join(dst, name))


# ---------------------- NSIS ----------------------
def find_makensis():
    for c in [shutil.which("makensis"), r"C:\Program Files (x86)\NSIS\makensis.exe", r"C:\Program Files\NSIS\makensis.exe"]:
        if c and os.path.exists(c):
            return c
    sys.exit("Не найден makensis. Linux: sudo apt install nsis; Windows: winget install NSIS.NSIS")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cache", default=os.path.join(ROOT, "build", "cache"), help="кэш скачанных пакетов")
    ap.add_argument("--out", default=os.path.join(ROOT, "dist"), help="куда положить Setup.exe")
    ap.add_argument("--keep-stage", action="store_true", help="не пересобирать среду, если уже есть")
    args = ap.parse_args()

    version = app_version()
    stage = os.path.join(ROOT, "build", "stage")
    rt = os.path.join(stage, "runtime")
    log("версия", version)

    if not (args.keep_stage and os.path.exists(os.path.join(rt, "python312.dll"))):
        shutil.rmtree(rt, ignore_errors=True)
        os.makedirs(rt)
        extract_conda(resolve_conda(args.cache), args.cache, rt)
        trim_runtime(rt)
        install_wheels(args.cache, rt)
        trim_wheels(rt)
        fetch_models(args.cache, os.path.join(rt, "Lib", "ocr-models"))
        shutil.copy2(os.path.join(rt, "pythonw.exe"), os.path.join(rt, "DataMatrixScanner.exe"))
    size = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(rt) for f in fs)
    log(f"среда выполнения: {size / 1e6:.0f} МБ")

    os.makedirs(args.out, exist_ok=True)
    inst = os.path.join(ROOT, "installer")
    cmd = [find_makensis(), "-V2", f"-DVERSION={version}", f"-DSTAGE={stage}",
           f"-DSRC={os.path.join(ROOT, 'src')}", f"-DASSETS={os.path.join(inst, 'assets')}",
           f"-DOUTDIR={os.path.abspath(args.out)}", os.path.join(inst, "setup.nsi")]
    log("NSIS:", " ".join(cmd[1:3]))
    subprocess.run(cmd, check=True)
    out = os.path.join(args.out, f"DataMatrixScanner-Setup-{version}.exe")
    log(f"готово: {out} ({os.path.getsize(out) / 1e6:.1f} МБ)")


if __name__ == "__main__":
    main()
