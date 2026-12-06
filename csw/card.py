"""把候选资源渲染成「海报墙」：2 行 × 3 列，每张海报下方标画质、基本信息、体积。

微信端收到的是单独一张图，比一长串文字更好挑。Pillow 只在渲染时才导入，
这样解析标签、跑单测都不需要装图像库。
"""

from __future__ import annotations

import hashlib
import logging
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)

_CARD_DIR = Path(tempfile.gettempdir()) / "csb_cards"

WIDTH = 1080
PAD = 26
GAP = 16
COLS = 3
POSTER_RATIO = 1.5
CAPTION_H = 138
HEADER_H = 96
MAX_COL_W = 340

BG = (17, 19, 23)
CARD_BG = (30, 33, 39)
POSTER_BG = (44, 48, 56)
TEXT = (238, 241, 246)
SUB = (146, 155, 168)
ACCENT = (255, 92, 94)
DEAD = (120, 124, 132)

_CHIP_COLORS = {
    "4K": ((246, 178, 54), (28, 24, 14)),
    "1080P": ((104, 132, 196), (245, 248, 255)),
    "720P": ((110, 120, 136), (240, 242, 246)),
    "蓝光": ((88, 132, 232), (243, 246, 255)),
    "HDR": ((62, 178, 168), (12, 30, 28)),
    "杜比": ((160, 118, 232), (18, 12, 30)),
    "高码": ((196, 122, 84), (28, 18, 12)),
    "画质未知": ((96, 102, 112), (235, 238, 242)),
}

_FONT_BOLD = (
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "C:/Windows/Fonts/msyhbd.ttc",
    "/System/Library/Fonts/PingFang.ttc",
)
_FONT_REG = (
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "C:/Windows/Fonts/msyh.ttc",
    "/System/Library/Fonts/PingFang.ttc",
)

_font_cache: dict[tuple[int, bool], object] = {}
_index_cache: dict[str, int] = {}


@dataclass
class Card:
    """一张卡要显示的内容。"""

    index: int
    title: str
    tags: list[str] = field(default_factory=list)
    meta: str = ""
    dead: bool = False


def _pil():
    from PIL import Image, ImageDraw, ImageFont  # noqa: PLC0415

    return Image, ImageDraw, ImageFont


def _face_index(path: str, font_module) -> int:
    """TTC 里挑简体中文字面，挑不到就用第 0 个。"""
    if path in _index_cache:
        return _index_cache[path]
    chosen = 0
    if path.lower().endswith(".ttc"):
        for idx in range(6):
            try:
                name = " ".join(font_module.truetype(path, 20, index=idx).getname())
            except OSError:
                break
            if "SC" in name:
                chosen = idx
                break
    _index_cache[path] = chosen
    return chosen


def _font(size: int, bold: bool = False):
    _, _, font_module = _pil()
    key = (size, bold)
    if key in _font_cache:
        return _font_cache[key]
    for candidate in _FONT_BOLD if bold else _FONT_REG:
        if not Path(candidate).is_file():
            continue
        try:
            font = font_module.truetype(candidate, size, index=_face_index(candidate, font_module))
        except OSError:
            continue
        _font_cache[key] = font
        return font
    font = font_module.load_default()
    _font_cache[key] = font
    return font


def _text_width(draw, text: str, font) -> float:
    try:
        return draw.textlength(text, font=font)
    except AttributeError:  # 老版本 Pillow
        return font.getsize(text)[0]


def _wrap(draw, text: str, font, max_width: float, max_lines: int = 2) -> list[str]:
    """按像素宽度折行，超出部分用省略号。"""
    text = (text or "").strip()
    if not text:
        return []
    lines: list[str] = []
    current = ""
    for char in text:
        candidate = current + char
        if _text_width(draw, candidate, font) <= max_width or not current:
            current = candidate
        else:
            lines.append(current)
            current = char
            if len(lines) == max_lines:
                break
    if current and len(lines) < max_lines:
        lines.append(current)
    consumed = sum(len(line) for line in lines)
    if consumed < len(text) and lines:
        last = lines[-1]
        while last and _text_width(draw, last + "…", font) > max_width:
            last = last[:-1]
        lines[-1] = last.rstrip() + "…"
    return lines[:max_lines]


def _chip(draw, xy: tuple[int, int], text: str, font, colors) -> int:
    """画一个小标签，返回占用的宽度。"""
    fg, bg = colors
    pad_x, height = 9, 30
    width = int(_text_width(draw, text, font)) + pad_x * 2
    x, y = xy
    draw.rounded_rectangle([x, y, x + width, y + height], radius=8, fill=bg)
    draw.text((x + pad_x, y + (height - font.size) / 2 - 2), text, font=font, fill=fg)
    return width


def _cover(path: str, size: tuple[int, int]):
    """等比裁切填满目标尺寸。"""
    Image, _, _ = _pil()
    image = Image.open(path).convert("RGB")
    target_w, target_h = size
    scale = max(target_w / image.width, target_h / image.height)
    resized = image.resize(
        (max(1, int(image.width * scale)), max(1, int(image.height * scale))),
        Image.Resampling.LANCZOS,
    )
    left = (resized.width - target_w) // 2
    top = (resized.height - target_h) // 2
    return resized.crop((left, top, left + target_w, top + target_h))


def _placeholder(size: tuple[int, int]):
    Image, ImageDraw, _ = _pil()
    target_w, target_h = size
    canvas = Image.new("RGB", size, POSTER_BG)
    draw = ImageDraw.Draw(canvas)
    for y in range(target_h):
        shade = int(40 + 26 * (y / max(1, target_h)))
        draw.line([(0, y), (target_w, y)], fill=(shade, shade + 4, shade + 10))
    font = _font(26, bold=False)
    label = "暂无海报"
    width = _text_width(draw, label, font)
    draw.text(((target_w - width) / 2, target_h / 2 - 16), label, font=font, fill=(120, 126, 138))
    return canvas


