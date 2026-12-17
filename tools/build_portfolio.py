"""제출용 포트폴리오 PDF 생성기.

사용: python tools/build_portfolio.py <대시보드_캡처.png> <커밋_7자리> <CI_실행_URL> <CI_작업_수>
출력: docs/portfolio/mini-watchall_포트폴리오.pdf (+ 구조도·대시보드 PNG)
필요: reportlab, Pillow, Windows 맑은 고딕 글꼴(C:/Windows/Fonts/malgun.ttf)

내용은 tools/portfolio_content.py(공용)에서 오며, 테스트 수·줄 수는 빌드 때 저장소를 실행·집계해 얻는다.
개인 정보(이름·학력 등)는 넣지 않는다. CI 인자는 사용자가 GitHub 에서 성공을 확인한 값만 넣는다.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Image as RLImage, KeepTogether, PageBreak, Paragraph,
                                SimpleDocTemplate, Spacer, Table, TableStyle)

sys.path.insert(0, str(Path(__file__).resolve().parent))
import portfolio_content as pc  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "portfolio"
REG, BOLD = "C:/Windows/Fonts/malgun.ttf", "C:/Windows/Fonts/malgunbd.ttf"
pdfmetrics.registerFont(TTFont("K", REG))
pdfmetrics.registerFont(TTFont("KB", BOLD))
pdfmetrics.registerFontFamily("K", normal="K", bold="KB")

NAVY, BLUE, PALE, INK, MUTED, LINE = "#15324B", "#2477A8", "#EAF2F6", "#263746", "#5C6B78", "#CBD7DF"
REPO = pc.REPO

S = {
    "h1": ParagraphStyle("h1", fontName="KB", fontSize=15, leading=20, textColor=colors.HexColor(NAVY), spaceBefore=8, spaceAfter=6, keepWithNext=1),
    "h2": ParagraphStyle("h2", fontName="KB", fontSize=11, leading=15, textColor=colors.HexColor(BLUE), spaceBefore=8, spaceAfter=3, keepWithNext=1),
    "p": ParagraphStyle("p", fontName="K", fontSize=9.3, leading=14, textColor=colors.HexColor(INK), spaceAfter=4),
    "b": ParagraphStyle("b", fontName="K", fontSize=9.3, leading=14, textColor=colors.HexColor(INK), leftIndent=10, bulletIndent=0, spaceAfter=2),
    "c": ParagraphStyle("c", fontName="K", fontSize=8.4, leading=11.5, textColor=colors.HexColor(INK)),
    "ch": ParagraphStyle("ch", fontName="KB", fontSize=8.4, leading=11.5, textColor=colors.white),
    "cap": ParagraphStyle("cap", fontName="K", fontSize=8, leading=11, textColor=colors.HexColor(MUTED), alignment=TA_CENTER, spaceAfter=6),
    "title": ParagraphStyle("title", fontName="KB", fontSize=26, leading=34, textColor=colors.HexColor(NAVY)),
    "sub": ParagraphStyle("sub", fontName="K", fontSize=12, leading=18, textColor=colors.HexColor(MUTED)),
}


def P(t, s="p"):
    return Paragraph(t, S[s])


def bullets(items):
    return [Paragraph(t, S["b"], bulletText="•") for t in items]


def table(rows, widths, header=True):
    data = [[Paragraph(str(c), S["ch" if (header and i == 0) else "c"]) for c in r] for i, r in enumerate(rows)]
    t = Table(data, colWidths=[w * mm for w in widths], repeatRows=1 if header else 0)
    st = [("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor(LINE)), ("VALIGN", (0, 0), (-1, -1), "TOP"),
          ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    if header:
        st += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(NAVY))]
    st += [("BACKGROUND", (0, r), (-1, r), colors.HexColor(PALE)) for r in range(2, len(rows), 2)]
    t.setStyle(TableStyle(st))
    return t


def font(size, bold=False):
    return ImageFont.truetype(BOLD if bold else REG, size)


def make_arch(path: Path) -> None:
    """구조도를 직접 그린다. 상자 겹침이 없도록 좌표를 격자로 고정."""
    W, H = 1800, 1000
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)

    def box(x, y, w, h, text, fill="#DCEBFF", edge="#1F3A8A"):
        d.rounded_rectangle([x, y, x + w, y + h], 14, fill=fill, outline=edge, width=3)
        lines = text.split("\n")
        lh = 33
        ty = y + (h - lh * len(lines)) / 2
        for i, ln in enumerate(lines):
            f = font(24, i == 0)
            tw = d.textlength(ln, font=f)
            d.text((x + (w - tw) / 2, ty + i * lh), ln, font=f, fill="#1b2a41")

    def arrow(x1, y1, x2, y2, label=None):
        d.line([x1, y1, x2, y2], fill="#1F3A8A", width=4)
        a = math.atan2(y2 - y1, x2 - x1)
        for s in (-0.45, 0.45):
            d.line([x2, y2, x2 - 22 * math.cos(a + s), y2 - 22 * math.sin(a + s)], fill="#1F3A8A", width=4)
        if label:
            d.text(((x1 + x2) / 2 + 8, (y1 + y2) / 2 - 34), label, font=font(22, True), fill="#B02A2A")

    box(60, 40, 420, 110, "config.json\n점검 대상 · 알림 규칙 · anomaly 설정", "#FDE8F3")
    box(60, 250, 420, 190, "수집 스레드 (__main__.py)\ncollectors.py 측정\n서버 · TCP · HTTP · DNS\n프로세스 · 로그 패턴")
    box(60, 550, 420, 130, "anomaly.py (선택)\n이동 윈도우 z-score\n→ <지표>_zscore 생성", "#FFF4D6", "#B7791F")
    box(60, 780, 420, 130, "alerts.py\n임계치 규칙 · 상태 기계\nFIRING / RESOLVED")
    box(700, 250, 420, 190, "SQLite (storage.py)\nmetrics · alerts\nassets · inspections\n가용률 계산(availability)", "#FDE8F3")
    box(700, 780, 420, 130, "웹훅 (선택)\nSlack / Teams 호환 JSON")
    box(1340, 250, 400, 190, "웹 서버 (webapp.py)\n읽기 전용 JSON API\n/api/sla · /metrics\n+ 정적 대시보드")
    box(1340, 550, 400, 130, "브라우저 대시보드\n5초마다 폴링", "#DDF7E8", "#1E7A4A")
    box(700, 550, 420, 130, "precheck.py\n설치 전 예방점검 → inspections", "#DCEBFF")
    arrow(270, 150, 270, 250)
    arrow(270, 440, 270, 550, "샘플")
    arrow(270, 680, 270, 780, "샘플+z")
    arrow(480, 345, 700, 345, "저장")
    arrow(480, 845, 700, 845, "알림")
    arrow(1340, 345, 1120, 345, "조회")
    arrow(1540, 440, 1540, 550, "JSON")
    arrow(910, 550, 910, 440, "점검 이력")
    im.save(path)


def page_deco(c, doc):
    c.saveState()
    c.setFont("K", 8)
    c.setFillColor(colors.HexColor(MUTED))
    c.drawString(18 * mm, 10 * mm, "mini-watchall 포트폴리오 · " + REPO)
    c.drawRightString(192 * mm, 10 * mm, f"{doc.page}")
    c.restoreState()


def crop_dashboard(src: Path, dst: Path) -> tuple[int, int]:
    im = Image.open(src)
    h = min(im.height, 756)   # 카드·그래프·가용률 표까지
    im.crop((0, 0, im.width, h)).save(dst)
    return im.width, h


def main(shot: str, sha: str, ci_url: str, ci_jobs: int) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    f = pc.gather(sha, ci_url, ci_jobs)
    c = pc.build(f)
    arch, dash = OUT / "arch.png", OUT / "dashboard.png"
    make_arch(arch)
    dw, dh = crop_dashboard(Path(shot), dash)
    out = OUT / "mini-watchall_포트폴리오.pdf"
    doc = SimpleDocTemplate(str(out), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                            bottomMargin=18 * mm, title="mini-watchall 포트폴리오", author="")
    st = [Spacer(1, 30 * mm), P("mini-watchall", "title"), P("서버·네트워크 통합 모니터링 프로젝트 포트폴리오", "sub"), Spacer(1, 6 * mm),
          P("지원 분야: IT 엔지니어(신입) · 네트워크 / 서버 / 쿠버네티스 / 보안", "sub"), Spacer(1, 4 * mm),
          P(f"저장소: {REPO}", "sub"), Spacer(1, 12 * mm), table([list(r) for r in c["summary"]], [32, 138], header=False), PageBreak()]
    st += [P("1. 만든 이유와 직무 연결", "h1"), P(c["intro"]), table(c["mapping"], [38, 78, 54]), Spacer(1, 3 * mm)]
    st += [P("2. 구조", "h1"), RLImage(str(arch), width=170 * mm, height=170 * mm * 1000 / 1800),
           P("그림 1. 한 주기: 수집 → (선택) z-score 추가 → SQLite 저장 → 알림 규칙 평가. 웹 서버는 저장소를 읽기만 합니다.", "cap"),
           P("설계에서 신경 쓴 점", "h2")] + bullets(c["design"])
    st += [P("3. 추가한 기능과 확인 방법", "h1"), table(c["features"], [26, 84, 60])]
    st += [P("4. 실행 화면", "h1"), RLImage(str(dash), width=170 * mm, height=170 * mm * dh / dw), P("그림 2. " + c["caption"], "cap"),
           P("장애 재현 시나리오(docs/RUNBOOK.md)", "h2")] + bullets(c["scenario"])
    st += [P("4-1. 시나리오별 실행 화면", "h1"), P(c["screens_note"]), table(c["scenario_results"], [28, 34, 70, 38])]
    cells, caps = [], []
    for fn, ttl, cap in c["screens"]:
        im = Image.open(OUT / "screens" / fn)
        w = 80 * mm
        cells.append([RLImage(str(OUT / "screens" / fn), width=w, height=w * im.height / im.width), P("<b>" + ttl + "</b><br/>" + cap, "cap")])
    for i in range(0, len(cells), 2):
        pair = cells[i:i + 2]
        t = Table([[x[0] for x in pair], [x[1] for x in pair]], colWidths=[85 * mm] * len(pair))
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        st += [KeepTogether([t]), Spacer(1, 3 * mm)]
    st += [P("5. 직접 겪고 고친 문제", "h1"), table(c["problems"], [56, 56, 58])]
    st += [P("6. 독립 검토(감사)와 반영", "h1"), P(c["audit_intro"]), table(c["audit"], [30, 140])]
    st += [P("7. 이상 탐지(AI 활용 연습)", "h1"), P(c["anomaly_intro"]), table(c["anomaly"], [26, 144])]
    st += [P("8. 검증 결과", "h1"), table(c["verify"], [30, 78, 62]), P(f"CI 실행 기록: {f.ci_url}", "cap")]
    st += [P("9. 사용 언어", "h1"), table(c["langs"], [32, 118, 20])]
    st += [P("10. 한계와 다음 단계", "h1")] + bullets(c["limits"])
    doc.build(st, onFirstPage=page_deco, onLaterPages=page_deco)
    print("ok", out, "| 테스트", f.tests, "| py줄", f.py)


if __name__ == "__main__":
    if len(sys.argv) != 5:
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]))
