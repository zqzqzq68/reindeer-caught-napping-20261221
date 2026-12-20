#!/usr/bin/env python3
"""Draw one wordless picture: Santa's reindeer asleep on Christmas Eve.

Pure standard library. Renders at twice the final size and box-downsamples
for smooth edges, then writes a 1024x1024 PNG to /output/entry.png
(or ./entry.png when /output is not available, for local preview).
"""
import math
import os
import struct
import zlib

W = 1024
SS = 2
CW = W * SS
CH = W * SS


def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


class Canvas:
    def __init__(self):
        self.rows = [bytearray(CW * 3) for _ in range(CH)]

    def put(self, x, y, color):
        if 0 <= x < CW and 0 <= y < CH:
            row = self.rows[y]
            i = x * 3
            row[i] = color[0]
            row[i + 1] = color[1]
            row[i + 2] = color[2]

    def blend(self, x, y, color, alpha):
        if 0 <= x < CW and 0 <= y < CH:
            row = self.rows[y]
            i = x * 3
            inv = 1.0 - alpha
            row[i] = int(row[i] * inv + color[0] * alpha)
            row[i + 1] = int(row[i + 1] * inv + color[1] * alpha)
            row[i + 2] = int(row[i + 2] * inv + color[2] * alpha)

    def gradient(self, top, mid, bottom, split=0.62):
        for y in range(CH):
            t = y / (CH - 1)
            if t < split:
                c = mix(top, mid, t / split)
            else:
                c = mix(mid, bottom, (t - split) / (1.0 - split))
            self.rows[y][:] = bytes(c) * CW

    def ellipse(self, cx, cy, rx, ry, color, rot=0.0, alpha=1.0):
        cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
        reach = max(rx, ry) + 2
        cosr = math.cos(rot)
        sinr = math.sin(rot)
        x0 = max(0, int(cx - reach))
        x1 = min(CW - 1, int(cx + reach))
        y0 = max(0, int(cy - reach))
        y1 = min(CH - 1, int(cy + reach))
        # Per-row interval: (a*dx + b)^2 + (c*dx + d)^2 <= 1 is quadratic.
        a = cosr / rx
        bcoef = -sinr / ry
        solid = bytes(color)
        for y in range(y0, y1 + 1):
            dy = y - cy
            b = dy * sinr / rx
            d = dy * cosr / ry
            qa = a * a + bcoef * bcoef
            qb = 2.0 * (a * b + bcoef * d)
            qc = b * b + d * d - 1.0
            disc = qb * qb - 4.0 * qa * qc
            if disc < 0:
                continue
            root = math.sqrt(disc)
            lo = int(math.ceil(cx + (-qb - root) / (2.0 * qa)))
            hi = int(math.floor(cx + (-qb + root) / (2.0 * qa)))
            lo = max(0, lo)
            hi = min(CW - 1, hi)
            if hi < lo:
                continue
            if alpha >= 1.0:
                self.rows[y][lo * 3:(hi + 1) * 3] = solid * (hi - lo + 1)
            else:
                for x in range(lo, hi + 1):
                    self.blend(x, y, color, alpha)

    def circle(self, cx, cy, r, color, alpha=1.0):
        self.ellipse(cx, cy, r, r, color, 0.0, alpha)

    def polygon(self, points, color, alpha=1.0):
        pts = [(x * SS, y * SS) for x, y in points]
        ys = [p[1] for p in pts]
        y0 = max(0, int(min(ys)))
        y1 = min(CH - 1, int(max(ys)))
        n = len(pts)
        for y in range(y0, y1 + 1):
            scan = y + 0.5
            nodes = []
            for i in range(n):
                x_a, y_a = pts[i]
                x_b, y_b = pts[(i + 1) % n]
                if (y_a <= scan < y_b) or (y_b <= scan < y_a):
                    t = (scan - y_a) / (y_b - y_a)
                    nodes.append(x_a + t * (x_b - x_a))
            nodes.sort()
            for k in range(0, len(nodes) - 1, 2):
                xa = max(0, int(nodes[k]))
                xb = min(CW - 1, int(nodes[k + 1]))
                if xb < xa:
                    continue
                if alpha >= 1.0:
                    self.rows[y][xa * 3:(xb + 1) * 3] = (
                        bytes(color) * (xb - xa + 1))
                else:
                    for x in range(xa, xb + 1):
                        self.blend(x, y, color, alpha)

    def capsule(self, x1, y1, x2, y2, width, color, alpha=1.0):
        x1, y1, x2, y2 = x1 * SS, y1 * SS, x2 * SS, y2 * SS
        r = width * SS / 2.0
        dx = x2 - x1
        dy = y2 - y1
        length2 = dx * dx + dy * dy or 1.0
        xa = max(0, int(min(x1, x2) - r - 1))
        xb = min(CW - 1, int(max(x1, x2) + r + 1))
        ya = max(0, int(min(y1, y2) - r - 1))
        yb = min(CH - 1, int(max(y1, y2) + r + 1))
        for y in range(ya, yb + 1):
            for x in range(xa, xb + 1):
                t = ((x - x1) * dx + (y - y1) * dy) / length2
                t = max(0.0, min(1.0, t))
                px = x1 + t * dx
                py = y1 + t * dy
                if (x - px) ** 2 + (y - py) ** 2 <= r * r:
                    if alpha >= 1.0:
                        self.put(x, y, color)
                    else:
                        self.blend(x, y, color, alpha)

    def polyline(self, points, width, color, alpha=1.0):
        for i in range(len(points) - 1):
            self.capsule(points[i][0], points[i][1],
                         points[i + 1][0], points[i + 1][1],
                         width, color, alpha)

    def arc(self, cx, cy, rx, ry, start_deg, end_deg, width, color,
            alpha=1.0):
        steps = max(8, int(abs(end_deg - start_deg) / 4))
        prev = None
        for i in range(steps + 1):
            a = math.radians(start_deg + (end_deg - start_deg) * i / steps)
            p = (cx + rx * math.cos(a), cy + ry * math.sin(a))
            if prev is not None:
                self.capsule(prev[0], prev[1], p[0], p[1], width, color,
                             alpha)
            prev = p

    def sparkle(self, cx, cy, r, color):
        self.capsule(cx - r, cy, cx + r, cy, 3, color)
        self.capsule(cx, cy - r, cx, cy + r, 3, color)
        self.circle(cx, cy, 3.5, color)


