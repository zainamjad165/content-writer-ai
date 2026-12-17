"""Draws and assembles the video with free tools only: Pillow for text and pictures, ffmpeg for video.

Vertical 1080x1920 (Reels, Shorts, TikTok), H.264 + AAC, so it plays everywhere. Text is drawn with
Pillow (not ffmpeg) so Urdu letters are joined and ordered correctly on any computer."""
from __future__ import annotations

import io
import math
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from video_assets import media_duration

W, H, FPS = 1080, 1920, 30
FONT_DIR = Path(__file__).parent / "assets" / "fonts"
LATIN_FONT = FONT_DIR / "DejaVuSans-Bold.ttf"
URDU_FONT = FONT_DIR / "NotoNaskhArabic-Bold.ttf"
ARABIC_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]")
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
CARD_COLORS = [((18, 52, 86), (40, 110, 160)), ((12, 70, 62), (36, 140, 120)),
               ((70, 30, 80), (140, 70, 150)), ((40, 40, 48), (96, 96, 110))]


class RenderError(Exception):
    """A plain-language reason the video could not be made."""


@dataclass
class RenderResult:
    path: Path
    seconds: float


# ---------------------------------------------------------------- text drawing
def has_arabic_script(text: str) -> bool:
    return bool(ARABIC_RE.search(text or ""))


def shape_text(line: str) -> str:
    """Join Urdu/Arabic letters and put them in reading order. English passes through untouched."""
    if not has_arabic_script(line):
        return line
    import arabic_reshaper
    from bidi.algorithm import get_display
    return get_display(arabic_reshaper.reshape(line))


def _font(text: str, size: int) -> ImageFont.FreeTypeFont:
    path = URDU_FONT if has_arabic_script(text) else LATIN_FONT
    return ImageFont.truetype(str(path), size, layout_engine=ImageFont.Layout.BASIC)


def wrap_lines(text: str, size: int, max_width: int) -> list:
    font = _font(text, size)
    lines, current = [], ""
    for word in text.split():
        candidate = f"{current} {word}".strip()
        if font.getlength(shape_text(candidate)) <= max_width or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
    return lines + ([current] if current else [])


def _fit(text: str, sizes: tuple, max_width: int, max_lines: int) -> tuple:
    for size in sizes:
        lines = wrap_lines(text, size, max_width)
        if len(lines) <= max_lines:
            return size, lines
    return sizes[-1], wrap_lines(text, sizes[-1], max_width)[:max_lines]


def text_overlay_png(on_screen: str, caption: str, path: Path, scene_kind: str = "lifestyle"):
    """A transparent picture holding the on-screen text (middle) and the captions (lower). None if empty."""
    on_screen, caption = (on_screen or "").strip(), (caption or "").strip()
    if not on_screen and not caption:
        return None
    image = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image, "RGBA")
    if on_screen:
        size, lines = _fit_complete(on_screen, (68, 62, 56, 50), W - 192, 3)
        font = _font(on_screen, size)
        line_height = int(sum(font.getmetrics()) * 1.12)
        line_widths = [_font(line, size).getlength(shape_text(line)) for line in lines]
        is_cta = str(scene_kind).lower() == "cta"
        panel_width = (
            W - 108
            if is_cta
            else min(W - 96, int(max(line_widths, default=0) + 72))
        )
        panel_height = line_height * len(lines) + 48
        panel_top = H - 600 - panel_height if is_cta else 225
        accent = (255, 195, 91, 255) if is_cta else (255, 255, 255, 60)
        draw.rounded_rectangle(
            (
                (W - panel_width) // 2,
                panel_top,
                (W + panel_width) // 2,
                panel_top + panel_height,
            ),
            radius=36,
            fill=(7, 23, 39, 222),
            outline=accent,
            width=2,
        )
        for index, line in enumerate(lines):
            draw.text(
                (
                    W // 2,
                    panel_top + 24 + index * line_height + line_height // 2,
                ),
                shape_text(line),
                font=_font(line, size),
                fill=(255, 255, 255, 255),
                anchor="mm",
            )
    if caption:
        size, lines = _fit_complete(caption, (50, 46, 42, 38), W - 264, 4)
        line_height = int(sum(_font(caption, size).getmetrics()) * 1.12)
        panel_height = line_height * len(lines) + 48
        panel_top = H - 282 - panel_height
        draw.rounded_rectangle(
            (60, panel_top, W - 60, panel_top + panel_height),
            radius=36,
            fill=(7, 19, 32, 224),
        )
        for index, line in enumerate(lines):
            draw.text(
                (
                    W // 2,
                    panel_top + 24 + index * line_height + line_height // 2,
                ),
                shape_text(line),
                font=_font(line, size),
                fill=(255, 255, 255, 255),
                anchor="mm",
            )
    image.save(path)
    return path


def card_png(title: str, index: int, path: Path) -> Path:
    """A plain coloured background (used when there is nothing better to show), with the product name."""
    top, bottom = CARD_COLORS[index % len(CARD_COLORS)]
    image = Image.new("RGB", (1080, 1920), top)
    gradient = ImageDraw.Draw(image)
    for y in range(1920):
        mix = y / 1919
        gradient.line([(0, y), (1080, y)], fill=tuple(int(top[c] + (bottom[c] - top[c]) * mix) for c in range(3)))
    if (title or "").strip():
        size, lines = _fit(title.strip(), (84, 72, 60), 900, 3)
        font = _font(" ".join(lines), size)
        line_height = int(sum(font.getmetrics()) * 1.12)
        for i, line in enumerate(lines):
            gradient.text((540, 330 + i * line_height), shape_text(line), font=_font(line, size),
                          fill=(255, 255, 255), anchor="ma")
    image.save(path, quality=92)
    return path


