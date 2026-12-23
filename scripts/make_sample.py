"""Draw a realistic restaurant bill to use as the demo receipt.

Generated (not a photo of a real bill) so the repo holds no one's personal
data. A little rotation, blur and noise make the OCR work for it.
"""
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "backend/app/sample_receipt.png")

ITEMS = [("Paneer Tikka", 1, 280.00), ("Butter Naan", 4, 60.00), ("Dal Makhani", 1, 240.00),
         ("Chicken Biryani", 2, 320.00), ("Masala Dosa", 1, 150.00), ("Sweet Lassi", 3, 90.00),
         ("Gulab Jamun", 2, 80.00)]


def font(size, bold=False):
    for name in (["DejaVuSansMono-Bold.ttf"] if bold else []) + ["DejaVuSansMono.ttf", "LiberationMono-Regular.ttf"]:
        for d in ("/usr/share/fonts/truetype/dejavu/", "/usr/share/fonts/truetype/liberation/", ""):
            try:
                return ImageFont.truetype(d + name, size)
            except OSError:
                pass
    return ImageFont.load_default(size)


def main():
    random.seed(7)
    W, line = 620, 34
    f, fb = font(22), font(24, True)
    sub = sum(q * p for _, q, p in ITEMS)
    svc = round(sub * 0.05, 2)
    cgst = sgst = round(sub * 0.025, 2)
    total = sub + svc + cgst + sgst
    rows = [("c", "SPICE ROUTE KITCHEN", fb), ("c", "12 MG Road, Bengaluru", f), ("c", "Tel 080-4000-1234", f),
            ("l", "Bill No: 4521      Table: 7", f), ("l", "Date: 21/12/2026  Time: 21:14", f), ("rule",),
            ("l", "Item              Qty    Amount", f), ("rule",)]
    for name, q, p in ITEMS:
        rows.append(("row", f"{name:<18}{q:>3}", f"{q * p:,.2f}"))
    rows += [("rule",), ("row", "Sub Total", f"{sub:,.2f}"), ("row", "Service Charge 5%", f"{svc:,.2f}"),
             ("row", "CGST 2.5%", f"{cgst:,.2f}"), ("row", "SGST 2.5%", f"{sgst:,.2f}"), ("rule",),
             ("rowb", "Grand Total", f"{total:,.2f}"), ("rule",), ("c", "Thank you! Visit again", f)]
    H = 60 + line * len(rows) + 40
    img = Image.new("L", (W, H), 250)
    d = ImageDraw.Draw(img)
    y = 40
    for r in rows:
        if r[0] == "rule":
            d.text((30, y), "-" * 42, font=f, fill=40)
        elif r[0] == "c":
            w = d.textlength(r[1], font=r[2])
            d.text(((W - w) / 2, y), r[1], font=r[2], fill=20)
        elif r[0] == "l":
            d.text((30, y), r[1], font=r[2], fill=20)
        else:
            fo = fb if r[0] == "rowb" else f
            d.text((30, y), r[1], font=fo, fill=20)
            d.text((W - 30 - d.textlength(r[2], font=fo), y), r[2], font=fo, fill=20)
        y += line
    img = img.rotate(1.2, expand=True, fillcolor=235, resample=Image.BICUBIC)
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    px = img.load()
    for _ in range(img.size[0] * img.size[1] // 60):
        x, yy = random.randrange(img.size[0]), random.randrange(img.size[1])
        px[x, yy] = max(0, px[x, yy] - random.randint(20, 70))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(OUT)
    print(OUT, img.size, "total", total)


if __name__ == "__main__":
    main()