# Palette
NAVY = (16, 24, 66)
INDIGO = (38, 44, 104)
PLUM = (74, 52, 110)
SNOW = (238, 244, 252)
SNOW_SHADE = (196, 212, 238)
SNOW_DEEP = (164, 186, 224)
PINE = (18, 58, 54)
PINE_DARK = (12, 40, 44)
TRUNK = (84, 52, 36)
BROWN = (150, 96, 58)
BROWN_DARK = (112, 68, 40)
BROWN_LIGHT = (186, 132, 84)
CREAM = (244, 222, 190)
ANTLER = (214, 178, 128)
RED = (198, 36, 44)
RED_DARK = (148, 24, 36)
RED_LIGHT = (232, 76, 72)
GOLD = (246, 190, 64)
GOLD_DARK = (196, 138, 36)
GREEN = (34, 128, 84)
TEAL = (36, 150, 160)
PINK = (244, 150, 150)
INK = (34, 28, 40)
WHITE = (255, 252, 246)
MOON = (250, 238, 196)
WARM = (255, 196, 92)


def draw_pine(c, x, base, height, color):
    w = height * 0.34
    c.polygon([(x - 9, base), (x + 9, base), (x + 6, base - height * 0.16),
               (x - 6, base - height * 0.16)], TRUNK)
    tiers = 4
    for i in range(tiers):
        t = i / tiers
        tier_w = w * (1.0 - 0.62 * t)
        tier_base = base - height * 0.10 - height * 0.72 * t
        tier_top = tier_base - height * 0.34
        c.polygon([(x - tier_w, tier_base), (x + tier_w, tier_base),
                   (x, tier_top)], color)
        # snow resting on each tier edge
        c.capsule(x - tier_w * 0.72, tier_base - height * 0.055,
                  x - tier_w * 0.18, tier_base - height * 0.16,
                  7, SNOW, 0.85)
        c.capsule(x + tier_w * 0.20, tier_base - height * 0.15,
                  x + tier_w * 0.68, tier_base - height * 0.05,
                  7, SNOW, 0.85)


