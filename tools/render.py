"""문서 렌더러: 하나의 "문서 구조(dict)"를 PDF 와 PPTX 두 형식으로 똑같이 만들어 낸다.

[이 파일이 하는 일]
  - render_pdf(doc, path, images)  : reportlab 으로 A4 PDF (표지 · 목차 · 본문 · 쪽번호)
  - render_pptx(doc, path, images) : python-pptx 로 16:9 슬라이드 (표지 · 목차 · 본문)
[입력] doc 딕셔너리 (tools/content.py 에서 만듦), 이미지 경로 사전
[출력] .pdf / .pptx 파일
[연결되는 파일] tools/build_docs.py 가 호출한다.

doc 구조
--------
doc = {"file": "파일이름(확장자 제외)", "title": "문서 제목", "subtitle": "부제", "meta": [("항목","값"),...],
       "sections": [{"title": "1. 개요", "blocks": [블록, ...]}, ...]}
블록 종류:
  ("p", "문단 글")                      일반 문단
  ("bul", ["항목", ...])                글머리 기호 목록
  ("tbl", [헤더...], [[셀...], ...], [열 너비 비율...])   표
  ("img", "이미지키", "그림 설명")      그림 (이미지는 diagrams.py 가 만든 PNG)

왜 한 구조에서 두 형식을 만드는가: PDF 와 PPTX 내용이 어긋나지 않게 하고, 문서를 고칠 때 한 곳만 고치면 되게 하기 위함.
"""
from __future__ import annotations

import math

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.util import Emu, Inches, Pt
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
                                KeepTogether)
from reportlab.platypus.tableofcontents import TableOfContents

# PDF 에서 한글을 쓰려면 한글이 들어 있는 TTF 글꼴을 직접 등록해야 한다(기본 글꼴은 한글이 네모로 나옴).
pdfmetrics.registerFont(TTFont("Malgun", "C:/Windows/Fonts/malgun.ttf"))
pdfmetrics.registerFont(TTFont("Malgun-Bold", "C:/Windows/Fonts/malgunbd.ttf"))
pdfmetrics.registerFontFamily("Malgun", normal="Malgun", bold="Malgun-Bold", italic="Malgun", boldItalic="Malgun-Bold")

NAVY = colors.HexColor("#1e3a8a")
LIGHT = colors.HexColor("#dbeafe")
GRID = colors.HexColor("#94a3b8")


def _esc(t: str) -> str:
    """reportlab Paragraph 는 일부 HTML 태그를 해석하므로 &, <, > 를 안전하게 바꾼다."""
    return str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br/>")


# ===========================================================================
# PDF
# ===========================================================================
class _Doc(SimpleDocTemplate):
    """제목(Heading1)이 나올 때마다 목차(TOC)에 알리는 문서 클래스. (multiBuild 로 2번 조판해 쪽번호를 채운다)"""

    def afterFlowable(self, flowable):
        if isinstance(flowable, Paragraph) and flowable.style.name == "H1":
            self.notify("TOCEntry", (0, flowable.getPlainText(), self.page))


