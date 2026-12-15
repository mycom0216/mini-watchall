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

[용어]
- reportlab : 파이썬으로 PDF 를 만드는 라이브러리. "플로어블(flowable)" 이라 부르는 조각(문단·표·그림)을 순서대로
              story 목록에 담아 두면, 알아서 쪽을 나눠 배치해 준다.
- python-pptx : 파이썬으로 PowerPoint(.pptx) 를 만드는 라이브러리. 슬라이드마다 도형·글상자·표를 좌표로 직접 배치한다.
- 이 파일의 길이·크기 숫자(예: 13, 15, 38)는 "슬라이드에 글이 넘치지 않도록" 눈대중으로 정한 값이다.
  실제 PowerPoint 로 슬라이드를 이미지로 내보내 눈으로 확인하고 정한 값이다(처음 값은 너무 보수적이라 슬라이드가 많이 비었다).
"""
# 타입 힌트를 문자열처럼 미뤄 해석(예: dict, str 같은 표기를 안전하게 쓰기 위함).
from __future__ import annotations

import math  # math.ceil(올림)을 줄 수 계산에 사용

from pptx import Presentation  # PPTX 파일(프레젠테이션) 객체를 만든다
from pptx.dml.color import RGBColor  # RGB(빨강·초록·파랑) 색을 지정하는 타입
from pptx.enum.text import PP_ALIGN  # 글 정렬(가운데 등) 상수
from pptx.util import Emu, Inches, Pt  # 단위 변환: Inches(인치), Pt(글자 크기 포인트). Emu 는 PPTX 내부 길이 단위
from reportlab.lib import colors  # 색 이름/16진수 색 변환 도구
from reportlab.lib.enums import TA_CENTER  # 가운데 정렬 상수
from reportlab.lib.pagesizes import A4  # A4 용지 크기(포인트 단위 가로·세로)
from reportlab.lib.styles import ParagraphStyle  # 글자 모양(글꼴·크기·줄간격·색)을 정의하는 스타일 객체
from reportlab.lib.units import mm  # 밀리미터 단위(숫자 * mm 로 길이를 쓴다)
from reportlab.pdfbase import pdfmetrics  # PDF 글꼴 등록 도구
from reportlab.pdfbase.ttfonts import TTFont  # TTF 글꼴 파일을 PDF 에 쓸 수 있게 불러오는 클래스
from reportlab.platypus import (CondPageBreak, Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
                                KeepTogether)  # platypus = reportlab 의 "조각 쌓기" 방식 조판 모듈
from reportlab.platypus.tableofcontents import TableOfContents  # 목차 자동 생성기

# PDF 에서 한글을 쓰려면 한글이 들어 있는 TTF 글꼴을 직접 등록해야 한다(기본 글꼴은 한글이 네모로 나옴).
# 이 경로는 Windows 전용이다. 다른 OS 에서 실행하려면 한글 TTF 경로로 바꿔야 한다.
pdfmetrics.registerFont(TTFont("Malgun", "C:/Windows/Fonts/malgun.ttf"))
pdfmetrics.registerFont(TTFont("Malgun-Bold", "C:/Windows/Fonts/malgunbd.ttf"))
# 글꼴 "가족" 등록: 굵게(<b>)나 기울임 태그가 나왔을 때 어떤 글꼴로 바꿀지 알려 준다. 기울임용 한글 글꼴이 없어 보통 글꼴로 대체한다.
pdfmetrics.registerFontFamily("Malgun", normal="Malgun", bold="Malgun-Bold", italic="Malgun", boldItalic="Malgun-Bold")

NAVY = colors.HexColor("#1e3a8a")   # 제목·표 머리글 색(진한 파랑)
LIGHT = colors.HexColor("#dbeafe")  # 표지 정보표의 항목 칸 배경(연한 파랑)
GRID = colors.HexColor("#94a3b8")   # 표 테두리 색(회청색)


def _esc(t: str) -> str:
    """reportlab Paragraph 는 일부 HTML 태그를 해석하므로 &, <, > 를 안전하게 바꾼다.

    예: 글 안에 "a<b" 가 있으면 태그 시작으로 오해해 오류가 난다 → "a&lt;b" 로 바꾸면 글자 그대로 출력된다.
    순서가 중요하다: & 를 "먼저" 바꿔야 뒤에서 만든 &lt; 의 & 가 다시 바뀌지 않는다. 줄바꿈(\\n)은 <br/> 로 바꾼다.
    """
    return str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br/>")


# ===========================================================================
# PDF
# ===========================================================================
class _Doc(SimpleDocTemplate):
    """제목(Heading1)이 나올 때마다 목차(TOC)에 알리는 문서 클래스. (multiBuild 로 2번 조판해 쪽번호를 채운다)

    SimpleDocTemplate 을 "상속"해서 기본 기능은 그대로 쓰고 afterFlowable 한 가지만 덧붙였다.
    afterFlowable 은 reportlab 이 조각(플로어블) 하나를 페이지에 놓을 때마다 자동으로 불러 주는 훅(hook, 끼어들 자리)이다.
    """

    def afterFlowable(self, flowable):
        # 방금 놓인 조각이 "H1 스타일 문단(=큰 제목)"이면 목차에 (단계 0, 제목 글, 현재 쪽번호)를 알린다.
        if isinstance(flowable, Paragraph) and flowable.style.name == "H1":
            self.notify("TOCEntry", (0, flowable.getPlainText(), self.page))


def render_pdf(doc: dict, path: str, images: dict) -> None:
    """doc 구조를 읽어 A4 PDF 를 path 에 저장한다. images 는 {이미지키: PNG 경로} 사전."""
    base = ParagraphStyle("base", fontName="Malgun", fontSize=10, leading=15)  # leading = 줄 간격(포인트). 글자 크기보다 커야 읽기 편하다
    st = {  # 용도별 글자 스타일 모음. parent=base 는 "base 를 물려받고 바뀐 부분만 지정"한다는 뜻
        "p": ParagraphStyle("p", parent=base, spaceAfter=6),   # 일반 문단(아래 여백 6)
        "cell": ParagraphStyle("cell", parent=base, fontSize=8.5, leading=11.5),   # 표 안 글
        "hcell": ParagraphStyle("hcell", parent=base, fontName="Malgun-Bold", fontSize=8.5, leading=11.5,
                                textColor=colors.white),   # 표 머리글(흰 굵은 글씨, 진한 배경 위)
        "H1": ParagraphStyle("H1", parent=base, fontName="Malgun-Bold", fontSize=16, leading=22, textColor=NAVY,
                             spaceBefore=10, spaceAfter=8),   # 큰 제목. 이름이 "H1" 인 것이 afterFlowable 에서 목차 대상이 된다
        "cap": ParagraphStyle("cap", parent=base, fontSize=8.5, textColor=colors.HexColor("#475569"),
                              alignment=TA_CENTER, spaceAfter=8),   # 그림 설명(작은 회색 가운데 정렬)
        "title": ParagraphStyle("title", parent=base, fontName="Malgun-Bold", fontSize=26, leading=34,
                                alignment=TA_CENTER, textColor=NAVY),   # 표지 제목
        "sub": ParagraphStyle("sub", parent=base, fontSize=13, leading=20, alignment=TA_CENTER,
                              textColor=colors.HexColor("#475569")),   # 표지 부제
        "toc": ParagraphStyle("toc", parent=base, fontSize=11, leading=20),   # 목차 한 줄
    }

    def footer(canvas, d):
        """매 쪽 아래에 "문서제목 | 쪽번호" 를 그린다. canvas = 쪽 위에 직접 그리는 도화지, d = 문서 객체(현재 쪽번호 d.page)."""
        canvas.saveState()       # 현재 그리기 설정(글꼴·색)을 저장 → 끝나고 복원해 본문에 영향이 없게 한다
        canvas.setFont("Malgun", 8)
        canvas.setFillColor(colors.HexColor("#64748b"))
        canvas.drawCentredString(A4[0] / 2, 10 * mm, f"{doc['title']}  |  {d.page}")   # A4[0]/2 = 용지 가로 중앙, 아래에서 10mm 위
        canvas.restoreState()

    # story = 문서에 차례로 놓을 조각 목록. 먼저 표지(위쪽 빈칸 + 제목 + 부제 + 빈칸)를 쌓는다.
    story = [Spacer(1, 60 * mm), Paragraph(_esc(doc["title"]), st["title"]), Spacer(1, 8 * mm),
             Paragraph(_esc(doc["subtitle"]), st["sub"]), Spacer(1, 25 * mm)]
    # 표지의 정보표(프로젝트·버전·작성자·저장소). 칸마다 Paragraph 로 감싸야 자동 줄바꿈이 된다.
    meta = [[Paragraph(_esc(k), st["cell"]), Paragraph(_esc(v), st["cell"])] for k, v in doc["meta"]]
    mt = Table(meta, colWidths=[35 * mm, 100 * mm], hAlign="CENTER")
    mt.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, GRID), ("BACKGROUND", (0, 0), (0, -1), LIGHT),
                            ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))   # (0,0)~(-1,-1) = 표 전체 범위. -1 은 "마지막"을 뜻한다
    # 표지 다음 쪽에 목차 제목과 목차 본체를 넣는다. 목차의 쪽번호는 본문을 한 번 조판해 봐야 알 수 있어서 multiBuild(2번 조판)를 쓴다.
    story += [mt, PageBreak(), Paragraph("목차", st["H1"].clone("TOCT", fontSize=18))]
    toc = TableOfContents()
    toc.levelStyles = [st["toc"]]
    story += [toc, PageBreak()]

    avail_w = A4[0] - 36 * mm   # 본문 가로 사용 가능 폭 = 용지 폭 - (좌우 여백 18mm × 2)
    for sec in doc["sections"]:
        # 제목만 쪽 맨 아래에 홀로 남지 않게, 제목 "앞에서" 남은 공간을 확인한다(실제 PDF 에서 그런 쪽이 나와 추가했다).
        # 절의 첫 블록이 그림이면 그림 높이만큼, 아니면 약 35mm(제목 + 본문 몇 줄) 이상 남아 있어야 같은 쪽에 둔다.
        first = sec["blocks"][0] if sec["blocks"] else None
        if first and first[0] == "img":
            from PIL import Image as _PIL   # 그림의 축소 후 높이를 미리 계산하려고 Pillow 로 크기를 읽는다
            _w, _h = _PIL.open(images[first[1]]).size
            need = _h * min(avail_w / _w, (A4[1] - 70 * mm) / _h) + 80   # 그림 + 제목 + 설명 글 여유(포인트 단위)
        else:
            need = 35 * mm
        story.append(CondPageBreak(need))
        story.append(Paragraph(_esc(sec["title"]), st["H1"]))   # 절 제목(목차에 잡힌다)
        for blk in sec["blocks"]:
            kind = blk[0]   # 블록 종류: p / bul / tbl / img (파일 맨 위 설명 참고)
            if kind == "p":
                story.append(Paragraph(_esc(blk[1]), st["p"]))
            elif kind == "bul":
                for item in blk[1]:
                    # 글머리 기호(•)와 "걸어 들여쓰기": leftIndent 는 왼쪽 들여쓰기, firstLineIndent 가 음수면 첫 줄만 튀어나와 기호가 눈에 띈다
                    story.append(Paragraph("• " + _esc(item), ParagraphStyle("b", parent=st["p"], leftIndent=12,
                                                                             firstLineIndent=-8, spaceAfter=2)))
                story.append(Spacer(1, 4))   # 목록 뒤 작은 빈칸
            elif kind == "tbl":
                _, head, rows, widths = blk   # 블록 튜플을 (종류, 머리글, 행들, 열너비) 로 풀어 받는다. _ 는 "안 쓰는 값" 관례
                tot = sum(widths)
                data = [[Paragraph(_esc(h), st["hcell"]) for h in head]]
                data += [[Paragraph(_esc(c), st["cell"]) for c in r] for r in rows]
                # 열 너비 = 전체 폭 × (그 열의 비율 / 비율 합). repeatRows=1 은 표가 다음 쪽으로 넘어가도 머리글을 다시 보여 준다.
                t = Table(data, colWidths=[avail_w * w / tot for w in widths], repeatRows=1)
                t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), NAVY), ("GRID", (0, 0), (-1, -1), 0.4, GRID),
                                       ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                       ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f1f5f9")])]))   # 줄무늬 배경
                story += [t, Spacer(1, 8)]
            elif kind == "img":
                from PIL import Image as PILImage   # 이미지 파일의 실제 가로·세로 픽셀을 읽으려고 Pillow 사용(함수 안 import: 이 분기에서만 필요)
                w, h = PILImage.open(images[blk[1]]).size
                max_h = A4[1] - 70 * mm   # 쪽 높이에서 여백·설명 자리를 뺀 최대 높이
                scale = min(avail_w / w, max_h / h)   # 가로·세로 모두 쪽에 들어가도록 "더 작은 쪽 비율"로 축소(비율 유지)
                # CondPageBreak(높이): 남은 공간이 그림+설명 높이보다 작으면 "미리" 쪽을 넘긴다. 이렇게 하지 않으면 절 제목만 쪽 맨 아래에
                # 남고 그림은 다음 쪽으로 가 버린다(keepWithNext 는 뒤에 KeepTogether 가 오면 묶이지 않음을 실제 PDF 로 확인했다).
                story.append(CondPageBreak(h * scale + 40))
                # KeepTogether = 그림과 설명 글이 쪽이 갈려 따로 놀지 않게 한 묶음으로 둔다
                story.append(KeepTogether([Image(images[blk[1]], w * scale, h * scale),
                                           Paragraph(_esc(blk[2]), st["cap"])]))

    d = _Doc(path, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=18 * mm, bottomMargin=18 * mm,
             title=doc["title"], author="mini-watchall")   # title/author = PDF 파일 속성(뷰어의 문서 정보에 표시됨)
    # onFirstPage: 첫 쪽(표지)에는 쪽번호를 넣지 않으려고 아무것도 안 하는 함수(lambda)를 넘긴다. 이후 쪽은 footer 를 그린다.
    d.multiBuild(story, onFirstPage=lambda c, dd: None, onLaterPages=footer)


# ===========================================================================
# PPTX
# ===========================================================================
SW, SH = Inches(13.333), Inches(7.5)  # 16:9 슬라이드 크기 (가로 13.333in × 세로 7.5in 가 PowerPoint 의 와이드 화면 기본값)
FONT = "맑은 고딕"   # PPTX 에는 글꼴 "이름"만 적는다(보는 PC 에 이 글꼴이 있어야 같게 보인다. Windows 에는 기본 포함)
_NAVY = RGBColor(0x1E, 0x3A, 0x8A)   # 위 NAVY 와 같은 색(0x1E=30, 0x3A=58, 0x8A=138)
_GRAY = RGBColor(0x47, 0x55, 0x69)


def _rgb_fill(shape, rgb):
    """도형(또는 표 칸)의 배경을 단색 rgb 로 칠한다. solid() 로 "단색 채우기"를 켠 뒤 색을 지정한다."""
    shape.fill.solid()
    shape.fill.fore_color.rgb = rgb


def _text(tf, text, size, bold=False, color=None, align=None):
    """텍스트 프레임에 글을 쓴다(첫 문단 재사용). 글꼴은 항상 맑은 고딕.

    tf : 글상자의 text_frame / size : 글자 크기(pt) / bold : 굵게 / color : RGBColor / align : 정렬(PP_ALIGN)
    새 글상자에는 빈 문단이 하나 들어 있으므로, 그것이 비어 있으면 재사용하고 아니면 문단을 새로 추가한다(맨 위 빈 줄 방지).
    """
    p = tf.paragraphs[0] if not tf.paragraphs[0].text and len(tf.paragraphs) == 1 else tf.add_paragraph()
    r = p.add_run()   # run = 같은 글꼴 모양을 가진 글 조각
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
    s = prs.slides.add_slide(prs.slide_layouts[6])  # 6번 = 빈 레이아웃(기본 템플릿에서 제목·본문 틀이 없는 것)
    bar = s.shapes.add_shape(1, 0, 0, SW, Inches(0.95))   # 1 = 사각형 도형 종류. 맨 위 가로 띠(진한 파랑)
    _rgb_fill(bar, _NAVY)
    bar.line.fill.background()   # 띠의 테두리선을 없앤다
    tb = s.shapes.add_textbox(Inches(0.5), Inches(0.12), SW - Inches(1), Inches(0.75))   # 띠 위에 얹는 제목 글상자
    tb.text_frame.word_wrap = True   # 글이 길면 자동 줄바꿈
    _text(tb.text_frame, title, 26, True, RGBColor(255, 255, 255))
    return s


def _lines(cell: str, width_in: float, size: int) -> int:
    """셀 글이 몇 줄이 될지 대략 추정(슬라이드 표를 나눌 때 사용). 한글 1글자 ≈ size*0.95pt 폭.

    width_in : 열 너비(인치). 1인치 = 72pt 이므로 (너비 × 72) / (글자 폭) 이 "한 줄에 들어가는 글자 수"다.
    \\n 으로 나뉜 각 줄을 따로 계산해(올림) 더한다. 정확한 측정이 아니라 어림값이다(실제 PowerPoint 렌더링과 다를 수 있음).
    """
    chars_per_line = max(1, int(width_in * 72 / (size * 0.95)))
    return sum(max(1, math.ceil(len(seg) / chars_per_line)) for seg in str(cell).split("\n"))


def render_pptx(doc: dict, path: str, images: dict) -> None:
    """doc 구조를 읽어 16:9 PPTX 를 path 에 저장한다. 문단·표가 길면 여러 슬라이드로 나눈다."""
    from PIL import Image as PILImage   # 그림 크기(픽셀)를 읽어 슬라이드에 비율 맞춰 넣기 위해 사용

    prs = Presentation()   # 기본 템플릿으로 빈 프레젠테이션 생성
    prs.slide_width, prs.slide_height = SW, SH

    # --- 표지 ---
    s = prs.slides.add_slide(prs.slide_layouts[6])
    bg = s.shapes.add_shape(1, 0, 0, SW, SH)   # 슬라이드 전체를 덮는 진한 파랑 사각형 = 배경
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
    for k, v in doc["meta"]:   # 프로젝트·버전·작성자·저장소를 한 줄씩
        _text(tb3.text_frame, f"{k}: {v}", 13, False, RGBColor(255, 255, 255), PP_ALIGN.CENTER)

    # --- 목차 --- (PDF 와 달리 쪽번호 없이 절 제목만 나열한다)
    s = _slide(prs, "목차")
    tb = s.shapes.add_textbox(Inches(1), Inches(1.4), SW - Inches(2), Inches(5.6))
    tb.text_frame.word_wrap = True
    for sec in doc["sections"]:
        _text(tb.text_frame, sec["title"], 20, False, _GRAY)

    # --- 본문 --- 절마다, 블록을 순서대로 읽으며 슬라이드를 만든다. 블록 종류별로 처리가 다르다.
    for sec in doc["sections"]:
        blocks = sec["blocks"]
        i = 0   # 지금 처리할 블록 번호. while 로 직접 증가시키는 이유: 문단 여러 개를 한 슬라이드로 "묶어서" 소비하기 때문
        while i < len(blocks):
            blk = blocks[i]
            kind = blk[0]
            if kind in ("p", "bul"):
                # 연속된 문단·목록을 한 슬라이드에 모으되, 글자 수가 넘치면 슬라이드를 나눈다.
                items, total = [], 0
                while i < len(blocks) and blocks[i][0] in ("p", "bul"):
                    b = blocks[i]
                    new = [("p", b[1])] if b[0] == "p" else [("b", x) for x in b[1]]   # 문단은 1개, 목록은 항목마다 1개로 펼친다
                    cost = sum(len(t) // 38 + 1 for _, t in new)   # "줄 수 비용" 어림: 한 줄에 약 38자(글자 크기 17~18pt 기준 눈대중)
                    if items and total + cost > 18:   # 한 슬라이드에 18줄 넘으면 여기서 끊고 새 슬라이드로(첫 항목은 항상 넣는다)
                        break
                    items += new
                    total += cost
                    i += 1
                s = _slide(prs, sec["title"])
                tb = s.shapes.add_textbox(Inches(0.6), Inches(1.2), SW - Inches(1.2), Inches(5.9))
                tb.text_frame.word_wrap = True
                for k, t in items:
                    _text(tb.text_frame, ("• " if k == "b" else "") + t, 17 if k == "b" else 18, False, RGBColor(0x1F, 0x29, 0x37))
                    tb.text_frame.paragraphs[-1].space_after = Pt(7)   # 방금 추가한 문단(-1 = 마지막) 아래 간격
                continue   # 이미 i 를 직접 올렸으므로 아래 코드를 건너뛰고 다음 블록으로
            if kind == "tbl":
                _, head, rows, widths = blk
                tot = sum(widths)
                total_w = 12.3   # 표 전체 폭(인치): 슬라이드 13.333 - 좌우 여백
                col_w = [total_w * w / tot for w in widths]   # 열 너비 비율대로 인치 계산
                size = 11
                # 셀 줄 수를 높이(인치)로 바꾸어 행 묶음을 나눈다.
                # 이전 구현은 표 전체 높이를 0.4인치로 고정해 행마다 글이 잘릴 수 있었다.
                # 제목 띠 아래부터 바닥 여백 전까지 표 본문이 차지할 수 있는 높이는 약 5.65인치다.
                chunks, cur, used = [], [], 0.0
                chunk_heights, row_heights = [], []
                max_table_body_height = 5.65
                for r in rows:
                    ln = max(_lines(c, col_w[j], size) for j, c in enumerate(r))   # 한 행의 높이 = 그 행에서 가장 많이 줄바꿈되는 칸의 줄 수
                    row_height = max(0.34, ln * 0.21 + 0.12)  # 11pt 글자 줄 간격과 셀 안쪽 여백을 포함해 최소 높이를 확보한다.
                    if cur and used + row_height > max_table_body_height:  # 공간을 넘기기 전에 현재 묶음을 새 슬라이드로 보낸다.
                        chunks.append(cur)
                        chunk_heights.append(row_heights)
                        cur, used, row_heights = [], 0.0, []
                    cur.append(r)
                    row_heights.append(row_height)
                    used += row_height
                if cur:
                    chunks.append(cur)
                    chunk_heights.append(row_heights)
                for n, chunk in enumerate(chunks):
                    # 표가 여러 슬라이드로 나뉘면 제목에 (1/3) 같은 번호를 붙인다
                    s = _slide(prs, sec["title"] + (f" ({n + 1}/{len(chunks)})" if len(chunks) > 1 else ""))
                    header_height = 0.42
                    row_height_list = chunk_heights[n]
                    table_height = header_height + sum(row_height_list)
                    shp = s.shapes.add_table(len(chunk) + 1, len(head), Inches(0.5), Inches(1.15), Inches(total_w), Inches(table_height))   # +1 = 머리글 행
                    tbl = shp.table
                    tbl.rows[0].height = Inches(header_height)
                    for ri, row_height in enumerate(row_height_list, 1):
                        tbl.rows[ri].height = Inches(row_height)  # 셀 안 글줄 수에 맞춰 각 행을 늘려 본문이 잘리지 않게 한다.
                    for j, w in enumerate(col_w):
                        tbl.columns[j].width = Inches(w)
                    for j, h in enumerate(head):   # 머리글 행: 진한 배경 + 흰 굵은 글씨
                        c = tbl.cell(0, j)
                        c.text_frame.text = ""
                        _text(c.text_frame, h, size, True, RGBColor(255, 255, 255))
                        _rgb_fill(c, _NAVY)
                    for ri, r in enumerate(chunk, 1):   # enumerate(…, 1) = 번호를 1부터 센다(0번 행은 머리글이므로)
                        for j, v in enumerate(r):
                            c = tbl.cell(ri, j)
                            c.text_frame.text = ""
                            c.text_frame.word_wrap = True
                            _text(c.text_frame, str(v), size)
                            _rgb_fill(c, RGBColor(0xF1, 0xF5, 0xF9) if ri % 2 == 0 else RGBColor(255, 255, 255))   # 짝수 행만 연한 회색(줄무늬)
                i += 1
                continue
            if kind == "img":
                s = _slide(prs, sec["title"])
                w, h = PILImage.open(images[blk[1]]).size
                max_w, max_h = 12.3, 5.5   # 그림이 차지할 수 있는 최대 크기(인치)
                scale = min(max_w / w, max_h / h)   # 가로·세로 모두 들어가는 비율(원본 비율 유지)
                iw, ih = w * scale, h * scale
                s.shapes.add_picture(images[blk[1]], Inches((13.333 - iw) / 2), Inches(1.15), Inches(iw), Inches(ih))   # 가로 가운데 정렬
                cap = s.shapes.add_textbox(Inches(0.6), Inches(1.15 + ih + 0.05), SW - Inches(1.2), Inches(0.5))   # 그림 바로 아래 설명
                _text(cap.text_frame, blk[2], 12, False, _GRAY, PP_ALIGN.CENTER)
                i += 1
                continue
            i += 1   # 알 수 없는 종류의 블록은 건너뛴다(무한 반복 방지)

    prs.save(path)