def draw_background(c):
    c.gradient(NAVY, INDIGO, PLUM, split=0.55)
    # stars: fixed scatter, denser up top
    seed = 1234567
    for _ in range(170):
        seed = (seed * 1103515245 + 12345) % (2 ** 31)
        x = seed % 1024
        seed = (seed * 1103515245 + 12345) % (2 ** 31)
        y = int((seed % 560) * 0.92)
        seed = (seed * 1103515245 + 12345) % (2 ** 31)
        r = 1.4 + (seed % 10) / 6.0
        c.circle(x, y, r, WHITE, 0.55 + (seed % 40) / 100.0)
    for x, y, r in [(120, 110, 13), (330, 70, 10), (560, 140, 12),
                    (720, 80, 9), (905, 210, 11), (205, 250, 9)]:
        c.sparkle(x, y, r, (255, 244, 205))
    # crescent moon, top right
    c.circle(872, 128, 66, MOON)
    c.circle(872, 128, 86, MOON, 0.12)
    c.circle(838, 108, 58, mix(NAVY, INDIGO, 0.35))
    # far snowy hills
    c.ellipse(150, 760, 430, 150, mix(SNOW_SHADE, INDIGO, 0.35))
    c.ellipse(880, 775, 470, 165, mix(SNOW_SHADE, INDIGO, 0.28))
    # a small warm house far left, chimney smoke curling
    c.polygon([(38, 660), (158, 660), (158, 572), (38, 572)], (96, 58, 66))
    c.polygon([(22, 578), (98, 516), (174, 578)], (70, 40, 54))
    c.capsule(30, 574, 98, 520, 12, SNOW)
    c.capsule(98, 520, 166, 574, 12, SNOW)
    c.polygon([(126, 548), (146, 548), (146, 512), (126, 512)], (80, 50, 58))
    for i, (sx, sy, sr) in enumerate([(138, 492, 12), (152, 466, 16),
                                      (172, 436, 21), (198, 404, 26)]):
        c.circle(sx, sy, sr, WHITE, 0.30 - i * 0.05)
    for wx in (62, 108):
        c.polygon([(wx, 632), (wx + 26, 632), (wx + 26, 598), (wx, 598)],
                  WARM)
        c.capsule(wx + 13, 598, wx + 13, 632, 4, (96, 58, 66))
        c.capsule(wx, 615, wx + 26, 615, 4, (96, 58, 66))
    # pines framing the scene
    draw_pine(c, 66, 742, 330, PINE_DARK)
    draw_pine(c, 150, 730, 235, PINE)
    draw_pine(c, 958, 748, 355, PINE_DARK)
    draw_pine(c, 888, 726, 215, PINE)
    draw_pine(c, 262, 700, 150, PINE_DARK)
    # snowfield
    c.ellipse(512, 1010, 780, 330, SNOW)
    c.ellipse(180, 880, 330, 90, SNOW)
    c.ellipse(860, 895, 360, 95, SNOW)
    # soft blue drifts
    c.ellipse(300, 905, 260, 46, SNOW_SHADE, 0.0, 0.55)
    c.ellipse(790, 940, 300, 52, SNOW_SHADE, 0.0, 0.5)
    c.ellipse(560, 975, 340, 48, SNOW_DEEP, 0.0, 0.35)


