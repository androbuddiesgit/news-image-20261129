#!/usr/bin/env python3
"""Deterministic generator for the 29 November 2026 news-image entry.

Draws a 1024x1024 newspaper front page -- "THE WORLD IN ONE IMAGE" --
summing up Sunday 29 November 2026, using only the Python standard
library: a hand-written PNG encoder (zlib), a hand-written 5x7 bitmap
font, and flat vector shapes. No network, no randomness, no timestamps,
no external assets: two runs write byte-identical output.

Stories (all reported on 29 November 2026, verified against the morning
wire roundups from Reuters, the BBC and AP that day):
  * SPAIN votes in a snap general election (38.7m eligible, polls
    09:00-20:00 CET, People's Party favoured).
  * TAIWAN: the KMT wins 11 of 22 mayor/county posts; the nuclear
    referendum passes, 62% yes.
  * STRAIT OF HORMUZ: two tankers hit mines off Oman; Iran says it
    downed a drone over the strait.
  * UKRAINE: Russian drones kill 10 civilians (7 in Nizhyn); Ukraine
    hits the Moscow region with 460+ drones.
  * MYANMAR: three days of airstrikes kill about 60, 21 of them at a
    wedding in Moe Bye.
  * AFGHANISTAN: a blast at a mining-explosives depot beside a school
    in Asadabad, Kunar, kills 10 and wounds 110, most of them children.
Footer briefs: Black Friday US online spend hits a record $13.1bn
(+11%); Spain beat Britain 2-0 to reach the Davis Cup final; the
100th Macy's Thanksgiving Day Parade steps off after its first-ever
storm postponement; hackers breach the US Air Force's Cloud One
platform, Reuters reports.

Run:  python3 main.py        # writes /output/entry.png
  (or MAKEFUN_OUTPUT_DIR=out python3 main.py)
"""

import hashlib
import os
import struct
import sys
import zlib

WIDTH = 1024
HEIGHT = 1024

# --- palette: newsprint cream, ink, and one accent per story ---
PAPER = (247, 242, 231)
INK = (26, 26, 26)
INK_SOFT = (74, 70, 62)
RULE = (26, 26, 26)
RED = (178, 34, 34)
BLUE = (28, 68, 142)
GOLD = (198, 142, 22)
TEAL = (14, 110, 110)
GREEN = (34, 110, 52)
SLATE = (68, 84, 106)
WHITE = (255, 255, 255)
PANEL_BG = (255, 253, 247)


# ---------------------------------------------------------------------------
# PNG encoding (pure stdlib: zlib + struct + crc32)
# ---------------------------------------------------------------------------

def _png_chunk(kind, data):
    """One PNG chunk: length, type, data, CRC over type+data."""
    raw = kind + data
    return struct.pack(">I", len(data)) + raw + struct.pack(">I", zlib.crc32(raw) & 0xFFFFFFFF)


def encode_png(rgb, width, height):
    """Encode a flat RGB bytearray as a PNG (filter 0, zlib level 9)."""
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    scanlines = bytearray()
    stride = width * 3
    for y in range(height):
        scanlines.append(0)  # filter type 0: none
        scanlines += rgb[y * stride:(y + 1) * stride]
    idat = zlib.compress(bytes(scanlines), 9)
    return (b"\x89PNG\r\n\x1a\n"
            + _png_chunk(b"IHDR", ihdr)
            + _png_chunk(b"IDAT", idat)
            + _png_chunk(b"IEND", b""))


# ---------------------------------------------------------------------------
# Canvas: a flat RGB pixel buffer with vector drawing primitives
# ---------------------------------------------------------------------------

