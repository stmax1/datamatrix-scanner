#!/usr/bin/env python3
"""
Значок и картинки установщика из make_icon() программы: icon.ico, header.bmp, wizard.bmp.
Запускать на Windows (шрифт Segoe UI), если значок изменился:  python tools/make_icons.py
"""
import os
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from dm_hotkey import make_icon  # noqa: E402

OUT = os.path.join(ROOT, "installer", "assets")


def main():
    sizes = (256, 128, 64, 48, 32, 24, 16)
    ims = [make_icon(z) for z in sizes]
    ims[0].save(os.path.join(OUT, "icon.ico"), sizes=[(z, z) for z in sizes], append_images=ims[1:])
    head = Image.new("RGB", (150, 57), "white")
    ico = make_icon(45, small=False)
    head.paste(ico, (100, 6), ico)
    head.save(os.path.join(OUT, "header.bmp"))
    ramp = Image.linear_gradient("L").resize((164, 314))
    wiz = Image.composite(Image.new("RGB", ramp.size, "#0a5f6e"), Image.new("RGB", ramp.size, "#00a586"), ramp)
    ico = make_icon(92)
    wiz.paste(ico, (36, 78), ico)
    d = ImageDraw.Draw(wiz)
    font = ImageFont.truetype("segoeuib.ttf", 18)
    for i, line in enumerate(("Сканер", "DataMatrix")):
        d.text((82, 200 + 24 * i), line, font=font, fill="white", anchor="mm")
    wiz.save(os.path.join(OUT, "wizard.bmp"))


if __name__ == "__main__":
    main()