def draw_sleigh(c):
    # shadow
    c.ellipse(795, 812, 205, 34, SNOW_DEEP, 0.0, 0.65)
    # gold runners with curled front
    c.polyline([(618, 792), (880, 792), (948, 778), (972, 738),
                (958, 706), (928, 700)], 13, GOLD_DARK)
    c.polyline([(618, 792), (880, 792), (948, 778), (972, 738),
                (958, 706), (928, 700)], 7, GOLD)
    c.capsule(672, 792, 690, 742, 11, GOLD_DARK)
    c.capsule(872, 792, 856, 742, 11, GOLD_DARK)
    # red body: sweeping sleigh shape
    c.polygon([(636, 700), (668, 762), (730, 786), (872, 786),
               (934, 748), (952, 676), (916, 640), (700, 640),
               (648, 662)], RED)
    c.polygon([(636, 700), (668, 762), (730, 786), (872, 786),
               (934, 748), (940, 716), (700, 726), (652, 716)], RED_DARK)
    c.capsule(648, 656, 930, 648, 20, RED_LIGHT)
    c.capsule(648, 650, 930, 642, 9, GOLD)
    # curled prow
    c.arc(938, 652, 40, 40, -90, 200, 17, RED)
    c.circle(938, 612, 15, GOLD)
    # garland swag with baubles on the side
    c.arc(790, 676, 128, 58, 15, 165, 13, GREEN)
    for bx, by, col in [(692, 706, GOLD), (748, 728, TEAL), (806, 734, GOLD),
                        (862, 720, PINK), (902, 692, GOLD)]:
        c.circle(bx, by, 13, col)
        c.circle(bx - 4, by - 4, 4, WHITE, 0.8)
    # bulging gift sack and presents piled in the sleigh
    c.ellipse(742, 596, 86, 74, (122, 78, 52), -0.15)
    c.ellipse(716, 566, 52, 40, (146, 98, 64), -0.3)
    c.capsule(700, 532, 770, 560, 13, GOLD_DARK)
    c.polygon([(800, 648), (884, 648), (884, 566), (800, 566)], TEAL)
    c.capsule(842, 566, 842, 648, 15, GOLD)
    c.capsule(800, 606, 884, 606, 15, GOLD)
    c.ellipse(826, 552, 20, 13, GOLD, -0.6)
    c.ellipse(860, 552, 20, 13, GOLD, 0.6)
    c.polygon([(884, 648), (946, 648), (946, 592), (884, 592)], GREEN)
    c.capsule(915, 592, 915, 648, 12, RED_LIGHT)
    c.capsule(884, 620, 946, 620, 12, RED_LIGHT)
    c.polygon([(662, 648), (724, 648), (724, 596), (662, 596)],
              (150, 92, 170))
    c.capsule(693, 596, 693, 648, 12, WHITE)
    # lantern hanging at the prow, warm glow
    c.circle(968, 700, 44, WARM, 0.22)
    c.polygon([(952, 682), (984, 682), (978, 724), (958, 724)], GOLD_DARK)
    c.polygon([(958, 690), (978, 690), (974, 716), (962, 716)], WARM)
    c.circle(968, 703, 8, WHITE)


class Shifted:
    """Canvas proxy that offsets every y coordinate by a fixed amount."""

    def __init__(self, canvas, dy):
        self.canvas = canvas
        self.dy = dy

    def ellipse(self, cx, cy, rx, ry, color, rot=0.0, alpha=1.0):
        self.canvas.ellipse(cx, cy + self.dy, rx, ry, color, rot, alpha)

    def circle(self, cx, cy, r, color, alpha=1.0):
        self.canvas.circle(cx, cy + self.dy, r, color, alpha)

    def polygon(self, points, color, alpha=1.0):
        self.canvas.polygon([(x, y + self.dy) for x, y in points],
                            color, alpha)

    def capsule(self, x1, y1, x2, y2, width, color, alpha=1.0):
        self.canvas.capsule(x1, y1 + self.dy, x2, y2 + self.dy,
                            width, color, alpha)

    def arc(self, cx, cy, rx, ry, start, end, width, color, alpha=1.0):
        self.canvas.arc(cx, cy + self.dy, rx, ry, start, end,
                        width, color, alpha)