def render_pdf(doc: dict, path: str, images: dict) -> None:
    base = ParagraphStyle("base", fontName="Malgun", fontSize=10, leading=15)
    st = {
        "p": ParagraphStyle("p", parent=base, spaceAfter=6),
        "cell": ParagraphStyle("cell", parent=base, fontSize=8.5, leading=11.5),
        "hcell": ParagraphStyle("hcell", parent=base, fontName="Malgun-Bold", fontSize=8.5, leading=11.5,
                                textColor=colors.white),
        "H1": ParagraphStyle("H1", parent=base, fontName="Malgun-Bold", fontSize=16, leading=22, textColor=NAVY,
                             spaceBefore=10, spaceAfter=8),
        "cap": ParagraphStyle("cap", parent=base, fontSize=8.5, textColor=colors.HexColor("#475569"),
                              alignment=TA_CENTER, spaceAfter=8),
        "title": ParagraphStyle("title", parent=base, fontName="Malgun-Bold", fontSize=26, leading=34,
                                alignment=TA_CENTER, textColor=NAVY),
        "sub": ParagraphStyle("sub", parent=base, fontSize=13, leading=20, alignment=TA_CENTER,
                              textColor=colors.HexColor("#475569")),
        "toc": ParagraphStyle("toc", parent=base, fontSize=11, leading=20),
    }

    def footer(canvas, d):
        canvas.saveState()
        canvas.setFont("Malgun", 8)
        canvas.setFillColor(colors.HexColor("#64748b"))
        canvas.drawCentredString(A4[0] / 2, 10 * mm, f"{doc['title']}  |  {d.page}")
        canvas.restoreState()

    story = [Spacer(1, 60 * mm), Paragraph(_esc(doc["title"]), st["title"]), Spacer(1, 8 * mm),
             Paragraph(_esc(doc["subtitle"]), st["sub"]), Spacer(1, 25 * mm)]
    meta = [[Paragraph(_esc(k), st["cell"]), Paragraph(_esc(v), st["cell"])] for k, v in doc["meta"]]
    mt = Table(meta, colWidths=[35 * mm, 100 * mm], hAlign="CENTER")
    mt.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, GRID), ("BACKGROUND", (0, 0), (0, -1), LIGHT),
                            ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    story += [mt, PageBreak(), Paragraph("목차", st["H1"].clone("TOCT", fontSize=18))]
    toc = TableOfContents()
    toc.levelStyles = [st["toc"]]
    story += [toc, PageBreak()]

    avail_w = A4[0] - 36 * mm
    for sec in doc["sections"]:
        story.append(Paragraph(_esc(sec["title"]), st["H1"]))
        for blk in sec["blocks"]:
            kind = blk[0]
            if kind == "p":
                story.append(Paragraph(_esc(blk[1]), st["p"]))
            elif kind == "bul":
                for item in blk[1]:
                    story.append(Paragraph("• " + _esc(item), ParagraphStyle("b", parent=st["p"], leftIndent=12,
                                                                             firstLineIndent=-8, spaceAfter=2)))
                story.append(Spacer(1, 4))
            elif kind == "tbl":
                _, head, rows, widths = blk
                tot = sum(widths)
                data = [[Paragraph(_esc(h), st["hcell"]) for h in head]]
                data += [[Paragraph(_esc(c), st["cell"]) for c in r] for r in rows]
                t = Table(data, colWidths=[avail_w * w / tot for w in widths], repeatRows=1)
                t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), NAVY), ("GRID", (0, 0), (-1, -1), 0.4, GRID),
                                       ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                       ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f1f5f9")])]))
                story += [t, Spacer(1, 8)]
            elif kind == "img":
                from PIL import Image as PILImage
                w, h = PILImage.open(images[blk[1]]).size
                max_h = A4[1] - 70 * mm
                scale = min(avail_w / w, max_h / h)
                story.append(KeepTogether([Image(images[blk[1]], w * scale, h * scale),
                                           Paragraph(_esc(blk[2]), st["cap"])]))

    d = _Doc(path, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=18 * mm, bottomMargin=18 * mm,
             title=doc["title"], author="mini-watchall")
    d.multiBuild(story, onFirstPage=lambda c, dd: None, onLaterPages=footer)


# ===========================================================================
# PPTX
# ===========================================================================
SW, SH = Inches(13.333), Inches(7.5)  # 16:9 슬라이드 크기
FONT = "맑은 고딕"
_NAVY = RGBColor(0x1E, 0x3A, 0x8A)
_GRAY = RGBColor(0x47, 0x55, 0x69)


def _rgb_fill(shape, rgb):
    shape.fill.solid()
    shape.fill.fore_color.rgb = rgb


def _text(tf, text, size, bold=False, color=None, align=None):
    """텍스트 프레임에 글을 쓴다(첫 문단 재사용). 글꼴은 항상 맑은 고딕."""
    p = tf.paragraphs[0] if not tf.paragraphs[0].text and len(tf.paragraphs) == 1 else tf.add_paragraph()
    r = p.add_run()
    r.text = text
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.name = FONT
    if color is not None:
        r.font.color.rgb = color
    if align:
        p.alignment = align
    return p


def _slide(prs, title):
    """제목 띠가 있는 빈 슬라이드를 만든다."""
    s = prs.slides.add_slide(prs.slide_layouts[6])  # 6번 = 빈 레이아웃
    bar = s.shapes.add_shape(1, 0, 0, SW, Inches(0.95))
    _rgb_fill(bar, _NAVY)
    bar.line.fill.background()
    tb = s.shapes.add_textbox(Inches(0.5), Inches(0.12), SW - Inches(1), Inches(0.75))
    tb.text_frame.word_wrap = True
    _text(tb.text_frame, title, 26, True, RGBColor(255, 255, 255))
    return s


def _lines(cell: str, width_in: float, size: int) -> int:
    """셀 글이 몇 줄이 될지 대략 추정(슬라이드 표를 나눌 때 사용). 한글 1글자 ≈ size*0.95pt 폭."""
    chars_per_line = max(1, int(width_in * 72 / (size * 0.95)))
    return sum(max(1, math.ceil(len(seg) / chars_per_line)) for seg in str(cell).split("\n"))


