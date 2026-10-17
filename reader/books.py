"""txt / epub 解析与图片。"""

from __future__ import annotations

import io
import re
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree

from PIL import Image, ImageDraw

from .core import HEADING_RE

MAX_BOOK_BYTES = 20 * 1024 * 1024
MAX_COVER_BYTES = 2 * 1024 * 1024
MAX_AVATAR_BYTES = 1 * 1024 * 1024

# 解压上限：压缩包本身 ≤20MB 不代表解压后小，成员逐个先查声明大小再读。
MAX_EPUB_MEMBERS = 1024
MAX_EPUB_MEMBER_BYTES = 16 * 1024 * 1024
MAX_EPUB_TOTAL_BYTES = 96 * 1024 * 1024

# 超过这个长度的章在入库前按段切开，阅读页一次渲染的压力可控。
MAX_CHAPTER_CHARS = 30000
MAX_CHAPTERS = 4000

# Pillow 自带像素炸弹阈值，默认约 0.5Gpx；本站封面/头像图收紧到 40MP。
Image.MAX_IMAGE_PIXELS = 40_000_000


class BookTooLarge(Exception):
    """压缩成员或解压总量越上限。"""


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.skip += 1
        if tag in {"p", "div", "br", "h1", "h2", "h3", "h4", "li", "tr"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style"} and self.skip:
            self.skip -= 1
        if tag in {"p", "div", "h1", "h2", "h3", "li"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def decode_txt(payload: bytes) -> str | None:
    for encoding in ("utf-8-sig", "gbk"):
        try:
            return payload.decode(encoding)
        except UnicodeDecodeError:
            continue
    return None


_WRAP_RE = re.compile(r"^[=\s＝【】\[\]#＊*◆◇'\"＂“”‘’]+|[=\s＝【】\[\]#＊*◆◇'\"＂“”‘’]+$")
_PAGE_MARKER_RE = re.compile(r"^={1,6}\s*\d+\s*={1,6}$")
_WIKI_HEADING_RE = re.compile(r"^={1,6}\s*(.*?)\s*={1,6}$")
_MAGIC_WORD_RE = re.compile(r"^__[A-Z_]+__$")


def heading_title(line: str) -> str | None:
    """一行是章回标题时返回目录用的标题；页码/魔术字返回 "drop"。"""
    stripped = line.strip()
    if not stripped:
        return None
    if _PAGE_MARKER_RE.match(stripped) or _MAGIC_WORD_RE.match(stripped):
        return "drop"
    wrapped = _WIKI_HEADING_RE.match(stripped)
    if wrapped:
        inner = wrapped.group(1).strip()
        if not inner:
            return "drop"
        if re.fullmatch(r"[0-9]+", inner):
            return "drop"
        return inner[:80]
    if HEADING_RE.match(stripped):
        return stripped[:80]
    if len(stripped) > 80:
        return None
    core = _WRAP_RE.sub("", stripped).strip()
    if core and core != stripped and HEADING_RE.match(core):
        return core[:80]
    return None


_INLINE_MARKUP = (
    (re.compile(r"\{\{[^{}]*\}\}"), ""),
    (re.compile(r"\[\[[^\]|]*\|([^\]]*)\]\]"), r"\1"),
    (re.compile(r"\[\[([^\]|]*)\]\]"), r"\1"),
    (re.compile(r"<ref\b[^>]*>.*?</ref>", re.IGNORECASE | re.DOTALL), ""),
    (re.compile(r"<ref\b[^>]*/>", re.IGNORECASE), ""),
    (re.compile(r"<br\s*/?>", re.IGNORECASE), "\n"),
    (re.compile(r"'{2,}"), ""),
)


def clean_wiki_line(line: str) -> str:
    """行内维基标记：模板、内链、ref、粗体。"""
    for pattern, replace in _INLINE_MARKUP:
        line = pattern.sub(replace, line)
    return line


_PART_LABELS = "一二三四五六七八九十"


def split_oversize(chapters: list[tuple[str, str]], limit: int = MAX_CHAPTER_CHARS) -> list[tuple[str, str]]:
    """超长章在换行边界切开成（其一）（其二）……避免阅读页一次渲染几十万字。"""
    result: list[tuple[str, str]] = []
    for title, content in chapters:
        if len(content) <= limit:
            result.append((title, content))
            continue
        parts: list[str] = []
        start = 0
        while start < len(content):
            end = min(start + limit, len(content))
            if end < len(content):
                cut = content.rfind("\n", start + limit // 2, end)
                if cut > start:
                    end = cut
            piece = content[start:end].strip()
            if piece:
                parts.append(piece)
            start = end
        for index, piece in enumerate(parts):
            label = title
            if len(parts) > 1:
                mark = _PART_LABELS[index] if index < len(_PART_LABELS) else str(index + 1)
                label = f"{title}（{mark}）"[:80]
            result.append((label, piece))
    return result


def split_txt(text: str) -> list[tuple[str, str]]:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    chapters: list[tuple[str, list[str]]] = []
    title = None
    buffer: list[str] = []
    for line in lines:
        found = heading_title(line)
        if found == "drop":
            continue
        if found:
            if title is not None:
                chapters.append((title, buffer))
            title = found
            buffer = []
        else:
            if title is None:
                title = "正文"
            buffer.append(clean_wiki_line(line))
    if title is not None:
        chapters.append((title, buffer))
    cleaned: list[tuple[str, str]] = []
    for name, body_lines in chapters:
        body = "\n".join(body_lines).strip()
        if body:
            cleaned.append((name, body))
    if not cleaned:
        body = text.strip()
        if body:
            cleaned.append(("正文", body))
    return split_oversize(cleaned)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _xml_text(payload: bytes) -> ElementTree.Element:
    return ElementTree.fromstring(payload)


def _read_member(archive: zipfile.ZipFile, name: str) -> bytes:
    info = archive.getinfo(name)
    if info.file_size > MAX_EPUB_MEMBER_BYTES:
        raise BookTooLarge(name)
    return archive.read(name)


def epub_chapters(payload: bytes) -> list[tuple[str, str]] | None:
    if not payload.startswith(b"PK"):
        return None
    try:
        archive = zipfile.ZipFile(io.BytesIO(payload))
    except zipfile.BadZipFile:
        return None
    infos = archive.infolist()
    if len(infos) > MAX_EPUB_MEMBERS or sum(info.file_size for info in infos) > MAX_EPUB_TOTAL_BYTES:
        raise BookTooLarge("epub")
    names = {info.filename for info in infos}
    if "META-INF/container.xml" not in names:
        return None
    container = _xml_text(_read_member(archive, "META-INF/container.xml"))
    rootfile = None
    for node in container.iter():
        if _local(node.tag) == "rootfile" and node.attrib.get("full-path"):
            rootfile = node.attrib["full-path"]
            break
    if not rootfile or rootfile not in names:
        return None
    opf = _xml_text(_read_member(archive, rootfile))
    base = str(Path(rootfile).parent)
    if base == ".":
        base = ""
    manifest: dict[str, str] = {}
    for node in opf.iter():
        if _local(node.tag) == "item" and node.attrib.get("id") and node.attrib.get("href"):
            href = node.attrib["href"]
            path = f"{base}/{href}" if base else href
            manifest[node.attrib["id"]] = path
    order: list[str] = []
    for node in opf.iter():
        if _local(node.tag) == "itemref" and node.attrib.get("idref"):
            order.append(node.attrib["idref"])
    chapters: list[tuple[str, str]] = []
    index = 1
    for item_id in order:
        if len(chapters) >= MAX_CHAPTERS:
            break
        path = manifest.get(item_id)
        if not path or path not in names:
            continue
        raw = _read_member(archive, path)
        try:
            html = raw.decode("utf-8")
        except UnicodeDecodeError:
            try:
                html = raw.decode("gbk")
            except UnicodeDecodeError:
                continue
        parser = _TextExtractor()
        parser.feed(html)
        text = re.sub(r"\n{3,}", "\n\n", "".join(parser.parts)).strip()
        if not text:
            continue
        first = text.split("\n", 1)[0].strip()[:80] or f"第{index}章"
        chapters.append((first, text))
        index += 1
    return split_oversize(chapters) if chapters else None


def looks_like_txt(payload: bytes, filename: str) -> bool:
    suffix = Path(filename).suffix.lower()
    if suffix != ".txt":
        return False
    if payload.startswith(b"PK") or payload.startswith(b"MZ"):
        return False
    return True


def looks_like_epub(payload: bytes, filename: str) -> bool:
    if Path(filename).suffix.lower() != ".epub" or not payload.startswith(b"PK"):
        return False
    try:
        archive = zipfile.ZipFile(io.BytesIO(payload))
    except zipfile.BadZipFile:
        return False
    return "META-INF/container.xml" in archive.namelist()


def gray_cover() -> bytes:
    """600×800 灰底书封。不画书名，书名由页面上的文字叠上去。"""
    width, height = 600, 800
    image = Image.new("RGB", (width, height), "#8B8B8B")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 36, height - 1), fill="#6A6A6A")
    draw.rectangle((28, 0, 44, height - 1), fill="#A3A3A3")
    draw.rectangle((width - 26, 14, width - 1, height - 15), fill="#D5D5D5")
    draw.line((width - 16, 14, width - 16, height - 15), fill="#9A9A9A")
    draw.line((width - 8, 14, width - 8, height - 15), fill="#EEEEEE")
    draw.rounded_rectangle((72, 56, width - 48, height - 56), radius=6, outline="#5E5E5E", width=4)
    draw.rounded_rectangle((86, 70, width - 62, height - 70), radius=4, outline="#B5B5B5", width=2)
    for cx, cy in ((108, 96), (width - 96, 96), (108, height - 96), (width - 96, height - 96)):
        draw.polygon([(cx, cy - 7), (cx + 7, cy), (cx, cy + 7), (cx - 7, cy)], fill="#6A6A6A")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def default_avatar() -> bytes:
    """256 灰底人像。头和肩都画在画布里面，避免肩膀被底边切掉。"""
    image = Image.new("RGB", (256, 256), "#9A9A9A")
    draw = ImageDraw.Draw(image)
    draw.ellipse((88, 44, 168, 124), fill="#5C5C5C")
    # 椭圆下半截在画布外，只取上半，底边落在 y=248，是一条完整的肩线。
    draw.pieslice((36, 132, 220, 364), 180, 360, fill="#5C5C5C")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def cover_png(payload: bytes, max_side: int = 1200) -> bytes:
    """封面统一重编码成 PNG：去掉多语言混排包，压掉超大尺寸。"""
    image = Image.open(io.BytesIO(payload)).convert("RGB")
    image.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def square_png(payload: bytes, size: int) -> bytes:
    image = Image.open(io.BytesIO(payload)).convert("RGBA")
    width, height = image.size
    side = min(width, height)
    left = (width - side) // 2
    top = (height - side) // 2
    cropped = image.crop((left, top, left + side, top + side)).resize((size, size), Image.Resampling.LANCZOS)
    background = Image.new("RGB", (size, size), "#FFFFFF")
    background.paste(cropped, mask=cropped.getchannel("A"))
    buffer = io.BytesIO()
    background.save(buffer, format="PNG")
    return buffer.getvalue()


def sniff_image(payload: bytes) -> str | None:
    if payload.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if payload.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if payload.startswith(b"RIFF") and payload[8:12] == b"WEBP":
        return "webp"
    return None