def draw_santa(c):
    # Santa waits in the sleigh, arms folded, raised so his torso shows
    # above the gift pile; the sleigh side hides his lower half.
    c = Shifted(c, -58)
    x = 806
    # seated in the waiting sleigh, lower half behind its side
    # round belly in a red coat
    c.ellipse(x, 566, 78, 92, RED)
    c.capsule(x - 62, 646, x + 62, 646, 20, WHITE)
    c.capsule(x, 492, x, 648, 17, WHITE)
    c.capsule(x - 66, 596, x + 66, 596, 26, INK)
    c.polygon([(x - 20, 582), (x + 20, 582), (x + 20, 612), (x - 20, 612)],
              GOLD)
    c.polygon([(x - 10, 590), (x + 10, 590), (x + 10, 604), (x - 10, 604)],
              INK)
    # folded arms
    c.capsule(x - 74, 520, x + 44, 566, 34, RED_DARK)
    c.capsule(x + 74, 520, x - 44, 566, 34, RED)
    c.circle(x + 52, 568, 17, WHITE)
    c.circle(x - 52, 568, 17, WHITE)
    # head, beard, hat
    c.circle(x, 438, 46, (248, 205, 170))
    c.ellipse(x, 486, 54, 58, WHITE)
    c.ellipse(x - 34, 462, 26, 40, WHITE, 0.25)
    c.ellipse(x + 34, 462, 26, 40, WHITE, -0.25)
    c.ellipse(x, 462, 30, 15, WHITE)
    c.circle(x, 452, 11, PINK)
    c.circle(x - 18, 434, 5, INK)
    c.circle(x + 18, 434, 5, INK)
    c.capsule(x - 30, 420, x - 8, 428, 8, WHITE)   # raised brow
    c.capsule(x + 30, 420, x + 8, 428, 8, WHITE)
    c.polygon([(x - 50, 408), (x + 50, 408), (x + 66, 330), (x + 96, 356),
               (x + 40, 372), (x - 18, 356)], RED)
    c.capsule(x - 52, 410, x + 52, 410, 24, WHITE)
    c.circle(x + 98, 360, 19, WHITE)
    # speechless exasperation: a small puff of breath
    c.circle(x - 66, 452, 13, WHITE, 0.55)
    c.circle(x - 88, 444, 18, WHITE, 0.4)
    c.circle(x - 114, 434, 23, WHITE, 0.28)


def draw_antler(c, base_x, base_y, flip):
    # branching antler, drawn as tapered strokes
    main = [(base_x, base_y),
            (base_x + flip * 26, base_y - 62),
            (base_x + flip * 58, base_y - 118),
            (base_x + flip * 96, base_y - 152)]
    c.polyline(main, 15, ANTLER)
    c.polyline([(base_x + flip * 18, base_y - 44),
                (base_x + flip * 58, base_y - 66),
                (base_x + flip * 84, base_y - 104)], 11, ANTLER)
    c.polyline([(base_x + flip * 44, base_y - 98),
                (base_x + flip * 40, base_y - 148),
                (base_x + flip * 52, base_y - 184)], 10, ANTLER)
    c.polyline([(base_x + flip * 8, base_y - 22),
                (base_x - flip * 26, base_y - 52),
                (base_x - flip * 44, base_y - 92)], 10, ANTLER)


