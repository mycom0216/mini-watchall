"""포트폴리오를 PPTX(편집 가능)와 HWPX(한글용 개방형 포맷)로도 만든다.

사용: python tools/build_portfolio_formats.py <커밋_7자리> <CI_실행_URL> <CI_작업_수>
전제: tools/build_portfolio.py 로 docs/portfolio/arch.png, dashboard.png 가 이미 만들어져 있어야 한다.
내용은 tools/portfolio_content.py(PDF 와 공용)에서 온다.
필요: python-pptx, Pillow(표 높이 추정), Windows 맑은 고딕

주의: 구형 바이너리 .hwp 는 만들지 못한다(한글 프로그램이 있어야 저장 가능). HWPX 는 글 중심이며 그림·표 서식은 없다.
내용은 build_portfolio.py(PDF)와 같은 사실을 쓴다. 한쪽을 고치면 다른 쪽도 맞춰야 한다.
"""
from __future__ import annotations

import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import ImageFont
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches, Pt

sys.path.insert(0, str(Path(__file__).resolve().parent))
import portfolio_content as pc  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "portfolio"
SKELETON = ROOT / "docs" / "deliverables" / "20261216_watchtek" / "assets" / "hwpx_skeleton.hwpx"
FONT = "맑은 고딕"
NAVY, BLUE, PALE, INK = RGBColor(0x15, 0x32, 0x4B), RGBColor(0x24, 0x77, 0xA8), RGBColor(0xEA, 0xF2, 0xF6), RGBColor(0x26, 0x37, 0x46)
REPO = pc.REPO

# ---------------------------------------------------------------- PPTX
_REG = ImageFont.truetype("C:/Windows/Fonts/malgun.ttf", 100)


def est_lines(text: str, width_in: float, pt: float) -> int:
    """글자 폭을 실측해 줄 수를 추정한다(표가 슬라이드를 넘치는지 검사하려는 용도)."""
    usable = width_in * 72 - 14  # 셀 안쪽 여백 제외, 포인트 단위
    lines, cur = 1, 0.0
    for ch in text:
        w = _REG.getlength(ch) * pt / 100
        if cur + w > usable:
            lines, cur = lines + 1, 0.0
        cur += w
    return lines


def add_text(slide, x, y, w, h, text, size=14, bold=False, color=INK):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    r = p.add_run()
    r.text = text
    r.font.size, r.font.bold, r.font.name = Pt(size), bold, FONT
    r.font.color.rgb = color
    return tb


def add_bullets(slide, x, y, w, items, size=15, gap=8):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(0.5))
    tf = tb.text_frame
    tf.word_wrap = True
    for i, t in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(gap)
        r = p.add_run()
        r.text = "• " + t
        r.font.size, r.font.name = Pt(size), FONT
        r.font.color.rgb = INK
    return tb


def add_table(slide, rows, widths, x=0.6, y=1.5, size=11, header=True, max_bottom=7.0):
    nr, nc = len(rows), len(rows[0])
    total = sum(widths)
    heights = []
    for r in rows:
        n = max(est_lines(c, w, size) for c, w in zip(r, widths))
        heights.append(n * size * 1.25 / 72 + 0.16)
    if y + sum(heights) > max_bottom:
        raise RuntimeError(f"표가 슬라이드를 넘칩니다: 하단 {y + sum(heights):.2f}in > {max_bottom}")
    shape = slide.shapes.add_table(nr, nc, Inches(x), Inches(y), Inches(total), Inches(sum(heights)))
    tbl = shape.table
    for j, w in enumerate(widths):
        tbl.columns[j].width = Inches(w)
    for i, r in enumerate(rows):
        tbl.rows[i].height = Inches(heights[i])
        for j, text in enumerate(r):
            cell = tbl.cell(i, j)
            cell.text = ""
            run = cell.text_frame.paragraphs[0].add_run()
            run.text = text
            run.font.size, run.font.name = Pt(size), FONT
            head = header and i == 0
            run.font.bold = head or (not header and j == 0)
            run.font.color.rgb = RGBColor(255, 255, 255) if head else INK
            cell.fill.solid()
            cell.fill.fore_color.rgb = NAVY if head else (PALE if i % 2 == 0 else RGBColor(255, 255, 255))
    return sum(heights)


def new_slide(prs, title):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    add_text(s, 0.6, 0.4, 12, 0.7, title, 26, True, NAVY)
    add_text(s, 0.6, 7.05, 12, 0.3, "mini-watchall 포트폴리오 · " + REPO, 9, False, RGBColor(0x5C, 0x6B, 0x78))
    return s


