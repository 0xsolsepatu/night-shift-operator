#!/usr/bin/env python3
"""Night Shift Operator: retro-futuristic mission patch.

Pure standard library. Draws one 1024x1024 PNG to /output/entry.png
(falling back to ./entry.png when /output is not writable, for local runs).
The emblem: a headset-wearing robot operator under a crescent moon, ringed
by an orbit swoosh, inside a stitched cream mission-patch band lettered
NIGHT SHIFT / OPERATOR with an ON WATCH badge. Flat mid-century screen-print
palette, bold silhouettes, readable at sleeve-patch size.
"""

import math
import os
import struct
import zlib

SS = 2                 # supersampling factor
SIZE = 1024            # final image is SIZE x SIZE
W = SIZE * SS          # internal raster

# --- palette: deep night navy, warm cream, signal red, amber, teal ---
INK = (6, 16, 31)        # page ground, near-black navy
NAVY = (13, 43, 77)      # patch field
NAVY_DEEP = (8, 26, 48)  # visor / shadow navy
CREAM = (244, 233, 208)  # patch band + robot shell
RED = (216, 64, 38)      # signal red-orange
AMBER = (242, 183, 5)    # lamp amber
TEAL = (42, 157, 143)    # retro teal
TEAL_DARK = (23, 94, 96)

buf = bytearray(bytes(INK) * (W * W))


def _span(y, x0, x1, color):
    """Fill one horizontal run in internal (supersampled) pixels."""
    if y < 0 or y >= W:
        return
    x0 = max(0, int(math.ceil(x0)))
    x1 = min(W - 1, int(math.floor(x1)))
    if x1 < x0:
        return
    start = (y * W + x0) * 3
    buf[start:start + (x1 - x0 + 1) * 3] = bytes(color) * (x1 - x0 + 1)


def rect(x0, y0, x1, y1, color, clip=None):
    for yy in range(int(y0 * SS), int(y1 * SS) + 1):
        a, b = x0 * SS, x1 * SS
        if clip is not None:
            cx, cy, r = clip
            dy = yy / SS - cy
            if abs(dy) > r:
                continue
            half = math.sqrt(r * r - dy * dy)
            a = max(a, (cx - half) * SS)
            b = min(b, (cx + half) * SS)
        _span(yy, a, b, color)


def circle(cx, cy, r, color, clip=None):
    for yy in range(int((cy - r) * SS), int((cy + r) * SS) + 1):
        dy = yy / SS - cy
        if abs(dy) > r:
            continue
        half = math.sqrt(r * r - dy * dy)
        a, b = (cx - half) * SS, (cx + half) * SS
        if clip is not None:
            ccx, ccy, cr = clip
            cdy = yy / SS - ccy
            if abs(cdy) > cr:
                continue
            chalf = math.sqrt(cr * cr - cdy * cdy)
            a = max(a, (ccx - chalf) * SS)
            b = min(b, (ccx + chalf) * SS)
        _span(yy, a, b, color)


def ring(cx, cy, r_out, r_in, color):
    for yy in range(int((cy - r_out) * SS), int((cy + r_out) * SS) + 1):
        dy = yy / SS - cy
        if abs(dy) > r_out:
            continue
        half = math.sqrt(r_out * r_out - dy * dy)
        if abs(dy) >= r_in:
            _span(yy, (cx - half) * SS, (cx + half) * SS, color)
        else:
            ihalf = math.sqrt(r_in * r_in - dy * dy)
            _span(yy, (cx - half) * SS, (cx - ihalf) * SS, color)
            _span(yy, (cx + ihalf) * SS, (cx + half) * SS, color)


def polygon(points, color, clip=None):
    """Scanline-fill a polygon given in final-image coordinates."""
    ys = [p[1] for p in points]
    y_lo, y_hi = int(min(ys) * SS), int(max(ys) * SS)
    n = len(points)
    for yy in range(y_lo, y_hi + 1):
        y = yy / SS
        xs = []
        for i in range(n):
            x1, y1 = points[i]
            x2, y2 = points[(i + 1) % n]
            if (y1 <= y < y2) or (y2 <= y < y1):
                xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            a, b = xs[i] * SS, xs[i + 1] * SS
            if clip is not None:
                cx, cy, r = clip
                dy = y - cy
                if abs(dy) > r:
                    a, b = 1, 0
                else:
                    half = math.sqrt(r * r - dy * dy)
                    a = max(a, (cx - half) * SS)
                    b = min(b, (cx + half) * SS)
            _span(yy, a, b, color)