def render_pptx(doc: dict, path: str, images: dict) -> None:
    from PIL import Image as PILImage

    prs = Presentation()
    prs.slide_width, prs.slide_height = SW, SH

    # --- 표지 ---
    s = prs.slides.add_slide(prs.slide_layouts[6])
    bg = s.shapes.add_shape(1, 0, 0, SW, SH)
    _rgb_fill(bg, _NAVY)
    bg.line.fill.background()
    tb = s.shapes.add_textbox(Inches(0.8), Inches(2.2), SW - Inches(1.6), Inches(1.6))
    tb.text_frame.word_wrap = True
    _text(tb.text_frame, doc["title"], 40, True, RGBColor(255, 255, 255), PP_ALIGN.CENTER)
    tb2 = s.shapes.add_textbox(Inches(0.8), Inches(3.9), SW - Inches(1.6), Inches(1.0))
    tb2.text_frame.word_wrap = True
    _text(tb2.text_frame, doc["subtitle"], 20, False, RGBColor(0xBF, 0xDB, 0xFE), PP_ALIGN.CENTER)
    tb3 = s.shapes.add_textbox(Inches(0.8), Inches(5.6), SW - Inches(1.6), Inches(1.2))
    tb3.text_frame.word_wrap = True
    for k, v in doc["meta"]:
        _text(tb3.text_frame, f"{k}: {v}", 13, False, RGBColor(255, 255, 255), PP_ALIGN.CENTER)

    # --- 목차 ---
    s = _slide(prs, "목차")
    tb = s.shapes.add_textbox(Inches(1), Inches(1.4), SW - Inches(2), Inches(5.6))
    tb.text_frame.word_wrap = True
    for sec in doc["sections"]:
        _text(tb.text_frame, sec["title"], 20, False, _GRAY)

    for sec in doc["sections"]:
        blocks = sec["blocks"]
        i = 0
        while i < len(blocks):
            blk = blocks[i]
            kind = blk[0]
            if kind in ("p", "bul"):
                # 연속된 문단·목록을 한 슬라이드에 모으되, 글자 수가 넘치면 슬라이드를 나눈다.
                items, total = [], 0
                while i < len(blocks) and blocks[i][0] in ("p", "bul"):
                    b = blocks[i]
                    new = [("p", b[1])] if b[0] == "p" else [("b", x) for x in b[1]]
                    cost = sum(len(t) // 38 + 1 for _, t in new)
                    if items and total + cost > 13:
                        break
                    items += new
                    total += cost
                    i += 1
                s = _slide(prs, sec["title"])
                tb = s.shapes.add_textbox(Inches(0.6), Inches(1.2), SW - Inches(1.2), Inches(5.9))
                tb.text_frame.word_wrap = True
                for k, t in items:
                    _text(tb.text_frame, ("• " if k == "b" else "") + t, 17 if k == "b" else 18, False, RGBColor(0x1F, 0x29, 0x37))
                    tb.text_frame.paragraphs[-1].space_after = Pt(7)
                continue
            if kind == "tbl":
                _, head, rows, widths = blk
                tot = sum(widths)
                total_w = 12.3
                col_w = [total_w * w / tot for w in widths]
                size = 11
                # 줄 수 예산(≈ 슬라이드 한 장에 들어가는 줄)으로 행을 나눈다.
                chunks, cur, used = [], [], 0
                for r in rows:
                    ln = max(_lines(c, col_w[j], size) for j, c in enumerate(r))
                    if cur and used + ln > 15:
                        chunks.append(cur)
                        cur, used = [], 0
                    cur.append(r)
                    used += ln
                if cur:
                    chunks.append(cur)
                for n, chunk in enumerate(chunks):
                    s = _slide(prs, sec["title"] + (f" ({n + 1}/{len(chunks)})" if len(chunks) > 1 else ""))
                    shp = s.shapes.add_table(len(chunk) + 1, len(head), Inches(0.5), Inches(1.15), Inches(total_w), Inches(0.4))
                    tbl = shp.table
                    for j, w in enumerate(col_w):
                        tbl.columns[j].width = Inches(w)
                    for j, h in enumerate(head):
                        c = tbl.cell(0, j)
                        c.text_frame.text = ""
                        _text(c.text_frame, h, size, True, RGBColor(255, 255, 255))
                        _rgb_fill(c, _NAVY)
                    for ri, r in enumerate(chunk, 1):
                        for j, v in enumerate(r):
                            c = tbl.cell(ri, j)
                            c.text_frame.text = ""
                            c.text_frame.word_wrap = True
                            _text(c.text_frame, str(v), size)
                            _rgb_fill(c, RGBColor(0xF1, 0xF5, 0xF9) if ri % 2 == 0 else RGBColor(255, 255, 255))
                i += 1
                continue
            if kind == "img":
                s = _slide(prs, sec["title"])
                w, h = PILImage.open(images[blk[1]]).size
                max_w, max_h = 12.3, 5.5
                scale = min(max_w / w, max_h / h)
                iw, ih = w * scale, h * scale
                s.shapes.add_picture(images[blk[1]], Inches((13.333 - iw) / 2), Inches(1.15), Inches(iw), Inches(ih))
                cap = s.shapes.add_textbox(Inches(0.6), Inches(1.15 + ih + 0.05), SW - Inches(1.2), Inches(0.5))
                _text(cap.text_frame, blk[2], 12, False, _GRAY, PP_ALIGN.CENTER)
                i += 1
                continue
            i += 1

    prs.save(path)