def table_slides(prs, title, rows, widths, size=11, y=1.4, intro=None):
    """표를 행 높이 추정으로 나눠 여러 장에 싣는다(넘치면 다음 장으로)."""
    head, body = rows[0], rows[1:]
    chunks, cur, used = [], [], 0.0
    avail = 7.0 - y - (1.1 if intro else 0)

    def h(r):
        return max(est_lines(c, w, size) for c, w in zip(r, widths)) * size * 1.25 / 72 + 0.16

    used = h(head)
    for r in body:
        if cur and used + h(r) > avail:
            chunks.append(cur)
            cur, used = [], h(head)
        cur.append(r)
        used += h(r)
    if cur:
        chunks.append(cur)
    for i, ch in enumerate(chunks):
        sl = new_slide(prs, title + (f" ({i + 1}/{len(chunks)})" if len(chunks) > 1 else ""))
        yy = y
        if intro and i == 0:
            add_text(sl, 0.6, 1.1, 12.1, 1.0, intro, 12)
            yy = y + 1.1
        add_table(sl, [head] + ch, widths, y=yy, size=size)


def build_pptx(f, c) -> Path:
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[6])
    add_text(s, 0.9, 0.7, 11, 1.0, "mini-watchall", 44, True, NAVY)
    add_text(s, 0.9, 1.7, 11, 0.6, "서버·네트워크 통합 모니터링 프로젝트 포트폴리오", 22, False, RGBColor(0x5C, 0x6B, 0x78))
    add_text(s, 0.9, 2.4, 11, 0.5, "지원 분야: IT 엔지니어(신입) · 네트워크 / 서버 / 쿠버네티스 / 보안", 16)
    add_text(s, 0.9, 2.85, 11, 0.5, "저장소: " + REPO, 14)
    add_table(s, [list(r) for r in c["summary"]], [2.0, 9.6], x=0.9, y=3.5, size=11, header=False)

    table_slides(prs, "1. 만든 이유와 직무 연결", c["mapping"], [3.0, 5.6, 3.5], 11, intro=c["intro"])

    s = new_slide(prs, "2. 구조")
    s.shapes.add_picture(str(OUT / "arch.png"), Inches(1.4), Inches(1.15), height=Inches(5.3))
    add_text(s, 0.6, 6.5, 12, 0.5, "한 주기: 수집 → (선택) z-score 추가 → SQLite 저장 → 알림 규칙 평가. 웹 서버는 저장소를 읽기만 합니다.", 12)
    s = new_slide(prs, "2. 설계에서 신경 쓴 점")
    add_bullets(s, 0.7, 1.4, 11.9, c["design"], 15, 10)

    table_slides(prs, "3. 추가한 기능과 확인 방법", c["features"], [2.2, 5.9, 4.0], 11)

    s = new_slide(prs, "4. 실행 화면")
    img_h = 5.0
    s.shapes.add_picture(str(OUT / "dashboard.png"), Inches(0.6), Inches(1.2), height=Inches(img_h))
    add_text(s, 9.1, 1.2, 3.8, 2.6, c["caption"], 10)
    add_text(s, 9.1, 3.9, 3.8, 0.4, "장애 재현 시나리오", 12, True, BLUE)
    add_bullets(s, 9.1, 4.3, 3.8, c["scenario"], 10, 4)

    table_slides(prs, "4-1. 시나리오별 실행 결과", c["scenario_results"], [2.2, 2.6, 4.6, 2.7], 11, intro=c["screens_note"])
    for k in range(0, len(c["screens"]), 2):
        s = new_slide(prs, f"4-2. 시나리오별 실행 화면 ({k // 2 + 1}/{(len(c['screens']) + 1) // 2})")
        for j, (fn, ttl, cap) in enumerate(c["screens"][k:k + 2]):
            x = 0.6 + j * 6.15
            s.shapes.add_picture(str(OUT / "screens" / fn), Inches(x + 0.9), Inches(1.15), height=Inches(4.0))
            add_text(s, x, 5.2, 5.9, 0.3, ttl, 12, True, BLUE)
            add_text(s, x, 5.5, 5.9, 1.4, cap, 10)

    table_slides(prs, "5. 직접 겪고 고친 문제", c["problems"], [4.1, 4.0, 4.0], 11)
    table_slides(prs, "6. 독립 검토(감사)와 반영", c["audit"], [2.4, 9.7], 11, intro=c["audit_intro"])
    table_slides(prs, "7. 이상 탐지(AI 활용 연습)", c["anomaly"], [2.0, 10.1], 12, intro=c["anomaly_intro"])
    s = new_slide(prs, "8. 검증 결과")
    add_table(s, c["verify"], [2.0, 5.8, 4.3], y=1.4, size=12)
    add_text(s, 0.6, 5.4, 12, 0.4, "CI 실행 기록: " + f.ci_url, 11)
    s = new_slide(prs, "9. 사용 언어")
    add_table(s, c["langs"], [2.4, 8.2, 1.5], y=1.4, size=12)
    s = new_slide(prs, "10. 한계와 다음 단계")
    add_bullets(s, 0.7, 1.4, 11.9, c["limits"], 15, 10)

    path = OUT / "mini-watchall_포트폴리오.pptx"
    prs.save(path)
    return path