def _illustration_style(description: str) -> str:
    description = (description or "").lower()
    if re.search(r"\bheadphones?\b|\bear[- ]?cups?\b|\bheadset\b", description):
        if re.search(r"\bfold(?:able|s|ed|ing)?\b", description):
            return "foldable_headphones"
        if re.search(r"\b(?:close[- ]?up|charging cable|cable|plugged)\b", description):
            return "headphones_detail"
        return "headphones"
    if re.search(r"\b(hand|hands|unscrew|unscrewing|rinse|rinsing|wash|washing|cleaning)\b", description):
        return "interaction"
    if re.search(r"\bbottle\b", description):
        if re.search(r"\b(?:car|cup holder|driving)\b", description):
            return "bottle_car"
        if re.search(r"\b(?:backpack|bag|papers|leak[- ]?proof)\b", description):
            return "bottle_bag"
        if re.search(r"\b(?:person|student|smiling|holding)\b", description):
            return "bottle_person"
        return "bottle"
    if re.search(
        r"\b(chart|graph|growth|finance|revenue|data|trend|statistic|percent|sales|budget|investment|stock|savings)\b",
        description,
    ):
        return "chart"
    if re.search(r"\b(timer|countdown|stopwatch|clock)\b|counting down", description):
        return "timer"
    if re.search(r"\b(step|steps|process|workflow|sequence|flowchart)\b", description):
        return "process"
    if re.search(r"\b(app|phone|mobile|screen|dashboard|interface|website|software)\b", description):
        return "screen"
    if re.search(r"\b(?:library|cafe|caf\u00e9|study|studies|studying|laptop|classroom)\b", description):
        return "study"
    if re.search(r"\b(?:backpack|rucksack|canvas bag)\b", description):
        return "backpack"
    if re.search(r"\b(?:car|cup holder|driving)\b", description):
        return "car"
    if re.search(
        r"\b(person|people|someone|somebody|runner|customer|team|worker|founder|woman|man|student|creator|hiker)\b",
        description,
    ):
        return "person"
    if re.search(r"\b(product|packshot|bottle|shoe|box|package|device)\b", description):
        return "product"
    return "abstract"