def capsule(x1, y1, x2, y2, width, color, clip=None):
    """Thick round-capped line segment."""
    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy) or 1.0
    ux, uy = dx / length, dy / length
    px, py = -uy, ux
    r = width / 2.0
    pts = []
    for i in range(9):  # cap around (x2, y2)
        a = math.atan2(py, px) - i * math.pi / 8
        pts.append((x2 + r * math.cos(a), y2 + r * math.sin(a)))
    for i in range(9):  # cap around (x1, y1)
        a = math.atan2(-py, -px) - i * math.pi / 8
        pts.append((x1 + r * math.cos(a), y1 + r * math.sin(a)))
    polygon(pts, color, clip=clip)


def rounded_rect(x0, y0, x1, y1, r, color, clip=None):
    rect(x0 + r, y0, x1 - r, y1, color, clip=clip)
    rect(x0, y0 + r, x1, y1 - r, color, clip=clip)
    for cx, cy in ((x0 + r, y0 + r), (x1 - r, y0 + r),
                   (x0 + r, y1 - r), (x1 - r, y1 - r)):
        circle(cx, cy, r, color, clip=clip)


def arc_band(cx, cy, r, width, a0_deg, a1_deg, color, clip=None):
    """Annular sector between two angles (degrees, 0 = east, CW positive)."""
    steps = max(8, int(abs(a1_deg - a0_deg) / 3))
    outer, inner = [], []
    for i in range(steps + 1):
        a = math.radians(a0_deg + (a1_deg - a0_deg) * i / steps)
        outer.append((cx + (r + width / 2) * math.cos(a),
                      cy + (r + width / 2) * math.sin(a)))
        inner.append((cx + (r - width / 2) * math.cos(a),
                      cy + (r - width / 2) * math.sin(a)))
    polygon(outer + inner[::-1], color, clip=clip)


def ellipse_band(cx, cy, rx, ry, width, rot_deg, t0, t1, color, clip=None):
    """Band following a rotated ellipse, parameter t in radians."""
    rot = math.radians(rot_deg)
    steps = 72
    outer, inner = [], []
    for i in range(steps + 1):
        t = t0 + (t1 - t0) * i / steps
        for lst, sgn in ((outer, 1), (inner, -1)):
            ex = (rx + sgn * width / 2) * math.cos(t)
            ey = (ry + sgn * width / 2) * math.sin(t)
            lst.append((cx + ex * math.cos(rot) - ey * math.sin(rot),
                        cy + ex * math.sin(rot) + ey * math.cos(rot)))
    polygon(outer + inner[::-1], color, clip=clip)


def star4(cx, cy, r, color, clip=None):
    """Four-point sparkle star."""
    w = r * 0.22
    pts = [(cx, cy - r), (cx + w, cy - w), (cx + r, cy), (cx + w, cy + w),
           (cx, cy + r), (cx - w, cy + w), (cx - r, cy), (cx - w, cy - w)]
    polygon(pts, color, clip=clip)


# --- vector lettering: strokes on a 4 x 6 grid, y down ---
GLYPHS = {
    "A": [[(0, 6), (2, 0), (4, 6)], [(0.9, 4), (3.1, 4)]],
    "C": [[(4, 1.1), (2.6, 0), (1.1, 0.4), (0, 1.8), (0, 4.2),
           (1.1, 5.6), (2.6, 6), (4, 4.9)]],
    "E": [[(4, 0), (0, 0), (0, 6), (4, 6)], [(0, 3), (3, 3)]],
    "F": [[(4, 0), (0, 0), (0, 6)], [(0, 3), (3, 3)]],
    "G": [[(4, 1.1), (2.6, 0), (1.1, 0.4), (0, 1.8), (0, 4.2),
           (1.1, 5.6), (2.6, 6), (4, 5), (4, 3.4), (2.4, 3.4)]],
    "H": [[(0, 0), (0, 6)], [(4, 0), (4, 6)], [(0, 3), (4, 3)]],
    "I": [[(2, 0), (2, 6)], [(0.7, 0), (3.3, 0)], [(0.7, 6), (3.3, 6)]],
    "N": [[(0, 6), (0, 0), (4, 6), (4, 0)]],
    "O": [[(1.1, 0), (2.9, 0), (4, 1.4), (4, 4.6), (2.9, 6), (1.1, 6),
           (0, 4.6), (0, 1.4), (1.1, 0)]],
    "P": [[(0, 6), (0, 0), (2.9, 0), (4, 1.1), (4, 2.6), (2.9, 3.6),
           (0, 3.6)]],
    "R": [[(0, 6), (0, 0), (2.9, 0), (4, 1.1), (4, 2.6), (2.9, 3.6),
           (0, 3.6)], [(2.1, 3.6), (4, 6)]],
    "S": [[(4, 1.1), (2.9, 0), (1.1, 0.3), (0, 1.5), (0.7, 2.8),
           (3.3, 3.4), (4, 4.6), (2.9, 5.9), (1, 6), (0, 4.9)]],
    "T": [[(0, 0), (4, 0)], [(2, 0), (2, 6)]],
    "W": [[(0, 0), (1, 6), (2, 2.4), (3, 6), (4, 0)]],
    " ": [],
}