class Canvas:
    def __init__(self, width, height, bg):
        self.w = width
        self.h = height
        self.px = bytearray(bg) * (width * height)

    def set(self, x, y, color):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.px[i], self.px[i + 1], self.px[i + 2] = color

    def fill_rect(self, x, y, w, h, color):
        x0 = max(0, x)
        y0 = max(0, y)
        x1 = min(self.w, x + w)
        y1 = min(self.h, y + h)
        if x1 <= x0 or y1 <= y0:
            return
        row = bytes(color) * (x1 - x0)
        for yy in range(y0, y1):
            i = (yy * self.w + x0) * 3
            self.px[i:i + len(row)] = row

    def rect(self, x, y, w, h, color, t=1):
        self.fill_rect(x, y, w, t, color)
        self.fill_rect(x, y + h - t, w, t, color)
        self.fill_rect(x, y, t, h, color)
        self.fill_rect(x + w - t, y, t, h, color)

    def hline(self, x, y, w, color, t=1):
        self.fill_rect(x, y, w, t, color)

    def vline(self, x, y, h, color, t=1):
        self.fill_rect(x, y, t, h, color)

    def line(self, x0, y0, x1, y1, color, t=1):
        """Bresenham line, t pixels thick."""
        dx = abs(x1 - x0)
        dy = -abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx + dy
        while True:
            self.fill_rect(x0 - t // 2, y0 - t // 2, t, t, color)
            if x0 == x1 and y0 == y1:
                return
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy

    def disc(self, cx, cy, r, color):
        """Filled disc."""
        for yy in range(cy - r, cy + r + 1):
            half = int((r * r - (yy - cy) ** 2) ** 0.5) if abs(yy - cy) <= r else -1
            if half >= 0:
                self.fill_rect(cx - half, yy, 2 * half + 1, 1, color)

    def ring(self, cx, cy, r, color, t=2):
        """Disc outline: pixels whose radius is within t of r."""
        for yy in range(cy - r - t, cy + r + t + 1):
            for xx in range(cx - r - t, cx + r + t + 1):
                d = ((xx - cx) ** 2 + (yy - cy) ** 2) ** 0.5
                if abs(d - r) <= t / 2.0:
                    self.set(xx, yy, color)

    def triangle(self, p0, p1, p2, color):
        """Filled triangle via scanlines."""
        pts = sorted([p0, p1, p2], key=lambda p: p[1])
        (x0, y0), (x1, y1), (x2, y2) = pts
        if y0 == y2:
            return
        for y in range(y0, y2 + 1):
            if y < y1:
                xa = x0 + (x1 - x0) * (y - y0) / (y1 - y0) if y1 != y0 else x0
                xb = x0 + (x2 - x0) * (y - y0) / (y2 - y0)
            else:
                xa = x1 + (x2 - x1) * (y - y1) / (y2 - y1) if y2 != y1 else x1
                xb = x0 + (x2 - x0) * (y - y0) / (y2 - y0)
            lo, hi = (int(xa), int(xb)) if xa <= xb else (int(xb), int(xa))
            self.fill_rect(lo, y, hi - lo + 1, 1, color)

    def polygon(self, pts, color):
        """Filled polygon (convex or concave) via scanline parity."""
        ys = [p[1] for p in pts]
        for y in range(min(ys), max(ys) + 1):
            xs = []
            n = len(pts)
            for i in range(n):
                (x0, y0), (x1, y1) = pts[i], pts[(i + 1) % n]
                if (y0 <= y < y1) or (y1 <= y < y0):
                    xs.append(int(x0 + (x1 - x0) * (y - y0) / (y1 - y0)))
            xs.sort()
            for j in range(0, len(xs) - 1, 2):
                self.fill_rect(xs[j], y, xs[j + 1] - xs[j] + 1, 1, color)

    def starburst(self, cx, cy, r_out, r_in, spikes, color):
        """Spiky explosion/star shape."""
        import math
        pts = []
        for i in range(spikes * 2):
            ang = math.pi * i / spikes - math.pi / 2
            r = r_out if i % 2 == 0 else r_in
            pts.append((int(cx + r * math.cos(ang)), int(cy + r * math.sin(ang))))
        self.polygon(pts, color)


# ---------------------------------------------------------------------------
# Bitmap font: 5x7 glyphs, hand-drawn, one string per row ('#' = on)
# ---------------------------------------------------------------------------

GLYPHS = {
    "A": (" ### ", "#   #", "#   #", "#####", "#   #", "#   #", "#   #"),
    "B": ("#### ", "#   #", "#   #", "#### ", "#   #", "#   #", "#### "),
    "C": (" ####", "#    ", "#    ", "#    ", "#    ", "#    ", " ####"),
    "D": ("#### ", "#   #", "#   #", "#   #", "#   #", "#   #", "#### "),
    "E": ("#####", "#    ", "#    ", "#### ", "#    ", "#    ", "#####"),
    "F": ("#####", "#    ", "#    ", "#### ", "#    ", "#    ", "#    "),
    "G": (" ####", "#    ", "#    ", "# ###", "#   #", "#   #", " ### "),
    "H": ("#   #", "#   #", "#   #", "#####", "#   #", "#   #", "#   #"),
    "I": ("#####", "  #  ", "  #  ", "  #  ", "  #  ", "  #  ", "#####"),
    "J": ("  ###", "   # ", "   # ", "   # ", "   # ", "#  # ", " ##  "),
    "K": ("#   #", "#  # ", "# #  ", "##   ", "# #  ", "#  # ", "#   #"),
    "L": ("#    ", "#    ", "#    ", "#    ", "#    ", "#    ", "#####"),
    "M": ("#   #", "## ##", "# # #", "# # #", "#   #", "#   #", "#   #"),
    "N": ("#   #", "##  #", "##  #", "# # #", "#  ##", "#  ##", "#   #"),
    "O": (" ### ", "#   #", "#   #", "#   #", "#   #", "#   #", " ### "),
    "P": ("#### ", "#   #", "#   #", "#### ", "#    ", "#    ", "#    "),
    "Q": (" ### ", "#   #", "#   #", "#   #", "# # #", "#  # ", " ## #"),
    "R": ("#### ", "#   #", "#   #", "#### ", "# #  ", "#  # ", "#   #"),
    "S": (" ####", "#    ", "#    ", " ### ", "    #", "    #", "#### "),
    "T": ("#####", "  #  ", "  #  ", "  #  ", "  #  ", "  #  ", "  #  "),
    "U": ("#   #", "#   #", "#   #", "#   #", "#   #", "#   #", " ### "),
    "V": ("#   #", "#   #", "#   #", "#   #", "#   #", " # # ", "  #  "),
    "W": ("#   #", "#   #", "#   #", "# # #", "# # #", "## ##", "#   #"),
    "X": ("#   #", "#   #", " # # ", "  #  ", " # # ", "#   #", "#   #"),
    "Y": ("#   #", "#   #", " # # ", "  #  ", "  #  ", "  #  ", "  #  "),
    "Z": ("#####", "    #", "   # ", "  #  ", " #   ", "#    ", "#####"),
    "0": (" ### ", "#   #", "#  ##", "# # #", "##  #", "#   #", " ### "),
    "1": ("  #  ", " ##  ", "  #  ", "  #  ", "  #  ", "  #  ", " ### "),
    "2": (" ### ", "#   #", "    #", "   # ", "  #  ", " #   ", "#####"),
    "3": ("#### ", "    #", "    #", " ### ", "    #", "    #", "#### "),
    "4": ("   # ", "  ## ", " # # ", "#  # ", "#####", "   # ", "   # "),
    "5": ("#####", "#    ", "#### ", "    #", "    #", "#   #", " ### "),
    "6": (" ### ", "#    ", "#    ", "#### ", "#   #", "#   #", " ### "),
    "7": ("#####", "    #", "   # ", "   # ", "  #  ", "  #  ", "  #  "),
    "8": (" ### ", "#   #", "#   #", " ### ", "#   #", "#   #", " ### "),
    "9": (" ### ", "#   #", "#   #", " ####", "    #", "    #", " ### "),
    " ": ("     ", "     ", "     ", "     ", "     ", "     ", "     "),
    ".": ("     ", "     ", "     ", "     ", "     ", " ##  ", " ##  "),
    ",": ("     ", "     ", "     ", "     ", " ##  ", " ##  ", " #   "),
    ":": ("     ", " ##  ", " ##  ", "     ", " ##  ", " ##  ", "     "),
    ";": ("     ", " ##  ", " ##  ", "     ", " ##  ", " ##  ", " #   "),
    "!": ("  #  ", "  #  ", "  #  ", "  #  ", "  #  ", "     ", "  #  "),
    "?": (" ### ", "#   #", "    #", "   # ", "  #  ", "     ", "  #  "),
    "-": ("     ", "     ", "     ", " ### ", "     ", "     ", "     "),
    "/": ("    #", "    #", "   # ", "  #  ", " #   ", "#    ", "#    "),
    "(": ("   ##", "  #  ", " #   ", " #   ", " #   ", "  #  ", "   ##"),
    ")": ("##   ", "  #  ", "   # ", "   # ", "   # ", "  #  ", "##   "),
    "%": ("##  #", "## # ", "   # ", "  #  ", " #   ", "# ## ", "#  ##"),
    "'": ("  #  ", "  #  ", " #   ", "     ", "     ", "     ", "     "),
    "+": ("     ", "  #  ", "  #  ", " ### ", "  #  ", "  #  ", "     "),
    "=": ("     ", "     ", " ### ", "     ", " ### ", "     ", "     "),
    "_": ("     ", "     ", "     ", "     ", "     ", "     ", "#####"),
}

# Em dash renders as a full-width bar; curly quotes map to the straight ones.
ALIASES = {"\u2014": "-", "\u2019": "'", "\u2018": "'", "\u201c": '"', "\u201d": '"',
           "\u00d7": "X", "\u2013": "-", "\u00b7": ".", "\u2022": "."}
GLYPHS['"'] = (" # # ", " # # ", " # # ", "     ", "     ", "     ", "     ")


def glyph_of(ch):
    ch = ALIASES.get(ch, ch).upper()
    return GLYPHS.get(ch, GLYPHS[" "])


def text_width(text, scale):
    """Pixel width of text at the given scale (1px gap between glyphs)."""
    return len(text) * (5 * scale + scale) - scale if text else 0


def draw_text(cv, x, y, text, scale, color):
    """Draw text left-aligned at (x, y); returns the x after the last glyph."""
    cx = x
    for ch in text:
        g = glyph_of(ch)
        for r in range(7):
            row = g[r]
            for c in range(5):
                if row[c] == "#":
                    cv.fill_rect(cx + c * scale, y + r * scale, scale, scale, color)
        cx += 6 * scale
    return cx


def draw_text_centered(cv, cx, y, text, scale, color):
    draw_text(cv, cx - text_width(text, scale) // 2, y, text, scale, color)


def wrap_text(text, max_width, scale):
    """Greedy word wrap; returns a list of lines that fit max_width px."""
    words = text.split()
    lines = []
    cur = ""
    for w in words:
        trial = (cur + " " + w).strip()
        if text_width(trial, scale) <= max_width or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def draw_wrapped(cv, x, y, text, max_width, scale, color, leading=None):
    """Draw wrapped text; returns the y below the last line."""
    lines = wrap_text(text, max_width, scale)
    step = (7 * scale + (leading if leading is not None else scale))
    for i, line in enumerate(lines):
        draw_text(cv, x, y + i * step, line, scale, color)
    return y + len(lines) * step


# ---------------------------------------------------------------------------
# Flat illustrations, one per story (drawn from shapes, no photos)
# ---------------------------------------------------------------------------

def icon_ballot(cv, x, y, w, h):
    """Ballot box in Spanish red/yellow with a ballot going in."""
    box_x, box_y = x + w // 2 - 52, y + h - 62
    # ballot paper sliding into the slot
    cv.polygon([(box_x + 38, box_y - 34), (box_x + 66, box_y - 34),
                (box_x + 66, box_y - 2), (box_x + 38, box_y - 2)], WHITE)
    cv.rect(box_x + 38, box_y - 34, 28, 32, INK, 2)
    cv.line(box_x + 46, box_y - 24, box_x + 50, box_y - 18, RED, 3)
    cv.line(box_x + 50, box_y - 18, box_x + 60, box_y - 30, RED, 3)
    # box: red / yellow / red horizontal bands
    cv.fill_rect(box_x, box_y, 104, 16, RED)
    cv.fill_rect(box_x, box_y + 16, 104, 30, GOLD)
    cv.fill_rect(box_x, box_y + 46, 104, 16, RED)
    cv.rect(box_x, box_y, 104, 62, INK, 3)
    cv.fill_rect(box_x + 34, box_y - 2, 36, 6, INK)


def icon_referendum(cv, x, y, w, h):
    """A ballot circle stamped YES with a green tick, and 62% below."""
    cx, cy = x + w // 2, y + h // 2 - 12
    cv.disc(cx, cy, 34, GREEN)
    cv.ring(cx, cy, 34, INK, 3)
    cv.line(cx - 16, cy + 1, cx - 5, cy + 13, WHITE, 5)
    cv.line(cx - 5, cy + 13, cx + 18, cy - 15, WHITE, 5)
    draw_text_centered(cv, cx, y + h - 18, "62% YES", 2, GREEN)


def icon_tanker(cv, x, y, w, h):
    """Oil tanker on waves with a mine blast starburst above it."""
    base = y + h - 34
    # hull
    cv.polygon([(x + 8, base - 26), (x + w - 8, base - 26),
                (x + w - 26, base), (x + 26, base)], SLATE)
    cv.fill_rect(x + 8, base - 26, w - 16, 6, RED)
    # bridge + funnel
    cv.fill_rect(x + w - 62, base - 52, 30, 26, WHITE)
    cv.rect(x + w - 62, base - 52, 30, 26, INK, 2)
    cv.fill_rect(x + w - 52, base - 52, 10, 8, INK)
    cv.fill_rect(x + 34, base - 44, 14, 18, GOLD)
    cv.rect(x + 34, base - 44, 14, 18, INK, 2)
    # waves
    for i, wx in enumerate(range(x + 4, x + w - 4, 26)):
        cv.line(wx, base + 8, wx + 13, base + 2, TEAL, 3)
        cv.line(wx + 13, base + 2, wx + 26, base + 8, TEAL, 3)
    # mine blast
    cv.starburst(x + w // 2 - 30, y + 22, 20, 9, 8, GOLD)
    cv.disc(x + w // 2 - 30, y + 22, 7, RED)


def icon_drone(cv, x, y, w, h):
    """Quadcopter drone over a skyline, one rotor blurred into motion."""
    cx, cy = x + w // 2, y + h // 2 - 8
    # skyline
    base = y + h - 8
    for bx, bw, bh in ((x + 6, 26, 34), (x + 36, 20, 52), (x + 60, 30, 28),
                       (x + 94, 22, 44), (x + 120, 26, 30)):
        cv.fill_rect(bx, base - bh, bw, bh, SLATE)
        cv.fill_rect(bx + 4, base - bh + 6, 5, 5, GOLD)
        cv.fill_rect(bx + bw - 10, base - bh + 6, 5, 5, GOLD)
    # drone body + arms
    cv.line(cx - 34, cy - 10, cx + 34, cy + 10, INK, 4)
    cv.line(cx - 34, cy + 10, cx + 34, cy - 10, INK, 4)
    cv.fill_rect(cx - 16, cy - 8, 32, 16, INK)
    cv.disc(cx, cy, 6, RED)
    for rx, ry in ((cx - 38, cy - 12), (cx + 38, cy + 12),
                   (cx - 38, cy + 12), (cx + 38, cy - 12)):
        cv.line(rx - 12, ry, rx + 12, ry, INK, 3)
        cv.disc(rx, ry, 4, INK)


def icon_house_blast(cv, x, y, w, h):
    """A house under a blast starburst (Myanmar airstrikes)."""
    bx, by = x + w // 2 - 40, y + h - 52
    cv.fill_rect(bx, by, 80, 44, (214, 186, 150))
    cv.rect(bx, by, 80, 44, INK, 3)
    cv.polygon([(bx - 8, by), (bx + 40, by - 30), (bx + 88, by)], RED)
    cv.fill_rect(bx + 32, by + 20, 16, 24, INK)
    cv.fill_rect(bx + 10, by + 10, 12, 12, WHITE)
    cv.rect(bx + 10, by + 10, 12, 12, INK, 2)
    cv.fill_rect(bx + 58, by + 10, 12, 12, WHITE)
    cv.rect(bx + 58, by + 10, 12, 12, INK, 2)
    cv.starburst(x + w // 2, y + 26, 24, 11, 9, GOLD)
    cv.disc(x + w // 2, y + 26, 8, RED)


def icon_school_blast(cv, x, y, w, h):
    """A schoolhouse with a blast above it (Kunar)."""
    bx, by = x + w // 2 - 46, y + h - 54
    cv.fill_rect(bx, by, 92, 46, (232, 214, 178))
    cv.rect(bx, by, 92, 46, INK, 3)
    cv.polygon([(bx - 6, by), (bx + 46, by - 26), (bx + 98, by)], TEAL)
    for wx in (bx + 10, bx + 40, bx + 70):
        cv.fill_rect(wx, by + 10, 12, 12, WHITE)
        cv.rect(wx, by + 10, 12, 12, INK, 2)
    cv.fill_rect(bx + 40, by + 28, 14, 18, INK)
    cv.starburst(x + w // 2 + 34, y + 24, 20, 9, 8, GOLD)
    cv.disc(x + w // 2 + 34, y + 24, 7, RED)
    cv.line(x + w // 2 - 44, y + 30, x + w // 2 - 20, y + 44, INK, 2)
    cv.line(x + w // 2 - 44, y + 44, x + w // 2 - 20, y + 30, INK, 2)


# ---------------------------------------------------------------------------
# Page layout: newspaper front page
# ---------------------------------------------------------------------------

MARGIN = 24


def draw_masthead(cv):
    draw_text_centered(cv, WIDTH // 2, 30, "THE WORLD IN ONE IMAGE", 5, INK)
    cv.hline(MARGIN, 80, WIDTH - 2 * MARGIN, RULE, 3)
    cv.hline(MARGIN, 86, WIDTH - 2 * MARGIN, RULE, 1)
    draw_text_centered(cv, WIDTH // 2, 96, "SUNDAY, 29 NOVEMBER 2026", 3, RED)
    draw_text_centered(cv, WIDTH // 2, 124, "SIX STORIES THAT DEFINED THE DAY", 2, INK_SOFT)


def draw_lead(cv, x, y, w, h):
    cv.fill_rect(x, y, w, h, PANEL_BG)
    cv.rect(x, y, w, h, INK, 2)
    icon_ballot(cv, x + 16, y + 22, 170, h - 44)
    tx = x + 208
    draw_text(cv, tx, y + 16, "LEAD STORY - MADRID", 2, RED)
    draw_text(cv, tx, y + 46, "SPAIN VOTES IN SNAP ELECTION", 4, INK)
    draw_wrapped(cv, tx, y + 92,
                 "38.7 MILLION ELIGIBLE AS POLLS OPEN 09:00-20:00 CET. "
                 "POLLS FAVOUR THE PEOPLE'S PARTY.", w - 232, 2, INK_SOFT)
    draw_wrapped(cv, tx, y + 132,
                 "SPAIN CHOOSES 350 SEATS IN CONGRESS - 176 FOR A MAJORITY.",
                 w - 232, 2, INK_SOFT)
    cv.hline(tx, y + 176, w - 232 - 24, RULE, 1)
    draw_text(cv, tx, y + 188, "VOTING TODAY ACROSS SPAIN", 2, RED)


def draw_panel(cv, x, y, w, h, kicker, accent, icon, headline, deck):
    cv.fill_rect(x, y, w, h, PANEL_BG)
    cv.rect(x, y, w, h, INK, 2)
    cv.fill_rect(x, y, w, 26, accent)
    draw_text(cv, x + 10, y + 6, kicker, 2, WHITE)
    icon(cv, x + 58, y + 32, 200, 96)
    hy = draw_wrapped(cv, x + 12, y + 138, headline, w - 24, 3, INK, leading=3)
    draw_wrapped(cv, x + 12, hy + 8, deck, w - 24, 2, INK_SOFT)


def draw_numbers_panel(cv, x, y, w, h):
    cv.fill_rect(x, y, w, h, PANEL_BG)
    cv.rect(x, y, w, h, INK, 2)
    cv.fill_rect(x, y, w, 26, INK)
    draw_text(cv, x + 10, y + 6, "THE DAY IN NUMBERS", 2, WHITE)
    stats = [
        ("38.7M", "ELIGIBLE VOTERS IN SPAIN"),
        ("62%", "YES IN TAIWAN'S VOTE"),
        ("13.1BN USD", "RECORD BLACK FRIDAY"),
        ("460+", "DRONES HIT MOSCOW REGION"),
    ]
    ry = y + 38
    for value, label in stats:
        draw_text(cv, x + 12, ry, value, 3, RED)
        draw_text(cv, x + 12, ry + 26, label, 2, INK_SOFT)
        ry += 50


def draw_footer(cv, y):
    cv.hline(MARGIN, y, WIDTH - 2 * MARGIN, RULE, 2)
    draw_wrapped(cv, MARGIN, y + 12,
                 "ALSO: DAVIS CUP - SPAIN BEAT BRITAIN 2-0 TO REACH THE FINAL. "
                 "MACY'S 100TH PARADE STEPS OFF AFTER ITS STORM DELAY. "
                 "US AIR FORCE CLOUD ONE PLATFORM BREACHED.",
                 WIDTH - 2 * MARGIN, 2, INK_SOFT)
    draw_text_centered(cv, WIDTH // 2, y + 52,
                       "COMPILED FROM WIRE REPORTS ON 29 NOVEMBER 2026", 2, INK_SOFT)


def build_page():
    cv = Canvas(WIDTH, HEIGHT, PAPER)
    cv.rect(14, 14, WIDTH - 28, HEIGHT - 28, INK, 3)
    draw_masthead(cv)
    draw_lead(cv, MARGIN, 148, WIDTH - 2 * MARGIN, 232)
    panels = [
        ("TAIPEI", TEAL, icon_referendum,
         "KMT WINS TAIWAN LOCALS",
         "NUCLEAR REFERENDUM PASSES 62% YES. DPP HOLDS 10 POSTS."),
        ("STRAIT OF HORMUZ", RED, icon_tanker,
         "TANKERS HIT MINES OFF OMAN",
         "TWO TANKERS HIT MINES AND EXPLODE. IRAN SAYS IT DOWNED A DRONE."),
        ("KYIV", BLUE, icon_drone,
         "DRONES KILL 10 IN UKRAINE",
         "SEVEN DIE IN NIZHYN. KYIV HITS MOSCOW REGION WITH 460+ DRONES."),
        ("MYANMAR", GOLD, icon_house_blast,
         "AIRSTRIKES KILL 60 IN MYANMAR",
         "21 DIE AT A WEDDING IN MOE BYE AS STRIKES ENTER A THIRD DAY."),
        ("KUNAR", SLATE, icon_school_blast,
         "SCHOOL BLAST KILLS 10",
         "110 WOUNDED, MOSTLY CHILDREN, IN KUNAR."),
    ]
    pw = 317
    px = [MARGIN, MARGIN + pw + 12, MARGIN + 2 * (pw + 12)]
    for i, (kicker, accent, icon, headline, deck) in enumerate(panels):
        row = 0 if i < 3 else 1
        col = i % 3
        draw_panel(cv, px[col], 392 + row * 256, pw, 244,
                   kicker, accent, icon, headline, deck)
    draw_numbers_panel(cv, px[2], 392 + 256, pw, 244)
    draw_footer(cv, 912)
    return cv


PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
MAX_BYTES = 1048576


def check_png(data):
    """Fail loudly unless data is a 1024x1024 PNG under the 1 MiB gate cap.

    The encoder is deterministic, so a mismatch here means the code changed,
    not the picture: fail instead of shipping a bad entry.png.
    """
    if len(data) > MAX_BYTES:
        print(f"entry.png is {len(data)} bytes, past the 1 MiB gate cap",
              file=sys.stderr)
        return None
    if data[:8] != PNG_SIGNATURE:
        print("encoded output is not a PNG (bad signature)", file=sys.stderr)
        return None
    if len(data) < 33 or data[12:16] != b"IHDR":
        print("encoded PNG has no IHDR chunk", file=sys.stderr)
        return None
    width, height = struct.unpack(">II", data[16:24])
    if (width, height) != (WIDTH, HEIGHT):
        print(f"encoded PNG is {width}x{height}, expected {WIDTH}x{HEIGHT}",
              file=sys.stderr)
        return None
    return (width, height)


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    cv = build_page()
    data = encode_png(cv.px, WIDTH, HEIGHT)
    dims = check_png(data)
    if dims is None:
        return 1
    path = os.path.join(out_dir, "entry.png")
    with open(path, "wb") as fh:
        fh.write(data)
    digest = hashlib.sha256(data).hexdigest()
    print("wrote %s (%d bytes, %dx%d PNG, sha256 %s)"
          % (path, len(data), dims[0], dims[1], digest))
    return 0


if __name__ == "__main__":
    sys.exit(main())