def _rounded_mask(size: tuple[int, int], radius: int):
    Image, ImageDraw, _ = _pil()
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size[0] - 1, size[1] - 1], radius=radius, fill=255)
    return mask


def _draw_poster(canvas, draw, poster_path: str | None, box: tuple[int, int, int, int], dead: bool):
    Image, _, _ = _pil()
    x, y, w, h = box
    radius = 12
    if poster_path and Path(poster_path).is_file():
        try:
            poster = _cover(poster_path, (w, h))
        except OSError:
            logger.warning("海报读取失败：%s", poster_path)
            poster = _placeholder((w, h))
    else:
        poster = _placeholder((w, h))
    canvas.paste(poster, (x, y), _rounded_mask((w, h), radius))
    if dead:
        overlay = Image.new("RGB", (w, h), (12, 12, 14))
        canvas.paste(overlay, (x, y), _rounded_mask((w, h), radius).point(lambda v: int(v * 0.62)))
        label = "已失效"
        font = _font(34, bold=True)
        width = _text_width(draw, label, font)
        draw.rounded_rectangle(
            [x + (w - width) / 2 - 18, y + h / 2 - 28, x + (w + width) / 2 + 18, y + h / 2 + 28],
            radius=12,
            fill=(196, 62, 62),
        )
        draw.text((x + (w - width) / 2, y + h / 2 - 26), label, font=font, fill=(255, 246, 246))


def _draw_badge(draw, x: int, y: int, number: int, font):
    text = str(number)
    width = int(_text_width(draw, text, font)) + 26
    draw.rounded_rectangle([x, y, x + width, y + 40], radius=12, fill=ACCENT)
    draw.text((x + 13, y + 2), text, font=font, fill=(255, 255, 255))


def render_grid(
    cards: list[Card],
    poster_path: str | None,
    header: str = "",
    subheader: str = "",
    out_dir: str | Path | None = None,
) -> str | None:
    """把卡片画成一张 3 列的海报墙，返回本地路径。"""
    if not cards:
        return None
    Image, ImageDraw, _ = _pil()
    # 不到 3 张时把卡片放大居中，免得两边留一大片空
    cols = min(COLS, len(cards))
    col_w = min(MAX_COL_W, (WIDTH - PAD * 2 - (cols - 1) * GAP) // cols)
    rows = (len(cards) + cols - 1) // cols
    poster_w = col_w
    poster_h = int(poster_w * POSTER_RATIO)
    cell_h = poster_h + CAPTION_H
    height = PAD * 2 + HEADER_H + rows * cell_h + (rows - 1) * GAP

    canvas = Image.new("RGB", (WIDTH, height), BG)
    draw = ImageDraw.Draw(canvas)

    if header:
        draw.text((PAD, PAD - 2), header, font=_font(34, bold=True), fill=TEXT)
    if subheader:
        font = _font(21, bold=False)
        width = _text_width(draw, subheader, font)
        draw.text((WIDTH - PAD - width, PAD + 8), subheader, font=font, fill=SUB)

    tag_font = _font(20, bold=True)
    title_font = _font(23, bold=True)
    meta_font = _font(20, bold=False)
    badge_font = _font(24, bold=True)

    for position, card in enumerate(cards):
        row, col = divmod(position, cols)
        row_count = min(cols, len(cards) - row * cols)
        row_width = row_count * col_w + (row_count - 1) * GAP
        x = (WIDTH - row_width) // 2 + col * (col_w + GAP)
        y = PAD + HEADER_H + row * (cell_h + GAP)
        draw.rounded_rectangle([x, y, x + col_w - 1, y + cell_h], radius=16, fill=CARD_BG)
        inner = x + 8
        _draw_poster(canvas, draw, poster_path, (inner, y + 8, poster_w - 16, poster_h - 16), card.dead)
        _draw_badge(draw, inner + 6, y + 14, card.index, badge_font)

        cap_x = inner + 2
        cap_y = y + poster_h + 2
        chip_x = cap_x
        for tag in card.tags[:3]:
            chip_w = _chip(draw, (chip_x, cap_y), tag, tag_font, _CHIP_COLORS.get(tag, _CHIP_COLORS["画质未知"]))
            chip_x += chip_w + 6
        if card.dead:
            _chip(draw, (chip_x, cap_y), "失效", tag_font, ((240, 120, 120), (58, 22, 24)))

        title_lines = _wrap(draw, card.title, title_font, col_w - 22, max_lines=2)
        line_y = cap_y + 38
        for line in title_lines:
            draw.text((cap_x, line_y), line, font=title_font, fill=TEXT if not card.dead else (176, 178, 184))
            line_y += 30

        meta = card.meta or "体积未知"
        draw.text((cap_x, y + cell_h - 34), meta, font=meta_font, fill=SUB)

    root = Path(out_dir) if out_dir else _CARD_DIR
    root.mkdir(parents=True, exist_ok=True)
    try:  # 插件以 docker-astrbot 身份运行，手动跑脚本留下的目录会让它写不进去
        if not out_dir:
            root.chmod(0o777)
    except OSError:
        pass
    signature = "|".join(f"{c.index}:{c.title}:{c.meta}:{c.dead}" for c in cards)
    name = hashlib.md5((header + signature).encode("utf-8")).hexdigest()[:16] + ".png"
    target = root / name
    canvas.save(target, format="PNG", optimize=True)
    return str(target)