def _draw_headphones(draw: ImageDraw.ImageDraw, bounds: tuple, *, folded: bool = False,
                     cable: bool = False) -> None:
    left, top, right, bottom = bounds
    width, height = right - left, bottom - top
    dark, shell, cushion = (16, 25, 38), (62, 82, 102), (166, 190, 202)
    band_edge = (196, 211, 216)
    stroke = max(round(width * 0.075), 12)
    if folded:
        band = (left + width * 0.2, top + height * 0.05,
                right - width * 0.2, top + height * 0.95)
        draw.arc(band, 180, 360, fill=band_edge, width=stroke + 10)
        draw.arc(band, 180, 360, fill=dark, width=stroke)
        cup_y = top + height * 0.56
        cup_h = height * 0.34
        for cup_x in (left + width * 0.18, left + width * 0.62):
            draw.rounded_rectangle(
                (cup_x, cup_y, cup_x + width * 0.2, cup_y + cup_h),
                radius=round(width * 0.055),
                fill=shell,
                outline=dark,
                width=max(stroke // 3, 4),
            )
            draw.rounded_rectangle(
                (cup_x + width * 0.035, cup_y + height * 0.05,
                 cup_x + width * 0.165, cup_y + cup_h - height * 0.05),
                radius=round(width * 0.04),
                fill=cushion,
            )
        return

    band = (left + width * 0.12, top, right - width * 0.12, top + height * 0.94)
    draw.arc(band, 180, 360, fill=band_edge, width=stroke + 10)
    draw.arc(band, 180, 360, fill=dark, width=stroke)
    cup_y = top + height * 0.4
    cup_h = height * 0.48
    cup_w = width * 0.22
    for cup_x in (left + width * 0.02, right - width * 0.02 - cup_w):
        draw.rounded_rectangle(
            (cup_x, cup_y, cup_x + cup_w, cup_y + cup_h),
            radius=round(width * 0.06),
            fill=shell,
            outline=dark,
            width=max(stroke // 3, 4),
        )
        draw.rounded_rectangle(
            (cup_x + width * 0.035, cup_y + height * 0.05,
             cup_x + cup_w - width * 0.035, cup_y + cup_h - height * 0.05),
            radius=round(width * 0.045),
            fill=cushion,
        )
    if cable:
        cable_width = max(round(width * 0.014), 4)
        cable_start = (right - width * 0.06, cup_y + cup_h * 0.68)
        draw.line(
            [cable_start, (right + width * 0.04, bottom - height * 0.05),
             (right - width * 0.02, bottom + height * 0.12),
             (right + width * 0.09, bottom + height * 0.22)],
            fill=(222, 231, 234),
            width=cable_width,
            joint="curve",
        )


def _draw_bottle(draw: ImageDraw.ImageDraw, bounds: tuple, *, horizontal: bool = False,
                 condensation: bool = False) -> None:
    left, top, right, bottom = bounds
    width, height = right - left, bottom - top
    steel, highlight = (154, 185, 198), (231, 241, 242)
    dark = (28, 48, 65)
    if horizontal:
        body = (left + width * 0.08, top + height * 0.22,
                left + width * 0.78, top + height * 0.76)
        draw.rounded_rectangle(body, radius=round(height * 0.24), fill=steel, outline=dark, width=8)
        draw.rounded_rectangle(
            (left + width * 0.73, top + height * 0.34,
             left + width * 0.91, top + height * 0.64),
            radius=round(height * 0.08),
            fill=steel,
            outline=dark,
            width=6,
        )
        draw.rounded_rectangle(
            (left + width * 0.88, top + height * 0.37,
             left + width * 0.99, top + height * 0.61),
            radius=round(height * 0.06),
            fill=dark,
        )
        label = (left + width * 0.3, top + height * 0.32,
                 left + width * 0.56, top + height * 0.66)
    else:
        body = (left + width * 0.22, top + height * 0.2,
                left + width * 0.78, bottom - height * 0.04)
        draw.rounded_rectangle(body, radius=round(width * 0.14), fill=steel, outline=dark, width=8)
        draw.rounded_rectangle(
            (left + width * 0.35, top + height * 0.1,
             left + width * 0.65, top + height * 0.26),
            radius=round(width * 0.07),
            fill=steel,
            outline=dark,
            width=6,
        )
        draw.rounded_rectangle(
            (left + width * 0.34, top + height * 0.02,
             left + width * 0.66, top + height * 0.13),
            radius=round(width * 0.06),
            fill=dark,
        )
        label = (left + width * 0.29, top + height * 0.42,
                 left + width * 0.71, top + height * 0.65)
    draw.rounded_rectangle(label, radius=18, fill=(31, 83, 106))
    draw.line(
        (left + width * 0.31, top + height * 0.28,
         left + width * 0.31, bottom - height * 0.16),
        fill=highlight,
        width=max(round(width * 0.035), 5),
    )
    if condensation:
        for dx, dy, radius in ((0.15, 0.3, 14), (0.82, 0.36, 10), (0.18, 0.74, 9), (0.8, 0.8, 12)):
            cx, cy = left + width * dx, top + height * dy
            draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=highlight)


def _draw_backpack(draw: ImageDraw.ImageDraw, bounds: tuple) -> None:
    left, top, right, bottom = bounds
    width, height = right - left, bottom - top
    dark, fabric, seam = (24, 42, 59), (51, 91, 111), (183, 205, 211)
    draw.rounded_rectangle(
        (left + width * 0.18, top + height * 0.12,
         left + width * 0.82, bottom),
        radius=round(width * 0.17),
        fill=fabric,
        outline=dark,
        width=10,
    )
    draw.arc(
        (left + width * 0.35, top - height * 0.05,
         left + width * 0.65, top + height * 0.3),
        180,
        360,
        fill=seam,
        width=12,
    )
    draw.rounded_rectangle(
        (left + width * 0.28, top + height * 0.55,
         left + width * 0.72, top + height * 0.88),
        radius=round(width * 0.08),
        fill=(36, 68, 87),
        outline=seam,
        width=6,
    )
    draw.arc(
        (left + width * 0.13, top + height * 0.28,
         left + width * 0.34, bottom + height * 0.05),
        285,
        85,
        fill=seam,
        width=10,
    )
    draw.arc(
        (left + width * 0.66, top + height * 0.28,
         left + width * 0.87, bottom + height * 0.05),
        95,
        255,
        fill=seam,
        width=10,
    )


def _draw_laptop(draw: ImageDraw.ImageDraw, bounds: tuple) -> None:
    left, top, right, bottom = bounds
    width, height = right - left, bottom - top
    draw.rounded_rectangle(
        (left + width * 0.08, top, right - width * 0.08, top + height * 0.78),
        radius=round(width * 0.035),
        fill=(20, 35, 51),
        outline=(188, 208, 215),
        width=8,
    )
    draw.rounded_rectangle(
        (left + width * 0.14, top + height * 0.08,
         right - width * 0.14, top + height * 0.67),
        radius=round(width * 0.02),
        fill=(126, 181, 190),
    )
    draw.polygon(
        [(left, top + height * 0.8), (right, top + height * 0.8),
         (right - width * 0.12, bottom), (left + width * 0.12, bottom)],
        fill=(189, 202, 205),
    )
    draw.line((left + width * 0.42, top + height * 0.87,
               left + width * 0.58, top + height * 0.87), fill=(74, 91, 102), width=7)


def _draw_shelves(draw: ImageDraw.ImageDraw) -> None:
    draw.rounded_rectangle((80, 510, 1000, 1110), radius=28, fill=(25, 42, 58))
    for y in (690, 890, 1080):
        draw.rounded_rectangle((105, y, 975, y + 20), radius=8, fill=(197, 177, 139))
        for index in range(10):
            x = 130 + index * 82
            color = CARD_COLORS[index % len(CARD_COLORS)][1]
            draw.rounded_rectangle(
                (x, y - 135 - (index % 3) * 8, x + 54, y - 8),
                radius=8,
                fill=color,
            )


def _draw_setting(draw: ImageDraw.ImageDraw, description: str) -> None:
    if re.search(r"\b(?:library|bookshelf|bookshelves)\b", description):
        _draw_shelves(draw)
    elif re.search(r"\b(?:cafe|caf\u00e9)\b", description):
        draw.rounded_rectangle((90, 480, 990, 1040), radius=32, fill=(181, 207, 204))
        draw.line((540, 480, 540, 1040), fill=(35, 70, 79), width=18)
        draw.line((90, 760, 990, 760), fill=(35, 70, 79), width=18)
        draw.ellipse((145, 520, 265, 640), fill=(255, 213, 144))
        draw.ellipse((810, 825, 925, 940), fill=(83, 125, 117))
        for person_x in (235, 840):
            draw.ellipse((person_x - 34, 790, person_x + 34, 858), fill=(51, 72, 81))
            draw.rounded_rectangle(
                (person_x - 53, 850, person_x + 53, 970),
                radius=36,
                fill=(74, 99, 103),
            )
            draw.line((person_x - 92, 995, person_x + 92, 995), fill=(91, 62, 49), width=14)
    else:
        draw.rounded_rectangle((120, 470, 960, 1030), radius=32, fill=(88, 132, 145))
        draw.line((540, 470, 540, 1030), fill=(31, 58, 72), width=18)
        draw.line((120, 750, 960, 750), fill=(31, 58, 72), width=18)


def illustration_png(title: str, description: str, index: int, path: Path) -> Path:
    """Draw a locally rendered scene guided by the script's subject, action, and setting."""
    top, bottom = CARD_COLORS[(index + 1) % len(CARD_COLORS)]
    image = Image.new("RGB", (1080, 1920), top)
    draw = ImageDraw.Draw(image)
    for y in range(1920):
        mix = y / 1919
        color = tuple(int(top[c] + (bottom[c] - top[c]) * mix) for c in range(3))
        draw.line((0, y, 1080, y), fill=color)

    description = (description or "").lower()
    style = _illustration_style(description)
    accent = (255, 207, 105)
    pale = (226, 238, 241)
    panel = (18, 35, 54)

    if style in {"headphones", "headphones_detail", "foldable_headphones"}:
        if style == "headphones":
            _draw_setting(draw, description)
            draw.ellipse((280, 1030, 810, 1490), fill=(25, 47, 65))
            draw.rounded_rectangle((350, 1030, 740, 1450), radius=150, fill=bottom)
            draw.ellipse((395, 555, 690, 910), fill=(223, 177, 137))
            draw.arc((380, 520, 710, 875), 180, 350, fill=(37, 39, 49), width=54)
            draw.ellipse((475, 695, 495, 715), fill=(34, 43, 52))
            draw.ellipse((595, 695, 615, 715), fill=(34, 43, 52))
            draw.arc((510, 735, 585, 795), 10, 160, fill=(102, 52, 48), width=8)
            _draw_headphones(draw, (320, 545, 770, 930))
            _draw_laptop(draw, (260, 1210, 820, 1510))
        elif style == "headphones_detail":
            draw.ellipse((125, 550, 955, 1380), fill=(30, 52, 69))
            draw.rounded_rectangle((105, 1270, 975, 1475), radius=40, fill=(98, 68, 54))
            _draw_headphones(draw, (220, 650, 860, 1190), cable=True)
            draw.rounded_rectangle((480, 990, 600, 1080), radius=32, fill=accent)
        else:
            draw.ellipse((100, 520, 980, 1390), fill=(30, 52, 69))
            draw.rounded_rectangle((105, 1260, 975, 1490), radius=40, fill=(98, 68, 54))
            _draw_backpack(draw, (650, 760, 930, 1330))
            _draw_headphones(draw, (180, 700, 690, 1210), folded=True)
    elif style in {"bottle_car", "bottle_bag", "bottle_person", "bottle"}:
        if style == "bottle_car":
            draw.polygon([(90, 670), (990, 670), (890, 1140), (190, 1140)], fill=(52, 78, 91))
            draw.rounded_rectangle((110, 515, 970, 900), radius=70, fill=(106, 154, 166))
            draw.ellipse((350, 1010, 730, 1380), fill=(20, 32, 43))
            draw.ellipse((410, 1060, 670, 1320), fill=(74, 97, 105))
            _draw_bottle(draw, (405, 620, 675, 1190))
        elif style == "bottle_bag":
            draw.ellipse((130, 550, 950, 1390), fill=(31, 54, 69))
            _draw_backpack(draw, (210, 820, 870, 1480))
            if re.search(r"\b(?:paper|papers|notes)\b", description):
                for paper_y in (890, 950, 1010):
                    draw.rounded_rectangle(
                        (290, paper_y, 720, paper_y + 180),
                        radius=12,
                        fill=(237, 232, 214),
                        outline=(104, 119, 123),
                        width=5,
                    )
                    draw.line((330, paper_y + 60, 660, paper_y + 60), fill=(142, 160, 162), width=5)
            horizontal = bool(re.search(r"\b(?:sideways|tossed|lying|horizontal)\b", description))
            if horizontal:
                _draw_bottle(draw, (270, 950, 800, 1270), horizontal=True, condensation=True)
            else:
                _draw_bottle(draw, (390, 590, 690, 1240), condensation=True)
        elif style == "bottle_person":
            _draw_setting(draw, description)
            draw.ellipse((260, 710, 820, 1330), fill=(27, 49, 66))
            draw.ellipse((420, 560, 660, 840), fill=(223, 177, 137))
            draw.rounded_rectangle((360, 800, 720, 1280), radius=145, fill=bottom)
            _draw_bottle(draw, (650, 790, 850, 1310))
        else:
            draw.ellipse((145, 540, 935, 1370), fill=(31, 54, 69))
            _draw_bottle(draw, (360, 590, 720, 1400), condensation=True)
    elif style == "study":
        _draw_setting(draw, description)
        draw.ellipse((310, 730, 780, 1240), fill=(31, 54, 69))
        draw.ellipse((435, 580, 665, 850), fill=(223, 177, 137))
        draw.rounded_rectangle((350, 820, 740, 1270), radius=140, fill=bottom)
        _draw_laptop(draw, (250, 1160, 830, 1480))
    elif style == "backpack":
        draw.ellipse((140, 540, 940, 1390), fill=(31, 54, 69))
        _draw_backpack(draw, (280, 620, 800, 1440))
    elif style == "chart":
        draw.ellipse((110, 510, 970, 1370), fill=(bottom[0] + 12, bottom[1] + 12, bottom[2] + 12))
        draw.rounded_rectangle((145, 650, 935, 1320), radius=44, fill=panel, outline=pale, width=8)
        draw.line((250, 1190, 850, 1190), fill=pale, width=6)
        heights = (170, 285, 230, 390, 465)
        points = []
        for i, height in enumerate(heights):
            x = 270 + i * 112
            draw.rounded_rectangle((x, 1185 - height, x + 68, 1185), radius=18, fill=bottom)
            points.append((x + 34, 1185 - height - 35))
        draw.line(points, fill=accent, width=14, joint="curve")
        for x, y in points:
            draw.ellipse((x - 13, y - 13, x + 13, y + 13), fill=accent)
    elif style == "timer":
        draw.ellipse((110, 510, 970, 1370), fill=(bottom[0] + 12, bottom[1] + 12, bottom[2] + 12))
        draw.rounded_rectangle((175, 650, 905, 1340), radius=52, fill=panel, outline=pale, width=8)
        draw.ellipse((320, 700, 760, 1140), fill=bottom, outline=pale, width=10)
        draw.arc((350, 730, 730, 1110), start=210, end=315, fill=accent, width=26)
        draw.line((540, 920, 540, 790), fill=panel, width=18)
        draw.line((540, 920, 650, 990), fill=panel, width=18)
        draw.ellipse((518, 898, 562, 942), fill=accent)
        draw.rounded_rectangle((390, 1190, 690, 1260), radius=24, fill=pale)
    elif style == "screen":
        draw.ellipse((110, 510, 970, 1370), fill=(bottom[0] + 12, bottom[1] + 12, bottom[2] + 12))
        draw.rounded_rectangle((280, 540, 800, 1420), radius=76, fill=panel, outline=pale, width=12)
        draw.rounded_rectangle((320, 620, 760, 1340), radius=30, fill=(239, 244, 241))
        draw.rounded_rectangle((485, 575, 595, 590), radius=8, fill=pale)
        draw.rounded_rectangle((360, 675, 720, 820), radius=22, fill=(214, 230, 226))
        draw.ellipse((390, 710, 470, 790), fill=bottom)
        draw.rounded_rectangle((495, 710, 680, 735), radius=12, fill=panel)
        draw.rounded_rectangle((495, 755, 640, 775), radius=10, fill=(122, 145, 153))
        draw.rounded_rectangle((360, 860, 720, 1285), radius=22, fill=(255, 255, 255))
        for i, height in enumerate((125, 210, 165, 275)):
            x = 405 + i * 70
            draw.rounded_rectangle((x, 1220 - height, x + 38, 1220), radius=14, fill=bottom)
    elif style == "process":
        draw.ellipse((110, 510, 970, 1370), fill=(bottom[0] + 12, bottom[1] + 12, bottom[2] + 12))
        draw.rounded_rectangle((145, 700, 935, 1280), radius=44, fill=panel, outline=pale, width=8)
        draw.line((290, 980, 790, 980), fill=pale, width=16)
        for i, x in enumerate((300, 540, 780)):
            draw.ellipse((x - 75, 905, x + 75, 1055), fill=bottom if i < 2 else accent, outline=pale, width=8)
            draw.rounded_rectangle((x - 48, 1100, x + 48, 1130), radius=14, fill=pale)
    elif style == "person":
        draw.ellipse((110, 510, 970, 1370), fill=(bottom[0] + 12, bottom[1] + 12, bottom[2] + 12))
        if "backpack" in description:
            draw.rounded_rectangle((650, 895, 820, 1190), radius=38, fill=panel, outline=pale, width=8)
        draw.ellipse((215, 890, 900, 1460), fill=(24, 47, 67))
        draw.ellipse((440, 665, 640, 865), fill=accent)
        draw.rounded_rectangle((360, 845, 720, 1280), radius=150, fill=bottom)
        draw.line((400, 1000, 235, 1190), fill=pale, width=48)
        draw.line((680, 1000, 845, 1170), fill=pale, width=48)
        draw.line((455, 1220, 395, 1460), fill=panel, width=56)
        draw.line((625, 1220, 700, 1460), fill=panel, width=56)
        if re.search(r"\b(product|bottle|shoe|device)\b", description):
            draw.line((680, 1030, 770, 1110), fill=pale, width=38)
            draw.rounded_rectangle((750, 1080, 815, 1240), radius=18, fill=bottom, outline=pale, width=6)
            draw.rounded_rectangle((766, 1055, 800, 1090), radius=10, fill=panel)
    elif style == "interaction":
        draw.ellipse((110, 510, 970, 1370), fill=(bottom[0] + 12, bottom[1] + 12, bottom[2] + 12))
        draw.ellipse((225, 650, 855, 1400), fill=panel)
        draw.rounded_rectangle((400, 760, 680, 1320), radius=44, fill=bottom, outline=pale, width=10)
        draw.rounded_rectangle((455, 680, 625, 810), radius=30, fill=panel, outline=pale, width=8)
        draw.rounded_rectangle((440, 930, 640, 1130), radius=28, fill=(239, 244, 241))
        draw.line((120, 970, 380, 940), fill=pale, width=58)
        draw.ellipse((330, 890, 455, 1015), fill=accent)
        draw.line((960, 1180, 700, 1100), fill=pale, width=58)
        draw.ellipse((620, 1040, 745, 1165), fill=accent)
    elif style == "product":
        draw.ellipse((110, 510, 970, 1370), fill=(bottom[0] + 12, bottom[1] + 12, bottom[2] + 12))
        draw.ellipse((225, 1190, 855, 1390), fill=panel)
        draw.rounded_rectangle((350, 690, 730, 1240), radius=44, fill=bottom, outline=pale, width=10)
        draw.rounded_rectangle((420, 755, 660, 815), radius=20, fill=panel)
        draw.rounded_rectangle((400, 900, 680, 1090), radius=28, fill=(239, 244, 241))
        draw.ellipse((495, 940, 585, 1030), fill=accent)
    else:
        draw.ellipse((110, 510, 970, 1370), fill=(bottom[0] + 12, bottom[1] + 12, bottom[2] + 12))
        draw.rounded_rectangle((185, 720, 895, 1270), radius=56, fill=panel, outline=pale, width=8)
        draw.ellipse((365, 790, 715, 1140), fill=bottom)
        draw.ellipse((445, 870, 635, 1060), fill=accent)
        draw.rounded_rectangle((270, 1170, 810, 1205), radius=16, fill=pale)
        draw.ellipse((225, 620, 285, 680), fill=accent)
        draw.ellipse((795, 1320, 855, 1380), fill=pale)

    if (title or "").strip():
        size, lines = _fit(title.strip(), (76, 66, 56), 900, 2)
        font = _font(" ".join(lines), size)
        line_height = int(sum(font.getmetrics()) * 1.12)
        for i, line in enumerate(lines):
            draw.text((540, 330 + i * line_height), shape_text(line), font=_font(line, size),
                      fill=(255, 255, 255), anchor="ma")
    image.save(path, quality=92)
    return path


def _load_uploaded_picture(data) -> Image.Image:
    raw = Path(data).read_bytes() if isinstance(data, (str, Path)) else bytes(data)
    if len(raw) > MAX_IMAGE_BYTES:
        raise RenderError("A picture is bigger than 10 MB. Please use a smaller one.")
    try:
        with Image.open(io.BytesIO(raw)) as probe:
            if probe.width * probe.height > MAX_IMAGE_PIXELS:
                raise RenderError("A picture is too large in pixels. Please use a smaller one.")
        with Image.open(io.BytesIO(raw)) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
    except RenderError:
        raise
    except Exception:
        raise RenderError("One of the files is not a picture that can be read (use JPG, PNG or WebP).")
    return image


def prepare_image(data, dest: Path) -> Path:
    """Present the full product picture on a polished vertical card."""
    image = _load_uploaded_picture(data)
    canvas_size = (W, H)
    background = ImageOps.fit(
        image, canvas_size, method=Image.Resampling.LANCZOS,
    ).filter(ImageFilter.GaussianBlur(42))
    canvas = ImageEnhance.Brightness(background).enhance(0.38).convert("RGBA")
    canvas.alpha_composite(Image.new("RGBA", canvas_size, (7, 18, 30, 72)))

    photo = ImageOps.contain(image, (900, 860), method=Image.Resampling.LANCZOS)
    padding = 28
    card_size = (photo.width + padding * 2, photo.height + padding * 2)
    card = Image.new("RGBA", card_size, (247, 250, 250, 255))
    photo_mask = Image.new("L", photo.size, 0)
    ImageDraw.Draw(photo_mask).rounded_rectangle(
        (0, 0, photo.width - 1, photo.height - 1),
        radius=24,
        fill=255,
    )
    card.paste(photo, (padding, padding), photo_mask)
    left = (canvas_size[0] - card.width) // 2
    top = 420
    shadow = Image.new("RGBA", canvas_size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        (left + 10, top + 18, left + card.width + 10, top + card.height + 18),
        radius=42,
        fill=(0, 0, 0, 150),
    )
    canvas.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(24)))
    canvas.alpha_composite(card, (left, top))
    canvas.convert("RGB").save(dest, quality=94)
    return dest


