"""将答辩手册 Markdown 转换为排版精美的 Word 文档（A4 / 中文样式 / 单元格内边距 / 语法高亮代码块 / 重点提示框 / 页眉页脚）。

用法：
  python build_defense_docx.py            # 转换 答辩材料/01..03 三份 md
  python build_defense_docx.py --check    # 顺便转换 00-事实底稿.md 做校验
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor
from pygments import lex
from pygments.lexers import (
    BashLexer,
    IniLexer,
    JavascriptLexer,
    NginxConfLexer,
    PowerShellLexer,
    PythonLexer,
    TextLexer,
    YamlLexer,
)
from pygments.token import Token

BASE = Path(__file__).resolve().parent
INK = RGBColor(0x1F, 0x23, 0x28)
ACCENT = RGBColor(0x8C, 0x2F, 0x28)       # 朱砂红（主标题与强调）
LINK_BLUE = RGBColor(0x09, 0x69, 0xDA)    # 科技蓝（行内代码/重点）
GOLD_HEX = "B8894A"
GRAY = RGBColor(0x57, 0x60, 0x6A)

CODE_BG = "F6F8FA"
CALLOUT_BG = "FBF7EE"
HEAD_BG = "EFE4D2"
TABLE_BG = "FAF7F2"

BODY_FONT = "微软雅黑"
HEAD_FONT = "微软雅黑"
CODE_FONT = "Consolas"

# VS Code Light+ 语法高亮色板
SYNTAX_COLORS = {
    Token.Keyword: RGBColor(0xAF, 0x00, 0xDB),
    Token.Keyword.Type: RGBColor(0x00, 0x00, 0xFF),
    Token.Keyword.Constant: RGBColor(0x00, 0x00, 0xFF),
    Token.Keyword.Declaration: RGBColor(0x00, 0x00, 0xFF),
    Token.Keyword.Namespace: RGBColor(0xAF, 0x00, 0xDB),
    Token.Literal.String: RGBColor(0xA3, 0x15, 0x15),
    Token.Literal.Number: RGBColor(0x09, 0x86, 0x58),
    Token.Comment: RGBColor(0x00, 0x80, 0x00),
    Token.Name.Class: RGBColor(0x26, 0x7F, 0x99),
    Token.Name.Function: RGBColor(0x79, 0x5E, 0x26),
    Token.Name.Decorator: RGBColor(0x80, 0x80, 0x00),
    Token.Name.Builtin: RGBColor(0x26, 0x7F, 0x99),
    Token.Name.Variable: RGBColor(0x00, 0x10, 0x80),
    Token.Name.Attribute: RGBColor(0x04, 0x51, 0xA5),
    Token.Name.Tag: RGBColor(0x80, 0x00, 0x00),
    Token.Operator: RGBColor(0x24, 0x29, 0x2F),
}
DEFAULT_CODE_COLOR = RGBColor(0x24, 0x29, 0x2F)

LEXERS = {
    "js": JavascriptLexer(),
    "javascript": JavascriptLexer(),
    "py": PythonLexer(),
    "python": PythonLexer(),
    "ps1": PowerShellLexer(),
    "powershell": PowerShellLexer(),
    "bash": BashLexer(),
    "sh": BashLexer(),
    "nginx": NginxConfLexer(),
    "ini": IniLexer(),
    "yaml": YamlLexer(),
    "yml": YamlLexer(),
}


# ---------------------------------------------------------------- 底层样式工具
def set_east_asia(run, font: str, ascii_font: str | None = None) -> None:
    af = ascii_font or font
    run.font.name = af
    rpr = run._element.get_or_add_rPr()
    fonts = rpr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rpr.append(fonts)
    fonts.set(qn("w:eastAsia"), font)
    fonts.set(qn("w:ascii"), af)
    fonts.set(qn("w:hAnsi"), af)


def shade(element, fill: str) -> None:
    pr = element.get_or_add_pPr() if hasattr(element, "get_or_add_pPr") else element
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    pr.append(shd)


def cell_shade(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    tc_pr.append(shd)


def set_cell_margins(cell, top: int = 80, bottom: int = 80, left: int = 120, right: int = 120) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = parse_xml(
        f'<w:tcMar {nsdecls("w")}>'
        f'<w:top w:w="{top}" w:type="dxa"/>'
        f'<w:left w:w="{left}" w:type="dxa"/>'
        f'<w:bottom w:w="{bottom}" w:type="dxa"/>'
        f'<w:right w:w="{right}" w:type="dxa"/>'
        "</w:tcMar>"
    )
    tc_pr.append(tc_mar)


def set_table_borders(table, border_color: str = "D8CFC2") -> None:
    tbl_pr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="6" w:space="0" w:color="{GOLD_HEX}"/>'
        f'<w:bottom w:val="single" w:sz="6" w:space="0" w:color="{GOLD_HEX}"/>'
        f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="{border_color}"/>'
        f'<w:left w:val="none"/>'
        f'<w:right w:val="none"/>'
        f'<w:insideV w:val="single" w:sz="4" w:space="0" w:color="{border_color}"/>'
        "</w:tblBorders>"
    )
    tbl_pr.append(borders)


def add_field(paragraph, code: str) -> None:
    run = paragraph.add_run()
    set_east_asia(run, BODY_FONT)
    run.font.size = Pt(9)
    run.font.color.rgb = GRAY
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = code
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    text = OxmlElement("w:t")
    text.text = "1"
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run._r.append(fld_begin)
    run._r.append(instr)
    run._r.append(fld_sep)
    run._r.append(text)
    run._r.append(fld_end)


def page_bottom_border(paragraph, color: str = GOLD_HEX, sz: str = "6") -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    borders = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), sz)
    bottom.set(qn("w:space"), "4")
    bottom.set(qn("w:color"), color)
    borders.append(bottom)
    p_pr.append(borders)


# ---------------------------------------------------------------- 文档骨架
def setup_document() -> Document:
    doc = Document()
    section = doc.sections[0]
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(2.2)
    section.bottom_margin = Cm(2.0)
    section.left_margin = Cm(2.1)
    section.right_margin = Cm(2.1)
    section.header_distance = Cm(1.2)
    section.footer_distance = Cm(1.1)
    section.different_first_page_header_footer = True

    normal = doc.styles["Normal"]
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = INK
    normal.font.name = BODY_FONT
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), BODY_FONT)
    normal.paragraph_format.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
    normal.paragraph_format.line_spacing = 1.38
    normal.paragraph_format.space_after = Pt(4)
    normal.paragraph_format.space_before = Pt(0)

    for name, size, color, before, after in (
        ("Heading 1", 15, ACCENT, 14, 6),
        ("Heading 2", 12.5, INK, 10, 4),
        ("Heading 3", 11, INK, 8, 3),
    ):
        style = doc.styles[name]
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = color
        style.font.name = HEAD_FONT
        style.element.rPr.rFonts.set(qn("w:eastAsia"), HEAD_FONT)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True

    return doc


def add_header_footer(doc: Document, title: str) -> None:
    section = doc.sections[0]
    header = section.header.paragraphs[0]
    header.text = ""
    run = header.add_run(f"在线阅读系统 · {title}")
    set_east_asia(run, BODY_FONT)
    run.font.size = Pt(9)
    run.font.color.rgb = GRAY
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    page_bottom_border(header, color="E2D9C8", sz="4")

    footer = section.footer.paragraphs[0]
    footer.text = ""
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    left = footer.add_run("第 ")
    set_east_asia(left, BODY_FONT)
    left.font.size = Pt(9)
    left.font.color.rgb = GRAY
    add_field(footer, "PAGE")
    mid = footer.add_run(" 页 · 共 ")
    set_east_asia(mid, BODY_FONT)
    mid.font.size = Pt(9)
    mid.font.color.rgb = GRAY
    add_field(footer, "NUMPAGES")
    tail = footer.add_run(" 页")
    set_east_asia(tail, BODY_FONT)
    tail.font.size = Pt(9)
    tail.font.color.rgb = GRAY


def add_cover(doc: Document, title: str, subtitle: str, role: str) -> None:
    for _ in range(3):
        doc.add_paragraph()

    badge = doc.add_paragraph()
    badge.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = badge.add_run("《软件工程》实验二 · 课程项目答辩材料")
    set_east_asia(run, HEAD_FONT)
    run.font.size = Pt(11.5)
    run.font.color.rgb = GRAY

    doc.add_paragraph()
    head = doc.add_paragraph()
    head.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = head.add_run(title)
    set_east_asia(run, HEAD_FONT)
    run.font.size = Pt(28)
    run.font.bold = True
    run.font.color.rgb = ACCENT

    sub = doc.add_paragraph()
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub.paragraph_format.space_before = Pt(6)
    run = sub.add_run(subtitle)
    set_east_asia(run, HEAD_FONT)
    run.font.size = Pt(13.5)
    run.font.color.rgb = INK

    line = doc.add_paragraph()
    line.alignment = WD_ALIGN_PARAGRAPH.CENTER
    line.paragraph_format.space_before = Pt(10)
    line.paragraph_format.space_after = Pt(18)
    page_bottom_border(line, color=GOLD_HEX, sz="12")

    for _ in range(2):
        doc.add_paragraph()

    for label, value in (
        ("项 目 名 称", "在线阅读系统（Vue 3 + Flask + SQLite）"),
        ("答 辩 角 色", role),
        ("专 业 班 级", "数据科学与大数据技术"),
        ("小 组 成 员", "阮心一（20245080910090）等三人协作"),
        ("指 导 教 师", "张昕昕"),
        ("完 成 时 间", "2026 年 11 月"),
    ):
        para = doc.add_paragraph()
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        para.paragraph_format.space_after = Pt(6)
        label_run = para.add_run(f"{label}：")
        set_east_asia(label_run, HEAD_FONT)
        label_run.font.size = Pt(10.5)
        label_run.font.bold = True
        label_run.font.color.rgb = GRAY
        value_run = para.add_run(value)
        set_east_asia(value_run, BODY_FONT)
        value_run.font.size = Pt(10.5)
        value_run.font.color.rgb = INK

    doc.add_page_break()


# ---------------------------------------------------------------- 行内解析
INLINE_RE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`)")
CODE_RE = re.compile(r"(`[^`]+`)")


def add_bold_with_code(paragraph, text: str, base_size: float, code_size: float | None) -> None:
    for piece in CODE_RE.split(text):
        if not piece:
            continue
        if piece.startswith("`") and piece.endswith("`") and len(piece) > 2:
            run = paragraph.add_run(piece[1:-1])
            set_east_asia(run, BODY_FONT, CODE_FONT)
            run.font.size = Pt(code_size if code_size is not None else base_size - 0.8)
            run.font.bold = True
            run.font.color.rgb = LINK_BLUE
        else:
            run = paragraph.add_run(piece)
            set_east_asia(run, HEAD_FONT)
            run.font.size = Pt(base_size)
            run.font.bold = True
            run.font.color.rgb = INK


def add_inline(
    paragraph,
    text: str,
    base_size: float = 10.5,
    color: RGBColor | None = None,
    code_size: float | None = None,
) -> None:
    text = text.replace("<br>", "\n").replace("<br/>", "\n")
    for piece in INLINE_RE.split(text):
        if not piece:
            continue
        if piece.startswith("**") and piece.endswith("**") and len(piece) > 4:
            add_bold_with_code(paragraph, piece[2:-2], base_size, code_size)
            if color is not None and paragraph.runs:
                paragraph.runs[-1].font.color.rgb = color
            continue
        elif piece.startswith("`") and piece.endswith("`") and len(piece) > 2:
            token = piece[1:-1]
            run = paragraph.add_run(token)
            set_east_asia(run, BODY_FONT, CODE_FONT)
            run.font.size = Pt(code_size if code_size is not None else base_size - 0.8)
            run.font.color.rgb = LINK_BLUE if len(token) <= 24 else RGBColor(0x37, 0x41, 0x51)
        else:
            run = paragraph.add_run(piece)
            set_east_asia(run, BODY_FONT)
            run.font.size = Pt(base_size)
            run.font.color.rgb = color if color is not None else INK


# ---------------------------------------------------------------- 块解析
def parse_table(lines: list[str], start: int) -> tuple[list[list[str]], int]:
    rows: list[list[str]] = []
    index = start
    while index < len(lines) and lines[index].strip().startswith("|"):
        raw = lines[index].strip()
        if re.fullmatch(r"\|[\s:\-|]+\|", raw):
            index += 1
            continue
        cells = [cell.strip() for cell in raw.strip("|").split("|")]
        rows.append(cells)
        index += 1
    return rows, index


def add_table(doc: Document, rows: list[list[str]]) -> None:
    if not rows:
        return
    cols = max(len(row) for row in rows)
    total_cm = 16.8
    weights = []
    for col in range(cols):
        cells = [re.sub(r"[*`]|<br/?>", " ", row[col]) for row in rows if col < len(row)]
        lens = [len(cell) for cell in cells]
        avg = sum(lens) / max(1, len(lens))
        longest = 0
        for cell in cells:
            for token in re.split(r"[\s，。、；：/／|｜()（）\[\]【】]+", cell):
                longest = max(longest, len(token))
        desired = max(avg * 0.85, longest * 1.25, 3.0)
        weights.append(desired ** 0.85)
    total_weight = sum(weights) or 1
    widths = [max(1.8, total_cm * weight / total_weight) for weight in weights]
    scale = total_cm / sum(widths)
    widths = [width * scale for width in widths]

    table = doc.add_table(rows=len(rows), cols=cols)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    set_table_borders(table)
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    table._tbl.tblPr.append(layout)

    for row_index, row in enumerate(rows):
        table_row = table.rows[row_index]
        tr_pr = table_row._tr.get_or_add_trPr()
        tr_pr.append(OxmlElement("w:cantSplit"))
        if row_index == 0:
            tr_pr.append(OxmlElement("w:tblHeader"))
        for col_index in range(cols):
            cell = table.cell(row_index, col_index)
            cell.width = Cm(widths[col_index])
            set_cell_margins(cell, top=80, bottom=80, left=110, right=110)
            cell.text = ""
            para = cell.paragraphs[0]
            para.paragraph_format.space_after = Pt(1)
            para.paragraph_format.space_before = Pt(1)
            para.paragraph_format.line_spacing = 1.2
            text = row[col_index] if col_index < len(row) else ""
            if row_index == 0:
                cell_shade(cell, HEAD_BG)
                run = para.add_run(re.sub(r"[*`]", "", text))
                set_east_asia(run, HEAD_FONT)
                run.font.bold = True
                run.font.size = Pt(9.5)
                run.font.color.rgb = INK
            else:
                if row_index % 2 == 0:
                    cell_shade(cell, TABLE_BG)
                add_inline(para, text, base_size=9.2, code_size=8.2)
    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_after = Pt(2)
    spacer.paragraph_format.space_before = Pt(0)


def get_token_style(ttype) -> tuple[RGBColor, bool, bool]:
    curr = ttype
    while curr:
        if curr in SYNTAX_COLORS:
            bold = curr in (Token.Keyword, Token.Keyword.Declaration, Token.Keyword.Namespace)
            italic = curr in (Token.Comment, Token.Comment.Single, Token.Comment.Multiline)
            return SYNTAX_COLORS[curr], bold, italic
        curr = curr.parent
    return DEFAULT_CODE_COLOR, False, False


def add_code(doc: Document, block: list[str], lang: str) -> None:
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.left_indent = Cm(0.35)
    paragraph.paragraph_format.right_indent = Cm(0.15)
    paragraph.paragraph_format.space_before = Pt(5)
    paragraph.paragraph_format.space_after = Pt(7)
    paragraph.paragraph_format.line_spacing = 1.18

    shade(paragraph._p, CODE_BG)
    pbdr = parse_xml(
        f'<w:pBdr {nsdecls("w")}>'
        '<w:top w:val="single" w:sz="4" w:space="6" w:color="D0D7DE"/>'
        '<w:left w:val="single" w:sz="18" w:space="8" w:color="0969DA"/>'
        '<w:bottom w:val="single" w:sz="4" w:space="6" w:color="D0D7DE"/>'
        '<w:right w:val="single" w:sz="4" w:space="6" w:color="D0D7DE"/>'
        "</w:pBdr>"
    )
    paragraph._p.get_or_add_pPr().append(pbdr)

    code_text = "\n".join(block)
    lexer = LEXERS.get(lang.lower(), TextLexer())
    for ttype, value in lex(code_text, lexer):
        if not value:
            continue
        color, bold, italic = get_token_style(ttype)
        lines = value.split("\n")
        for idx, seg in enumerate(lines):
            if idx > 0:
                paragraph.add_run().add_break()
            if seg:
                run = paragraph.add_run(seg)
                set_east_asia(run, BODY_FONT, CODE_FONT)
                run.font.size = Pt(8.5)
                run.font.color.rgb = color
                run.bold = bold
                run.italic = italic

    # 去掉 Pygments 末尾自动补充的空换行
    while paragraph.runs and paragraph.runs[-1].text == "" and len(paragraph.runs[-1]._r) > 0:
        last_r = paragraph.runs[-1]._r
        if last_r.find(qn("w:br")) is not None:
            last_r.getparent().remove(last_r)
        else:
            break


def add_callout(doc: Document, lines: list[str]) -> None:
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.left_indent = Cm(0.35)
    paragraph.paragraph_format.right_indent = Cm(0.2)
    paragraph.paragraph_format.space_before = Pt(4)
    paragraph.paragraph_format.space_after = Pt(6)
    paragraph.paragraph_format.line_spacing = 1.32
    shade(paragraph._p, CALLOUT_BG)
    pbdr = parse_xml(
        f'<w:pBdr {nsdecls("w")}>'
        f'<w:left w:val="single" w:sz="18" w:space="8" w:color="{GOLD_HEX}"/>'
        '<w:top w:val="single" w:sz="4" w:space="4" w:color="E8DFCE"/>'
        '<w:bottom w:val="single" w:sz="4" w:space="4" w:color="E8DFCE"/>'
        '<w:right w:val="single" w:sz="4" w:space="6" w:color="E8DFCE"/>'
        "</w:pBdr>"
    )
    paragraph._p.get_or_add_pPr().append(pbdr)
    combined = " ".join(line.lstrip("> ").strip() for line in lines)
    add_inline(paragraph, combined, base_size=10.0, color=RGBColor(0x3B, 0x35, 0x2E))


def add_toc(doc: Document, entries: list[tuple[int, str]]) -> None:
    title = doc.add_paragraph()
    title.paragraph_format.space_before = Pt(2)
    title.paragraph_format.space_after = Pt(12)
    run = title.add_run("目　录")
    set_east_asia(run, HEAD_FONT)
    run.font.size = Pt(16)
    run.font.bold = True
    run.font.color.rgb = ACCENT
    page_bottom_border(title, color=GOLD_HEX, sz="8")

    for level, entry in entries:
        para = doc.add_paragraph()
        if level == 2:
            para.paragraph_format.left_indent = Cm(0.2)
            para.paragraph_format.space_before = Pt(5)
            para.paragraph_format.space_after = Pt(2)
            run = para.add_run(entry)
            set_east_asia(run, HEAD_FONT)
            run.font.size = Pt(11)
            run.font.bold = True
            run.font.color.rgb = INK
        else:
            para.paragraph_format.left_indent = Cm(0.85)
            para.paragraph_format.space_before = Pt(0)
            para.paragraph_format.space_after = Pt(1.5)
            run = para.add_run(entry)
            set_east_asia(run, BODY_FONT)
            run.font.size = Pt(9.8)
            run.font.color.rgb = GRAY

    doc.add_page_break()


def collect_headings(lines: list[str]) -> list[tuple[int, str]]:
    entries: list[tuple[int, str]] = []
    in_code = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        if stripped.startswith("## "):
            entries.append((2, stripped[3:].strip()))
        elif stripped.startswith("### "):
            entries.append((3, stripped[4:].strip()))
    return entries


def convert(md_path: Path, docx_path: Path, title: str, subtitle: str, role: str) -> None:
    text = md_path.read_text(encoding="utf-8")
    lines = text.splitlines()
    doc = setup_document()
    add_header_footer(doc, title)
    add_cover(doc, title, subtitle, role)
    add_toc(doc, collect_headings(lines))

    index = 0
    first_heading_done = False

    while index < len(lines):
        line = lines[index]
        stripped = line.strip()

        if stripped.startswith("```"):
            lang = stripped[3:].strip()
            block: list[str] = []
            index += 1
            while index < len(lines) and not lines[index].strip().startswith("```"):
                block.append(lines[index].rstrip())
                index += 1
            index += 1
            add_code(doc, block, lang)
            continue

        if not stripped:
            index += 1
            continue

        heading = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if heading:
            level = len(heading.group(1))
            text_value = heading.group(2).strip()
            if level == 1 and not first_heading_done:
                first_heading_done = True
                index += 1
                continue
            style = "Heading 1" if level <= 2 else ("Heading 2" if level == 3 else "Heading 3")
            para = doc.add_paragraph(style=style)
            # 仅在最后一章「速记卡」前主动换页，方便单独打印携带；其余章节自然衔接无空白
            if style == "Heading 1" and ("速记卡" in text_value or text_value.startswith("8.")):
                para.paragraph_format.page_break_before = True
            add_inline(para, text_value, base_size=15 if style == "Heading 1" else (12.5 if style == "Heading 2" else 11))
            for run in para.runs:
                run.font.bold = True
                run.font.color.rgb = ACCENT if style == "Heading 1" else INK
            if style == "Heading 1":
                page_bottom_border(para, color=GOLD_HEX, sz="6")
            first_heading_done = True
            index += 1
            continue

        if stripped.startswith("|") and index + 1 < len(lines) and re.match(r"^\|[\s:\-|]+\|$", lines[index + 1].strip()):
            rows, index = parse_table(lines, index)
            add_table(doc, rows)
            continue

        if stripped.startswith(">"):
            quote_lines = []
            while index < len(lines) and lines[index].strip().startswith(">"):
                quote_lines.append(lines[index].strip())
                index += 1
            add_callout(doc, quote_lines)
            continue

        if re.match(r"^([-*+])\s+", stripped):
            indent = len(line) - len(line.lstrip())
            bullet_level = 1 if indent < 2 else 2
            para = doc.add_paragraph(style="List Bullet" if bullet_level == 1 else "List Bullet 2")
            para.paragraph_format.space_after = Pt(2.5)
            para.paragraph_format.line_spacing = 1.35
            add_inline(para, re.sub(r"^([-*+])\s+", "", stripped))
            index += 1
            continue

        if re.match(r"^\d+\.\s+", stripped):
            para = doc.add_paragraph()
            para.paragraph_format.left_indent = Cm(0.55)
            para.paragraph_format.first_line_indent = Cm(-0.55)
            para.paragraph_format.space_after = Pt(2.5)
            para.paragraph_format.line_spacing = 1.35
            add_inline(para, stripped)
            index += 1
            continue

        if re.fullmatch(r"[-*_]{3,}", stripped):
            index += 1
            continue

        para = doc.add_paragraph()
        para.paragraph_format.space_after = Pt(4.5)
        para.paragraph_format.line_spacing = 1.38
        add_inline(para, stripped)
        index += 1

    doc.save(str(docx_path))
    print(f"OK  {docx_path.name}  {docx_path.stat().st_size / 1024:.0f} KB")


TARGETS = [
    ("01-答辩手册-产品.md", "01-答辩手册-产品.docx", "答辩手册 · 产品", "需求调研、冲突裁决、UML 建模与接口契约", "产品 / 系统分析与建模"),
    ("02-答辩手册-前端.md", "02-答辩手册-前端.docx", "答辩手册 · 前端", "Vue 3 阅读器交互、视觉系统、静态演示与一键启动", "前端 / 交互与工程交付"),
    ("03-答辩手册-后端.md", "03-答辩手册-后端.docx", "答辩手册 · 后端", "Flask 服务、SQLite 数据层、纵深安全与并发控制", "后端 / 服务、安全与运维"),
]


def main() -> int:
    check = "--check" in sys.argv
    produced = 0
    for md_name, docx_name, title, subtitle, role in TARGETS:
        md_path = BASE / md_name
        if not md_path.is_file():
            print(f"MISS {md_name}")
            continue
        convert(md_path, BASE / docx_name, title, subtitle, role)
        produced += 1
    if check:
        fact = BASE / "00-事实底稿.md"
        if fact.is_file():
            convert(fact, BASE / "_check-事实底稿.docx", "事实底稿（校验）", "仅供校验排版，非答辩交付物", "项目基线")
    print(f"done: {produced}/{len(TARGETS)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