# ---------------------------------------------------------------- HWPX
HWPX_LINE_PT = 380.0  # 한 줄 폭(문서 본문 약 425pt 에서 글꼴 차이를 고려해 여유를 둔 값)
_PT = {"title": 16, "heading": 16, "subtitle": 11, "subheading": 11, "body": 10, "bullet": 10, "sub": 10}


def wrap_line(text: str, size: float, limit: float) -> list[str]:
    """글자 폭을 실측해 한 줄에 들어가도록 나눈다. 가능하면 공백에서 끊는다.
    HWPX 의 줄 배치 정보는 문단당 한 줄뿐이라, 한 문단이 여러 줄이면 겹쳐 보인다 → 미리 한 줄씩 문단으로 나눈다."""
    lines, cur, cur_w, last_space = [], "", 0.0, -1
    for ch in text:
        w = _REG.getlength(ch) * size / 100
        if cur_w + w > limit and cur:
            if last_space > 0:
                lines.append(cur[:last_space].rstrip())
                cur = cur[last_space:].lstrip()
            else:
                lines.append(cur)
                cur = ""
            cur_w = sum(_REG.getlength(c) * size / 100 for c in cur)
            last_space = -1
        cur += ch
        cur_w += w
        if ch == " ":
            last_space = len(cur) - 1
    if cur:
        lines.append(cur)
    return lines


def hwpx_blocks(f, c) -> list[tuple[str, str]]:
    b: list[tuple[str, str]] = [("title", "mini-watchall 포트폴리오"), ("subtitle", "서버·네트워크 통합 모니터링 프로젝트"),
                                ("body", "지원 분야: IT 엔지니어(신입) · 네트워크 / 서버 / 쿠버네티스 / 보안"), ("body", "저장소: " + REPO),
                                ("heading", "프로젝트 요약")]
    for k, v in c["summary"]:
        b += [("subheading", k), ("sub", v)]

    def tbl(rows):
        """표 한 행 = 굵은 제목 줄 하나 + 나머지 칸을 '머리글: 내용' 들여쓴 줄로."""
        head = rows[0]
        for r in rows[1:]:
            b.append(("subheading", r[0]))
            b.extend(("sub", f"{h}: {x}") for h, x in zip(head[1:], r[1:]))

    b += [("heading", "1. 만든 이유와 직무 연결"), ("body", c["intro"])]
    tbl(c["mapping"])
    b += [("heading", "2. 구조"), ("body", "한 주기: 수집 → (선택) z-score 추가 → SQLite 저장 → 알림 규칙 평가. 웹 서버는 저장소를 읽기만 합니다. (구조도는 PDF·PPTX 판에 있습니다.)"),
          ("subheading", "설계에서 신경 쓴 점")]
    b += [("bullet", t) for t in c["design"]]
    b += [("heading", "3. 추가한 기능과 확인 방법")]
    tbl(c["features"])
    b += [("heading", "4. 실행 화면"), ("body", c["caption"] + " (화면 이미지는 PDF·PPTX 판에 있습니다.)"), ("subheading", "장애 재현 시나리오")]
    b += [("bullet", t) for t in c["scenario"]]
    b += [("heading", "4-1. 시나리오별 실행 결과"), ("body", c["screens_note"])]
    tbl(c["scenario_results"])
    b += [("subheading", "시나리오별 실행 화면 목록 (이미지는 PDF·PPTX 판에 있습니다)")]
    b += [("bullet", f"{ttl}: {cap}") for _, ttl, cap in c["screens"]]
    b += [("heading", "5. 직접 겪고 고친 문제")]
    tbl(c["problems"])
    b += [("heading", "6. 독립 검토(감사)와 반영"), ("body", c["audit_intro"])]
    tbl(c["audit"])
    b += [("heading", "7. 이상 탐지(AI 활용 연습)"), ("body", c["anomaly_intro"])]
    tbl(c["anomaly"])
    b += [("heading", "8. 검증 결과")]
    tbl(c["verify"])
    b += [("body", "CI 실행 기록: " + f.ci_url), ("heading", "9. 사용 언어")]
    tbl(c["langs"])
    b += [("heading", "10. 한계와 다음 단계")]
    b += [("bullet", t) for t in c["limits"]]
    return b