def end_card_png(title: str, benefit: str, product_image, index: int, path: Path) -> Path:
    """Create a clean closing card using product details and an optional uploaded photo."""
    top, bottom = CARD_COLORS[(index + 2) % len(CARD_COLORS)]
    image = Image.new("RGB", (W, H), top)
    draw = ImageDraw.Draw(image)
    for y in range(H):
        mix = y / max(H - 1, 1)
        color = tuple(int(top[c] + (bottom[c] - top[c]) * mix) for c in range(3))
        draw.line((0, y, W, y), fill=color)

    draw.ellipse((W - 380, 250, W + 140, 770), fill=(35, 75, 110))
    draw.ellipse((-180, 1220, 340, 1740), fill=(28, 94, 83))
    draw.rounded_rectangle((72, 96, W - 72, 110), radius=7, fill=(255, 195, 91))

    title_lines = []
    title_bottom = 210
    if (title or "").strip():
        size, title_lines = _fit(title.strip(), (78, 70, 62, 54), W - 176, 3)
        line_height = int(sum(_font(title, size).getmetrics()) * 1.12)
        for line_index, line in enumerate(title_lines):
            draw.text(
                (W // 2, 210 + line_index * line_height),
                shape_text(line),
                font=_font(line, size),
                fill=(255, 255, 255),
                anchor="ma",
            )
        title_bottom = 210 + line_height * len(title_lines)

    content_top = title_bottom + 72
    if (benefit or "").strip():
        benefit_size, benefit_lines = _fit(benefit.strip(), (48, 44, 40, 36), W - 240, 2)
        benefit_line_height = int(sum(_font(benefit, benefit_size).getmetrics()) * 1.12)
        benefit_height = benefit_line_height * len(benefit_lines) + 32
        benefit_top = title_bottom + 34
        draw.rounded_rectangle(
            (120, benefit_top, W - 120, benefit_top + benefit_height),
            radius=30,
            fill=(9, 26, 43),
        )
        for line_index, line in enumerate(benefit_lines):
            draw.text(
                (W // 2, benefit_top + 16 + line_index * benefit_line_height + benefit_line_height // 2),
                shape_text(line),
                font=_font(line, benefit_size),
                fill=(232, 241, 242),
                anchor="mm",
            )
        content_top = benefit_top + benefit_height + 36
    content_top = min(content_top, H - 1120)

    if product_image:
        photo = ImageOps.contain(
            _load_uploaded_picture(product_image),
            (800, min(560, H - 820 - content_top)),
            method=Image.Resampling.LANCZOS,
        )
        pad = 26
        card = Image.new("RGB", (photo.width + pad * 2, photo.height + pad * 2), (248, 250, 250))
        mask = Image.new("L", photo.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            (0, 0, photo.width - 1, photo.height - 1),
            radius=28,
            fill=255,
        )
        card.paste(photo, (pad, pad), mask)
        left, card_top = (W - card.width) // 2, content_top
        shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(shadow).rounded_rectangle(
            (left + 12, card_top + 20, left + card.width + 12, card_top + card.height + 20),
            radius=48,
            fill=(0, 0, 0, 120),
        )
        image = Image.alpha_composite(
            image.convert("RGBA"),
            shadow.filter(ImageFilter.GaussianBlur(28)),
        )
        image.alpha_composite(card.convert("RGBA"), (left, card_top))
    else:
        draw = ImageDraw.Draw(image)
        graphic_height = min(500, H - 760 - content_top)
        scale = graphic_height / 500
        graphic_width = round(640 * scale)
        left = (W - graphic_width) // 2
        draw.rounded_rectangle(
            (left, content_top, left + graphic_width, content_top + graphic_height),
            radius=round(80 * scale),
            fill=(9, 26, 43),
        )
        title_style = _illustration_style(title)
        icon_bounds = (
            left + round(78 * scale),
            content_top + round(72 * scale),
            left + round(562 * scale),
            content_top + round(440 * scale),
        )
        if title_style in {"headphones", "headphones_detail", "foldable_headphones"}:
            _draw_headphones(draw, icon_bounds, folded=title_style == "foldable_headphones")
        elif title_style in {"bottle", "bottle_car", "bottle_bag", "bottle_person"}:
            _draw_bottle(draw, icon_bounds)
        else:
            draw.rounded_rectangle(
                icon_bounds,
                radius=round(52 * scale),
                outline=(226, 238, 241),
                width=max(round(8 * scale), 1),
            )
            draw.rounded_rectangle(
                (left + round(150 * scale), content_top + round(160 * scale),
                 left + round(490 * scale), content_top + round(220 * scale)),
                radius=round(24 * scale),
                fill=(226, 238, 241),
            )
            draw.rounded_rectangle(
                (left + round(150 * scale), content_top + round(265 * scale),
                 left + round(430 * scale), content_top + round(309 * scale)),
                radius=round(20 * scale),
                fill=(160, 186, 194),
            )
            draw.ellipse(
                (left + round(262 * scale), content_top + round(340 * scale),
                 left + round(378 * scale), content_top + round(456 * scale)),
                fill=(255, 195, 91),
            )

    image.convert("RGB").save(path, quality=94)
    return path


# ---------------------------------------------------------------- ffmpeg
def default_ffmpeg() -> str:
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        raise RenderError("The video tool (imageio-ffmpeg) is not installed.")


def _run(exe: str, args: list, timeout: int = 240) -> None:
    command = [exe, "-y", "-hide_banner", "-loglevel", "error", *map(str, args)]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RenderError("Making the video took too long. Try a shorter script or fewer segments.")
    except OSError:
        raise RenderError("The video tool could not be started on this computer.")
    if result.returncode != 0:
        raise RenderError("The video tool failed: " + (result.stderr or "unknown error").strip()[-300:])


def _centered_video_start(video_seconds: float, scene_seconds: float) -> float:
    """Use a duration-matched window from the middle when the source clip is longer."""
    return max((float(video_seconds) - float(scene_seconds)) / 2, 0)


def _segment(exe: str, item: dict, overlay, out: Path) -> None:
    duration = max(float(item["duration"]), 0.5)
    frames = max(int(round(duration * FPS)), 1)
    args, label = [], "[bg]"
    if item.get("frame_pattern"):
        args += ["-framerate", str(FPS), "-i", item["frame_pattern"]]
        chain = f"[0:v]fps={FPS},setsar=1,format=yuv420p[bg]"
    elif item["bg"] == "video":
        clip_seconds = media_duration(Path(item["bg_path"]), exe)
        start = _centered_video_start(clip_seconds, duration)
        args += ["-stream_loop", "-1"]
        if start:
            args += ["-ss", f"{start:.3f}"]
        args += ["-i", item["bg_path"]]
        chain = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                 f"fps={FPS},setsar=1,format=yuv420p[bg]")
    else:                                                    # a picture: slow zoom in, like a camera move
        args += ["-i", item["bg_path"]]
        step = 0.18 / frames
        chain = (f"[0:v]zoompan=z='1+{step:.7f}*on':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
                 f":d={frames}:s={W}x{H}:fps={FPS},setsar=1,format=yuv420p[bg]")
    if overlay:
        args += ["-loop", "1", "-framerate", FPS, "-i", overlay]
        chain += f";[bg][1:v]overlay=0:0:format=auto,format=yuv420p[v]"
        label = "[v]"
    _run(exe, [*args, "-filter_complex", chain, "-map", label, "-frames:v", frames, "-t", f"{duration:.3f}",
               "-c:v", "libx264", "-preset", "fast", "-crf", "21", "-pix_fmt", "yuv420p", "-r", FPS,
               "-an", out])


def _audio_segment(exe: str, voice, duration: float, out: Path) -> None:
    if voice:
        _run(exe, ["-i", voice, "-af", f"apad=whole_dur={duration:.3f}", "-t", f"{duration:.3f}",
                   "-ar", 44100, "-ac", 1, out])
    else:
        _run(exe, ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", f"{duration:.3f}", out])


def _concat(exe: str, parts: list, out: Path, workdir: Path, name: str) -> None:
    listing = workdir / f"{name}.txt"
    listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
    _run(exe, ["-f", "concat", "-safe", "0", "-i", listing, "-c", "copy", out])


def render_video(items: list, output: Path, workdir: Path, ffmpeg_exe=None, progress=None) -> RenderResult:
    """Render segments with uploaded media, local illustrations, or text cards."""
    if not items:
        raise RenderError("There is nothing to put in the video.")
    exe = ffmpeg_exe or default_ffmpeg()
    workdir.mkdir(parents=True, exist_ok=True)
    video_parts, audio_parts = [], []
    for i, item in enumerate(items):
        if progress:
            progress(i / (len(items) + 1), f"Building part {i + 1} of {len(items)}")
        item = dict(item)
        item["scene_index"] = i
        item["scene_total"] = len(items)
        if item["bg"] == "card":
            item["bg_path"] = card_png("", i, workdir / f"card_{i}.jpg")
        elif item["bg"] == "illustration":
            item["bg_path"] = illustration_png(
                "", item.get("visual", ""), i, workdir / f"illustration_{i}.jpg",
            )
        elif item["bg"] == "image":
            item["bg_path"] = prepare_image(item["bg_path"], workdir / f"image_{i}.jpg")
        elif item["bg"] == "endcard":
            item["bg_path"] = end_card_png(
                item.get("card_title", ""),
                item.get("card_benefit", ""),
                item.get("bg_path"),
                i,
                workdir / f"endcard_{i}.jpg",
            )
        if item["bg"] == "video":
            overlay = text_overlay_png(
                item.get("text", ""),
                item.get("caption", ""),
                workdir / f"text_{i}.png",
                item.get("scene_kind", "lifestyle"),
            )
        else:
            item["frame_pattern"] = _render_scene_frames(item, workdir)
            overlay = None
        video_parts.append(workdir / f"seg_{i}.mp4")
        _segment(exe, item, overlay, video_parts[-1])
        audio_parts.append(workdir / f"audio_{i}.wav")
        _audio_segment(exe, item.get("voice"), float(item["duration"]), audio_parts[-1])
    if progress:
        progress(len(items) / (len(items) + 1), "Joining everything together")
    video_all, audio_all = workdir / "video_all.mp4", workdir / "audio_all.wav"
    _concat(exe, video_parts, video_all, workdir, "video_list")
    _concat(exe, audio_parts, audio_all, workdir, "audio_list")
    output.parent.mkdir(parents=True, exist_ok=True)
    _run(exe, ["-i", video_all, "-i", audio_all, "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-ar", 44100,
               "-shortest", "-movflags", "+faststart", output])
    if progress:
        progress(1.0, "Done")
    return RenderResult(output, media_duration(output, exe))


def _ease(value: float) -> float:
    value = min(max(value, 0.0), 1.0)
    return value * value * (3 - 2 * value)


def _fit_complete(text: str, sizes: tuple, max_width: int, max_lines: int) -> tuple:
    for size in sizes:
        lines = wrap_lines(text, size, max_width)
        if len(lines) <= max_lines:
            return size, lines
    return sizes[-1], wrap_lines(text, sizes[-1], max_width)


def _render_scene_frames(item: dict, workdir: Path) -> Path:
    """Composite readable, animated scene graphics over the selected local visual."""
    with Image.open(item["bg_path"]) as source:
        background = ImageOps.fit(
            source.convert("RGB"),
            (W, H),
            method=Image.Resampling.LANCZOS,
        ).convert("RGBA")
    overscan = background.resize(
        (round(W * 1.025), round(H * 1.025)),
        Image.Resampling.LANCZOS,
    )
    extra_x, extra_y = overscan.width - W, overscan.height - H
    frame_count = max(round(float(item["duration"]) * FPS), 1)
    scene_index = int(item.get("scene_index", 0))
    scene_kind = str(item.get("scene_kind", "lifestyle")).lower()
    accent = (255, 195, 91, 255) if scene_kind == "cta" else (87, 220, 199, 255)
    callout = str(item.get("text") or "").strip()
    caption = str(item.get("caption") or "").strip()
    frame_dir = workdir / f"scene_{scene_index:02d}"
    frame_dir.mkdir(parents=True, exist_ok=True)

    for frame_index in range(frame_count):
        progress = frame_index / max(frame_count - 1, 1)
        crop_x = round(extra_x * (0.5 + 0.16 * math.sin(progress * math.pi + scene_index)))
        crop_y = round(extra_y * (0.5 + 0.14 * math.sin(progress * math.pi / 2)))
        frame = overscan.crop((crop_x, crop_y, crop_x + W, crop_y + H))
        draw = ImageDraw.Draw(frame, "RGBA")

        if callout:
            entrance = _ease(min(progress / 0.18, 1))
            alpha = round(222 * entrance)
            offset_y = round((1 - entrance) * 18)
            size, lines = _fit_complete(callout, (68, 62, 56, 50), W - 192, 3)
            text_font = _font(callout, size)
            line_height = int(sum(text_font.getmetrics()) * 1.12)
            line_widths = [
                _font(line, size).getlength(shape_text(line))
                for line in lines
            ]
            is_cta = scene_kind == "cta"
            panel_width = (
                W - 108
                if is_cta
                else min(W - 96, int(max(line_widths, default=0) + 72))
            )
            panel_height = line_height * len(lines) + 48
            panel_left = (W - panel_width) // 2
            panel_top = (
                H - 600 - panel_height + offset_y
                if is_cta
                else 225 + offset_y
            )
            draw.rounded_rectangle(
                (panel_left, panel_top, panel_left + panel_width, panel_top + panel_height),
                radius=36,
                fill=(7, 23, 39, round(alpha * 0.82)),
                outline=(accent[0], accent[1], accent[2], round(72 * entrance)),
                width=2,
            )
            for line_index, line in enumerate(lines):
                draw.text(
                    (
                        W // 2,
                        panel_top + 24 + line_index * line_height + line_height // 2,
                    ),
                    shape_text(line),
                    font=_font(line, size),
                    fill=(255, 255, 255, alpha),
                    anchor="mm",
                )

        if caption:
            entrance = _ease(min(max((progress - 0.04) / 0.2, 0), 1))
            alpha = round(224 * entrance)
            size, lines = _fit_complete(caption, (50, 46, 42, 38), W - 264, 4)
            line_height = int(sum(_font(caption, size).getmetrics()) * 1.12)
            panel_height = line_height * len(lines) + 48
            panel_top = H - 282 - panel_height + round((1 - entrance) * 27)
            draw.rounded_rectangle(
                (60, panel_top, W - 60, panel_top + panel_height),
                radius=36,
                fill=(7, 19, 32, round(alpha * 0.88)),
            )
            for line_index, line in enumerate(lines):
                draw.text(
                    (
                        W // 2,
                        panel_top + 24 + line_index * line_height + line_height // 2,
                    ),
                    shape_text(line),
                    font=_font(line, size),
                    fill=(255, 255, 255, alpha),
                    anchor="mm",
                )

        frame.convert("RGB").save(
            frame_dir / f"{frame_index:06d}.jpg",
            quality=92,
        )

    return frame_dir / "%06d.jpg"