def draw_glyph(ch, place, unit, width, color):
    """place(lx, ly) maps centred glyph coords (units) to image coords."""
    for stroke in GLYPHS[ch]:
        pts = [place(x - 2.0, y - 3.0) for x, y in stroke]
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            capsule(x1, y1, x2, y2, width, color)


def arc_text(text, cx, cy, radius, height, color, bottom=False):
    unit = height / 6.0
    advance = 5.4 * unit                      # glyph width + tracking
    step = advance / radius                   # radians per character
    total = step * (len(text) - 1)
    width = unit * 1.05
    for i, ch in enumerate(text):
        if bottom:
            a = math.pi / 2 + total / 2 - i * step
        else:
            a = -math.pi / 2 - total / 2 + i * step
        radial = (math.cos(a), math.sin(a))
        base = (cx + radius * radial[0], cy + radius * radial[1])
        if bottom:
            read = (math.sin(a), -math.cos(a))     # left-to-right at bottom
            up = (-radial[0], -radial[1])          # toward patch centre
        else:
            read = (-math.sin(a), math.cos(a))
            up = radial                            # away from centre

        def place(lx, ly, base=base, read=read, up=up):
            return (base[0] + (lx * read[0] - ly * up[0]) * unit,
                    base[1] + (lx * read[1] - ly * up[1]) * unit)

        draw_glyph(ch, place, unit, width, color)


def straight_text(text, cx, cy, height, color):
    unit = height / 6.0
    advance = 5.4 * unit
    x_start = cx - advance * (len(text) - 1) / 2
    width = unit * 1.05
    for i, ch in enumerate(text):
        gx = x_start + i * advance

        def place(lx, ly, gx=gx):
            return (gx + lx * unit, cy + ly * unit)

        draw_glyph(ch, place, unit, width, color)


