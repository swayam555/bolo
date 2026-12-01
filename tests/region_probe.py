"""Mean per-channel difference (0..255) between the same rectangle of two PNGs: region_probe.py A B x y w h"""
import sys

import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf  # noqa: E402

a, b = (GdkPixbuf.Pixbuf.new_from_file(p) for p in sys.argv[1:3])
x0, y0, w, h = map(int, sys.argv[3:7])
x0, y0 = max(0, x0), max(0, y0)
assert (a.get_width(), a.get_height()) == (b.get_width(), b.get_height()), "screenshots differ in size"
pa, pb = a.get_pixels(), b.get_pixels()
n, ra, rb = a.get_n_channels(), a.get_rowstride(), b.get_rowstride()
tot = cnt = 0
for y in range(y0, min(y0 + h, a.get_height())):
    for x in range(x0, min(x0 + w, a.get_width())):
        for c in range(3):
            tot += abs(pa[y * ra + x * n + c] - pb[y * rb + x * n + c])
            cnt += 1
print(f"{tot / max(cnt, 1):.2f}")