def draw_reindeer(c):
    # The star: sprawled on its side in the snow, fast asleep.
    c.ellipse(400, 824, 300, 42, SNOW_DEEP, 0.0, 0.7)
    # snow pillow under the head
    c.ellipse(212, 792, 128, 44, WHITE)
    c.ellipse(212, 806, 128, 34, SNOW_SHADE, 0.0, 0.6)
    # tail, a cream puff
    c.circle(618, 668, 34, CREAM)
    c.circle(606, 648, 24, WHITE)
    # folded hind leg
    c.capsule(520, 756, 628, 788, 52, BROWN_DARK)
    c.ellipse(648, 790, 34, 20, INK, 0.15)
    # big round body, lying down
    c.ellipse(420, 700, 216, 118, BROWN, -0.06)
    c.ellipse(420, 742, 178, 78, CREAM, -0.04)
    c.ellipse(356, 652, 130, 62, BROWN_LIGHT, -0.18)
    # spots along the back
    for sx, sy, sr in [(300, 636, 17), (366, 618, 13), (438, 624, 15),
                       (500, 648, 12), (268, 668, 12)]:
        c.ellipse(sx, sy, sr, sr * 0.66, CREAM, -0.2, 0.75)
    # front legs stretched out in front, crossed like a pillow
    c.capsule(300, 778, 168, 806, 44, BROWN)
    c.ellipse(148, 808, 32, 19, INK, 0.1)
    c.capsule(330, 800, 210, 830, 42, BROWN_DARK)
    c.ellipse(188, 832, 32, 19, INK, 0.1)
    # neck drooping down to the pillow
    c.capsule(286, 664, 216, 726, 96, BROWN)
    c.capsule(262, 700, 216, 744, 62, CREAM)
    # head resting sideways on the snow pillow
    c.ellipse(196, 726, 86, 66, BROWN, 0.28)
    c.ellipse(140, 758, 52, 38, CREAM, 0.35)
    # muzzle and the famous red nose, glowing softly
    c.circle(104, 778, 40, RED, 0.18)
    c.circle(104, 778, 24, RED)
    c.circle(96, 768, 8, WHITE, 0.85)
    c.arc(140, 790, 26, 16, 15, 130, 6, BROWN_DARK)  # contented smile
    # closed eye: a happy sleeping curve, plus lashes
    c.arc(196, 716, 24, 17, 15, 165, 8, INK)
    c.capsule(176, 728, 166, 740, 6, INK)
    c.capsule(216, 728, 226, 740, 6, INK)
    c.ellipse(228, 752, 22, 13, PINK, 0.2, 0.75)  # rosy cheek
    # ear flopped over
    c.ellipse(252, 676, 42, 20, BROWN_DARK, 0.65)
    c.ellipse(252, 676, 26, 11, PINK, 0.65)
    # antlers, one Santa hat snagged and dangling from a tine
    draw_antler(c, 238, 668, -1)
    draw_antler(c, 272, 660, 1)
    c.polygon([(150, 540), (206, 522), (196, 470), (160, 492)], RED)
    c.capsule(148, 544, 208, 524, 20, WHITE)
    c.circle(196, 466, 17, WHITE)
    # ---- the harness, only half on ----
    # collar around the neck with jingle bells: this part made it on
    c.capsule(268, 630, 316, 716, 30, RED)
    c.capsule(268, 630, 316, 716, 12, RED_LIGHT)
    for bx, by in [(282, 662), (296, 690), (308, 714)]:
        c.circle(bx, by, 14, GOLD)
        c.capsule(bx - 8, by + 6, bx + 8, by + 6, 4, GOLD_DARK)
        c.circle(bx - 4, by - 5, 4, WHITE, 0.85)
    # chest strap buckled around the shoulder: this half is on
    c.arc(428, 702, 118, 108, -78, 78, 30, RED_DARK)
    c.arc(428, 702, 118, 108, -78, 78, 13, RED)
    for bx, by in [(520, 640), (544, 702), (520, 766)]:
        c.circle(bx, by, 13, GOLD)
        c.circle(bx - 4, by - 4, 4, WHITE, 0.85)
    c.polygon([(438, 578), (478, 584), (472, 620), (432, 614)], GOLD)
    c.polygon([(448, 590), (466, 593), (463, 609), (445, 606)], GOLD_DARK)
    # belly strap slipped halfway off, hanging loose down the flank
    c.arc(492, 742, 104, 92, -55, 105, 27, RED_DARK)
    c.arc(492, 742, 104, 92, -55, 105, 11, RED_LIGHT)
    c.capsule(540, 800, 520, 812, 24, RED_DARK)
    c.polygon([(496, 806), (538, 800), (544, 836), (502, 842)], GOLD)
    c.polygon([(510, 814), (528, 812), (530, 828), (512, 830)], SNOW)
    # the loose strap: unbuckled, trailing through the snow to the sleigh
    c.polyline([(536, 826), (600, 850), (664, 838), (706, 792),
                (696, 744)], 19, RED_DARK)
    c.polyline([(536, 826), (600, 850), (664, 838), (706, 792),
                (696, 744)], 8, RED)
    # dangling buckle and bells on the loose end
    c.polygon([(678, 726), (714, 726), (714, 760), (678, 760)], GOLD)
    c.polygon([(688, 736), (704, 736), (704, 750), (688, 750)], SNOW)
    for bx, by in [(634, 850), (584, 846)]:
        c.circle(bx, by, 13, GOLD)
        c.capsule(bx - 7, by + 5, bx + 7, by + 5, 4, GOLD_DARK)
    # drag marks where the strap was pulled through the snow
    c.arc(640, 852, 110, 26, 190, 345, 7, SNOW_DEEP, 0.8)
    c.arc(430, 862, 180, 30, 195, 340, 7, SNOW_DEEP, 0.55)