def draw():
    cx = cy = SIZE / 2

    # sparse stars on the dark ground, outside the patch
    for x, y, r, col in ((70, 120, 5, CREAM), (150, 60, 4, TEAL),
                         (930, 90, 5, CREAM), (960, 210, 4, AMBER),
                         (60, 880, 4, TEAL), (120, 955, 5, CREAM),
                         (905, 940, 5, CREAM), (965, 830, 4, TEAL),
                         (45, 470, 4, AMBER), (980, 520, 4, CREAM)):
        circle(x, y, r, col)

    # --- patch body: red edge, cream lettering band, navy field ---
    circle(cx, cy, 472, RED)
    circle(cx, cy, 456, CREAM)
    # stitch dashes around the red edge
    for i in range(72):
        a = i * 2 * math.pi / 72
        x, y = cx + 464 * math.cos(a), cy + 464 * math.sin(a)
        tx, ty = -math.sin(a), math.cos(a)
        capsule(x - 7 * tx, y - 7 * ty, x + 7 * tx, y + 7 * ty, 5, CREAM)
    circle(cx, cy, 388, NAVY)
    ring(cx, cy, 388, 378, RED)

    # lettering on the cream band
    arc_text("NIGHT SHIFT", cx, cy, 422, 56, NAVY_DEEP)
    arc_text("OPERATOR", cx, cy, 420, 54, NAVY_DEEP, bottom=True)
    star4(cx - 422, cy, 26, RED)
    star4(cx + 422, cy, 26, RED)

    inner = (cx, cy, 378)  # clip for everything inside the field

    # retro horizon stripes low in the field, behind the shoulders
    rect(134, 668, 890, 700, TEAL, clip=inner)
    rect(134, 706, 890, 724, AMBER, clip=inner)
    rect(134, 730, 890, 756, RED, clip=inner)
    rect(134, 762, 890, 890, NAVY_DEEP, clip=inner)

    # stars + crescent moon in the field
    for x, y, r in ((250, 300, 17), (315, 215, 12), (770, 480, 13),
                    (240, 500, 11), (705, 205, 11)):
        star4(x, y, r, CREAM, clip=inner)
    for x, y in ((285, 410), (745, 585), (660, 160), (350, 165)):
        circle(x, y, 6, AMBER, clip=inner)
    circle(682, 318, 64, CREAM, clip=inner)          # moon disc
    circle(716, 292, 56, NAVY, clip=inner)           # bite -> crescent

    # orbit swoosh behind the operator, satellite riding it upper-left
    ellipse_band(cx, 528, 322, 108, 15, -16, 0, 2 * math.pi, AMBER,
                 clip=inner)
    sat_a = math.radians(215)
    rot = math.radians(-16)
    ex, ey = 322 * math.cos(sat_a), 108 * math.sin(sat_a)
    sx = cx + ex * math.cos(rot) - ey * math.sin(rot)
    sy = 528 + ex * math.sin(rot) + ey * math.cos(rot)
    circle(sx, sy, 21, RED, clip=inner)
    ring(sx, sy, 21, 14, CREAM)

    # --- shoulders / uniform ---
    polygon([(368, 900), (398, 688), (462, 640), (562, 640), (626, 688),
             (656, 900)], TEAL_DARK, clip=inner)
    polygon([(462, 640), (562, 640), (512, 724)], CREAM, clip=inner)
    capsule(430, 712, 470, 712, 13, AMBER, clip=inner)   # rank bars
    capsule(430, 738, 470, 738, 13, AMBER, clip=inner)
    capsule(554, 712, 594, 712, 13, AMBER, clip=inner)
    capsule(554, 738, 594, 738, 13, AMBER, clip=inner)

    circle(512, 748, 17, RED, clip=inner)          # chest status lamp
    ring(512, 748, 17, 11, CREAM)

    # --- robot head ---
    capsule(cx, 392, cx, 312, 17, CREAM)             # antenna mast
    circle(cx, 294, 23, RED)                         # beacon
    circle(cx - 7, 286, 7, CREAM)                    # beacon glint
    rounded_rect(372, 388, 652, 652, 92, CREAM)      # shell
    # headset band over the shell
    arc_band(cx, 522, 196, 30, 181, 359, RED, clip=inner)
    rounded_rect(330, 478, 386, 592, 26, RED)        # ear cups
    rounded_rect(638, 478, 694, 592, 26, RED)
    circle(358, 535, 15, AMBER)
    circle(666, 535, 15, AMBER)
    # visor
    rounded_rect(404, 430, 620, 578, 66, NAVY_DEEP)
    # eyes: two amber lamps
    circle(466, 498, 27, AMBER)
    circle(558, 498, 27, AMBER)
    circle(457, 489, 8, CREAM)
    circle(549, 489, 8, CREAM)
    # voice waveform across the lower visor
    for i, h in enumerate((16, 30, 44, 30, 16)):
        x = 512 + (i - 2) * 34
        capsule(x, 552 - h / 2, x, 552 + h / 2, 13, TEAL)
    # chin vent
    capsule(478, 618, 546, 618, 12, NAVY)
    # headset microphone boom to the chin
    capsule(666, 578, 606, 640, 15, NAVY_DEEP)
    circle(600, 644, 17, RED)
    circle(594, 638, 5, CREAM)

    # orbit stays behind the operator so the chin, mic and badge stay clean

    # --- ON WATCH badge ---
    rounded_rect(366, 790, 658, 858, 34, RED)
    straight_text("ON WATCH", cx, 824, 36, CREAM)


def write_png(path):
    # box-downsample the supersampled raster to SIZE x SIZE
    rows = []
    for y in range(SIZE):
        row = bytearray()
        base0 = (2 * y) * W * 3
        base1 = (2 * y + 1) * W * 3
        for x in range(SIZE):
            i0 = base0 + 6 * x
            i1 = base1 + 6 * x
            for c in range(3):
                row.append((buf[i0 + c] + buf[i0 + 3 + c] +
                            buf[i1 + c] + buf[i1 + 3 + c] + 2) // 4)
        rows.append(b"\x00" + bytes(row))
    raw = b"".join(rows)

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


def main():
    draw()
    out = "/output/entry.png"
    try:
        os.makedirs("/output", exist_ok=True)
        size = write_png(out)
    except OSError:
        out = os.path.join(os.getcwd(), "entry.png")
        size = write_png(out)
    print(f"wrote {out} {SIZE}x{SIZE} {size} bytes")


if __name__ == "__main__":
    main()