def build_hwpx(f, c) -> Path:
    """build_docs 의 HWPX 생성과 같은 방식(빈 스켈레톤에 문단 추가). 한글 프로그램에서 열어 확인하지는 못했다."""
    ns = {"hp": "http://www.hancom.co.kr/hwpml/2011/paragraph", "hs": "http://www.hancom.co.kr/hwpml/2011/section",
          "hc": "http://www.hancom.co.kr/hwpml/2011/core", "hh": "http://www.hancom.co.kr/hwpml/2011/head",
          "ha": "http://www.hancom.co.kr/hwpml/2011/app", "hp10": "http://www.hancom.co.kr/hwpml/2016/paragraph",
          "hhs": "http://www.hancom.co.kr/hwpml/2011/history", "hm": "http://www.hancom.co.kr/hwpml/2011/master-page",
          "hpf": "http://www.hancom.co.kr/schema/2011/hpf", "dc": "http://purl.org/dc/elements/1.1/",
          "opf": "http://www.idpf.org/2007/opf/", "ocf": "urn:oasis:names:tc:opendocument:xmlns:container",
          "odf": "urn:oasis:names:tc:opendocument:xmlns:manifest:1.0"}
    for k, v in ns.items():
        ET.register_namespace(k, v)
    hp = ns["hp"]
    with zipfile.ZipFile(SKELETON) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    root = ET.fromstring(parts["Contents/section0.xml"])
    paras: list[tuple[str, str]] = []
    for kind, text in hwpx_blocks(f, c):
        first_prefix = "- " if kind == "bullet" else ""
        indent = "   " if kind in ("sub", "bullet") else ""
        size = _PT[kind]
        pieces = wrap_line(first_prefix + text if kind == "bullet" else text, size, HWPX_LINE_PT - (14 if indent else 0))
        for n, piece in enumerate(pieces):
            if kind == "bullet" and n > 0:
                piece = "  " + piece
            paras.append((kind, indent + piece if kind == "sub" else piece))
    for i, (kind, text) in enumerate(paras, start=1):
        p = ET.SubElement(root, f"{{{hp}}}p", {"id": str(4000000000 + i), "paraPrIDRef": "0", "styleIDRef": "0",
                                               "pageBreak": "0", "columnBreak": "0", "merged": "0"})
        style = "5" if kind in ("title", "heading") else "6" if kind in ("subtitle", "subheading") else "0"
        run = ET.SubElement(p, f"{{{hp}}}run", {"charPrIDRef": style})
        t = ET.SubElement(run, f"{{{hp}}}t", {"{http://www.w3.org/XML/1998/namespace}space": "preserve"})
        t.text = text
        arr = ET.SubElement(p, f"{{{hp}}}linesegarray")
        size = "1600" if style == "5" else "1100" if style == "6" else "1000"
        ET.SubElement(arr, f"{{{hp}}}lineseg", {"textpos": "0", "vertpos": "0", "vertsize": size, "textheight": size,
                                                "baseline": "850", "spacing": "600", "horzpos": "0", "horzsize": "42520", "flags": "393216"})
    parts["Contents/section0.xml"] = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    opf = "{http://www.idpf.org/2007/opf/}"
    hpf = ET.fromstring(parts["Contents/content.hpf"])
    node = hpf.find(f"{opf}metadata/{opf}title")
    if node is not None:
        node.text = "mini-watchall 포트폴리오"
    for m in hpf.findall(f"{opf}metadata/{opf}meta"):
        if m.attrib.get("name") == "creator":
            m.text = "mini-watchall project"
        elif m.attrib.get("name") == "lastsaveby":
            m.text = "mini-watchall project"
    parts["Contents/content.hpf"] = ET.tostring(hpf, encoding="utf-8", xml_declaration=True)
    parts["Preview/PrvText.txt"] = "mini-watchall 포트폴리오\n".encode("utf-8")
    path = OUT / "mini-watchall_포트폴리오.hwpx"
    with zipfile.ZipFile(path, "w") as out:
        info = zipfile.ZipInfo("mimetype")
        info.compress_type = zipfile.ZIP_STORED
        out.writestr(info, parts.pop("mimetype"))
        for n, data in parts.items():
            out.writestr(n, data, compress_type=zipfile.ZIP_DEFLATED)
    return path


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    facts = pc.gather(sys.argv[1], sys.argv[2], int(sys.argv[3]))
    content = pc.build(facts)
    print(build_pptx(facts, content))
    print(build_hwpx(facts, content))