def draw_dream_and_clock(c):
    # dream bubbles rising from the sleeper's head
    c.circle(162, 640, 11, WHITE, 0.9)
    c.circle(196, 600, 16, WHITE, 0.9)
    # the dream itself: a cloud holding one perfect carrot
    for cx, cy, r in [(268, 512, 40), (322, 488, 50), (378, 508, 42),
                      (326, 532, 46), (278, 538, 34), (372, 538, 34)]:
        c.circle(cx, cy, r, WHITE, 0.96)
    c.polygon([(282, 532), (366, 492), (344, 546)], (244, 128, 44))
    c.capsule(306, 520, 326, 510, 6, (196, 92, 28))
    c.capsule(324, 532, 342, 522, 6, (196, 92, 28))
    c.polyline([(366, 492), (394, 458)], 12, GREEN)
    c.polyline([(366, 492), (408, 480)], 12, GREEN)
    c.polyline([(366, 492), (390, 518)], 11, GREEN)
    # alarm clock in the snow, bells up, ignored completely
    c.ellipse(96, 886, 52, 16, SNOW_DEEP, 0.0, 0.7)
    c.capsule(72, 866, 58, 892, 10, GOLD_DARK)
    c.capsule(120, 866, 134, 892, 10, GOLD_DARK)
    c.circle(96, 836, 46, GOLD)
    c.circle(96, 836, 38, WHITE)
    for ang in range(0, 360, 30):
        a = math.radians(ang)
        c.circle(96 + 30 * math.cos(a), 836 + 30 * math.sin(a), 3.4, INK)
    c.capsule(96, 836, 96, 812, 8, INK)
    c.capsule(96, 836, 118, 848, 8, INK)
    c.circle(96, 836, 6, RED)
    c.ellipse(58, 796, 22, 15, GOLD, -0.6)
    c.ellipse(134, 796, 22, 15, GOLD, 0.6)
    c.capsule(72, 806, 84, 820, 8, GOLD_DARK)
    c.capsule(120, 806, 108, 820, 8, GOLD_DARK)
    # little motion arcs: the bells are ringing, nobody cares
    c.arc(96, 836, 62, 62, 205, 250, 6, GOLD_DARK, 0.85)
    c.arc(96, 836, 62, 62, 290, 335, 6, GOLD_DARK, 0.85)


def draw_foreground(c):
    # falling snow, a few big soft flakes in front
    seed = 987654
    for _ in range(90):
        seed = (seed * 1103515245 + 12345) % (2 ** 31)
        x = seed % 1024
        seed = (seed * 1103515245 + 12345) % (2 ** 31)
        y = seed % 1024
        seed = (seed * 1103515245 + 12345) % (2 ** 31)
        r = 2.2 + (seed % 10) / 3.2
        c.circle(x, y, r, WHITE, 0.5 + (seed % 45) / 100.0)
    # footprints wandering off, and a dropped carrot for later
    for fx, fy in [(470, 918), (520, 936), (576, 922), (628, 940)]:
        c.ellipse(fx, fy, 17, 9, SNOW_DEEP, 0.25, 0.65)
    c.polygon([(852, 902), (916, 884), (902, 918)], (244, 128, 44))
    c.polyline([(916, 884), (942, 862)], 10, GREEN)
    c.polyline([(916, 884), (950, 888)], 10, GREEN)
    # warm vignette glow low in the frame
    c.ellipse(512, 1080, 640, 190, WARM, 0.0, 0.10)


def downsample(c):
    """Box-downsample the supersampled canvas to 1024x1024 RGB rows."""
    out = []
    area = SS * SS
    for y in range(W):
        row = bytearray(W * 3)
        src_rows = c.rows[y * SS:(y + 1) * SS]
        for x in range(W):
            base = x * SS * 3
            for ch in range(3):
                total = 0
                for sr in src_rows:
                    for k in range(SS):
                        total += sr[base + k * 3 + ch]
                row[x * 3 + ch] = total // area
        out.append(bytes(row))
    return out


def write_png(path, rows):
    def chunk(kind, data):
        body = kind + data
        return (struct.pack(">I", len(data)) + body
                + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))

    raw = b"".join(b"\x00" + row for row in rows)
    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", W, W, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 9))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


def main():
    canvas = Canvas()
    draw_background(canvas)
    draw_santa(canvas)
    draw_sleigh(canvas)
    draw_reindeer(canvas)
    draw_dream_and_clock(canvas)
    draw_foreground(canvas)
    rows = downsample(canvas)
    out_dir = "/output" if os.path.isdir("/output") else "."
    path = os.path.join(out_dir, "entry.png")
    size = write_png(path, rows)
    print(f"wrote {path}: {W}x{W}, {size} bytes")


if __name__ == "__main__":
    main()



