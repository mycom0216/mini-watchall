"""제출용 포트폴리오 PDF 생성기.

사용: python tools/build_portfolio.py <대시보드_캡처.png>
출력: docs/portfolio/mini-watchall_포트폴리오.pdf (+ 구조도 PNG)
필요: reportlab, Pillow, Windows 맑은 고딕 글꼴(C:/Windows/Fonts/malgun.ttf)

내용은 저장소 코드·테스트·CI 결과로 확인된 사실만 쓴다. 개인 정보(이름·학력 등)는 넣지 않는다.
"""
from __future__ import annotations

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

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "portfolio"
REG, BOLD = "C:/Windows/Fonts/malgun.ttf", "C:/Windows/Fonts/malgunbd.ttf"
pdfmetrics.registerFont(TTFont("K", REG))
pdfmetrics.registerFont(TTFont("KB", BOLD))
pdfmetrics.registerFontFamily("K", normal="K", bold="KB")

NAVY, BLUE, PALE, INK, MUTED, LINE = "#15324B", "#2477A8", "#EAF2F6", "#263746", "#5C6B78", "#CBD7DF"
REPO = "https://github.com/mycom0216/mini-watchall"
CODE_COMMIT = "816e66d"
CI_RUN = "https://github.com/mycom0216/mini-watchall/actions/runs/49942754161"

S = {
    "h1": ParagraphStyle("h1", fontName="KB", fontSize=15, leading=20, textColor=colors.HexColor(NAVY), spaceBefore=4, spaceAfter=6),
    "h2": ParagraphStyle("h2", fontName="KB", fontSize=11, leading=15, textColor=colors.HexColor(BLUE), spaceBefore=8, spaceAfter=3),
    "p": ParagraphStyle("p", fontName="K", fontSize=9.3, leading=14, textColor=colors.HexColor(INK), spaceAfter=3),
    "b": ParagraphStyle("b", fontName="K", fontSize=9.3, leading=14, textColor=colors.HexColor(INK), leftIndent=10, bulletIndent=0, spaceAfter=1.5),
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
    """구조도(이상 탐지 포함)를 직접 그린다. 상자 겹침이 없도록 좌표를 격자로 고정."""
    W, H = 1800, 1000
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)

    def box(x, y, w, h, text, fill="#DCEBFF", edge="#1F3A8A"):
        d.rounded_rectangle([x, y, x + w, y + h], 14, fill=fill, outline=edge, width=3)
        lines = text.split("\n")
        lh = 34
        ty = y + (h - lh * len(lines)) / 2
        for i, ln in enumerate(lines):
            f = font(25, i == 0)
            tw = d.textlength(ln, font=f)
            d.text((x + (w - tw) / 2, ty + i * lh), ln, font=f, fill="#1b2a41")

    def arrow(x1, y1, x2, y2, label=None):
        d.line([x1, y1, x2, y2], fill="#1F3A8A", width=4)
        import math
        a = math.atan2(y2 - y1, x2 - x1)
        for s in (-0.45, 0.45):
            d.line([x2, y2, x2 - 22 * math.cos(a + s), y2 - 22 * math.sin(a + s)], fill="#1F3A8A", width=4)
        if label:
            d.text(((x1 + x2) / 2 + 8, (y1 + y2) / 2 - 34), label, font=font(22, True), fill="#B02A2A")

    box(60, 60, 420, 110, "config.json\n점검 대상 · 알림 규칙 · anomaly 설정", "#FDE8F3")
    box(60, 270, 420, 150, "수집 스레드 (__main__.py)\ncollectors.py 측정\n(서버 자원 · TCP · HTTP · DNS)")
    box(60, 540, 420, 130, "anomaly.py (선택)\n이동 윈도우 z-score\n→ <지표>_zscore 생성", "#FFF4D6", "#B7791F")
    box(60, 780, 420, 130, "alerts.py\n임계치 규칙 · 상태 기계\nFIRING / RESOLVED")
    box(700, 270, 420, 150, "SQLite (storage.py)\nmetrics · alerts\nassets · inspections", "#FDE8F3")
    box(700, 780, 420, 130, "웹훅 (선택)\nSlack / Teams 호환 JSON")
    box(1340, 270, 400, 150, "웹 서버 (webapp.py)\n읽기 전용 JSON API\n+ 정적 대시보드")
    box(1340, 540, 400, 130, "브라우저 대시보드\n5초마다 폴링", "#DDF7E8", "#1E7A4A")
    box(700, 540, 420, 130, "precheck.py\n설치 전 예방점검 → inspections", "#DCEBFF")
    arrow(270, 170, 270, 270)
    arrow(270, 420, 270, 540, "샘플")
    arrow(270, 670, 270, 780, "샘플+z")
    arrow(480, 345, 700, 345, "저장")
    arrow(480, 845, 700, 845, "알림")
    arrow(1340, 345, 1120, 345, "조회")
    arrow(1540, 420, 1540, 540, "JSON")
    arrow(910, 540, 910, 420, "점검 이력")
    im.save(path)


def page_deco(c, doc):
    c.saveState()
    c.setFont("K", 8)
    c.setFillColor(colors.HexColor(MUTED))
    c.drawString(18 * mm, 10 * mm, "mini-watchall 포트폴리오 · " + REPO)
    c.drawRightString(192 * mm, 10 * mm, f"{doc.page}")
    c.restoreState()


def crop_dashboard(src: Path, dst: Path) -> None:
    im = Image.open(src)
    im.crop((0, 0, im.width, 1000)).save(dst)


def main(shot: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    arch, dash = OUT / "arch.png", OUT / "dashboard.png"
    make_arch(arch)
    crop_dashboard(Path(shot), dash)
    doc = SimpleDocTemplate(str(OUT / "mini-watchall_포트폴리오.pdf"), pagesize=A4, leftMargin=18 * mm,
                            rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=18 * mm,
                            title="mini-watchall 포트폴리오", author="")
    st = []
    # ---- 1. 표지/개요
    st += [Spacer(1, 30 * mm), P("mini-watchall", "title"), P("서버·네트워크 통합 모니터링 프로젝트 포트폴리오", "sub"), Spacer(1, 6 * mm),
           P("지원 분야: IT 엔지니어(신입) · 네트워크 / 서버 / 쿠버네티스 / 보안", "sub"), Spacer(1, 4 * mm),
           P(f"저장소: {REPO}", "sub"), Spacer(1, 12 * mm)]
    st.append(table([
        ["한 줄 소개", "서버 자원과 네트워크 상태를 주기적으로 수집해 임계치 초과를 알리고 웹 대시보드로 보여 주는 모니터링 도구"],
        ["사용 언어", "Python(수집·알림·웹), Bash(리눅스 점검), YAML(쿠버네티스), SQL(SQLite), HTML/JavaScript(대시보드)"],
        ["핵심 기능", "서버 자원·TCP·HTTP·DNS 점검, 연속 N회 위반 알림, 웹훅, 자산·예방점검 이력, 통계 기반 이상 탐지"],
        ["검증", f"단위·통합 테스트 28개 통과, GitHub Actions 8개 작업 성공(커밋 {CODE_COMMIT})"],
        ["범위의 한계", "학습용 구현입니다. 고객망·운영 클러스터에서 돌려 본 것은 아니며, 와치텍 제품 기능을 재현한 것이 아닙니다."],
    ], [32, 138], header=False))
    st += [PageBreak()]
    # ---- 2. 왜 만들었나 / 직무 연결
    st += [P("1. 만든 이유와 직무 연결", "h1"),
           P("신입 IT 엔지니어 채용안내의 담당업무(구축·설치·초기 설정, 환경 점검, 유지보수·장애 대응, 고객 교육)와 자격요건"
             "(네트워크·서버·쿠버네티스·보안 중 1개 이상 기초 기술)을 작은 프로젝트로 직접 연습해 보려고 만들었습니다. "
             "회사소개서가 소개하는 통합 운영 관리 영역(서버·네트워크 관리, IT 자산 관리, 예방점검, 통합 대시보드, AIOps) 중 "
             "혼자 구현할 수 있는 기초 부분만 골랐습니다."),
           table([
               ["공고·소개서의 요구", "프로젝트에서 한 일", "근거(저장소)"],
               ["서버 기초", "CPU·메모리·디스크 수집, 임계치 알림, 리눅스 서버 점검 스크립트", "collectors.py, scripts/linux/server_check.sh"],
               ["네트워크 기초", "TCP 연결·지연, HTTP 상태·응답시간, DNS 조회 시간 점검", "collectors.py, tests/test_all.py"],
               ["쿠버네티스 기초", "Deployment·Service·ConfigMap·NetworkPolicy 작성, 임시 kind 클러스터 배포 확인", "k8s/, .github/workflows/ci.yml"],
               ["보안 기초", "기본 127.0.0.1 바인딩, SQL 바인딩, 경로 조작·XSS 방어, 비밀값 환경변수 분리, 비 root 컨테이너", "webapp.py, storage.py, k8s/20-deployment.yaml"],
               ["유지보수·장애 대응", "장애 3종 재현과 원인 분석·대응 절차서", "docs/RUNBOOK.md, scripts/fault_inject.py"],
               ["설치·초기 설정·고객 교육", "사전 환경 점검, 설치 가이드, 비전문가용 사용 안내", "scripts/precheck.py, docs/INSTALL.md, docs/CUSTOMER_GUIDE.md"],
               ["IT 자산·예방점검 (와치올 영역)", "감시 대상 자산 등록, 점검 이력 저장과 대시보드 표시", "storage.py(assets, inspections)"],
               ["AI 활용 / AIOps", "이동 윈도우 z-score 기반 이상 탐지(기초 통계, 머신러닝 아님)", "anomaly.py, tests/test_all.py"],
           ], [38, 78, 54]),
           Spacer(1, 3 * mm)]
    # ---- 3. 구조
    st += [P("2. 구조", "h1"), RLImage(str(arch), width=170 * mm, height=170 * mm * 1000 / 1800),
           P("그림 1. 한 주기: 수집 → (선택) z-score 추가 → SQLite 저장 → 알림 규칙 평가. 웹 서버는 저장소를 읽기만 합니다.", "cap"),
           P("설계에서 신경 쓴 점", "h2")]
    st += bullets([
        "<b>연속 N회 위반 후 알림(for_count)</b>: 일시적 스파이크마다 알리면 알림 피로가 생겨 진짜 장애를 놓칠 수 있습니다.",
        "<b>상태 기계로 중복 억제</b>: 장애가 길어져도 FIRING은 1번, 복구 RESOLVED도 1번만 통지합니다.",
        "<b>실패도 데이터</b>: 대상이 죽어도 예외로 끝내지 않고 up=0 을 저장해 그래프·알림·사후 분석에 씁니다.",
        "<b>ICMP ping 대신 TCP connect</b>: 관리자 권한이 필요 없고 실제 서비스 포트가 열려 있는지를 봅니다. 한계는 HTTP 점검으로 보완했습니다.",
        "<b>수집·저장·알림 분리</b>: 모듈이 Sample 만 주고받아 테스트가 쉽습니다. 저장소 교체 지점은 storage.py 한 곳입니다.",
    ])
    # ---- 4. 실행 화면
    st += [P("3. 실행 화면", "h1"), RLImage(str(dash), width=170 * mm, height=170 * mm * 1000 / 1280),
           P("그림 2. 대시보드 캡처(이 개발 PC에서 직접 실행). 장애 재현용 가짜 서비스를 멈췄다 켜서 FIRING→RESOLVED 가 "
             "기록된 상태이고, local 카드에 이상 탐지 지표(cpu_percent_zscore)가 함께 표시됩니다. "
             "닫힌 포트(59999)는 일부러 둔 예시용 장애 대상입니다.", "cap")]
    st += [P("장애 재현 시나리오(docs/RUNBOOK.md)", "h2")]
    st += bullets([
        "서비스 중단: 약 20초(2회 연속 실패) 뒤 service-down FIRING, 서비스가 살아나면 RESOLVED.",
        "CPU 부하·응답 지연: scripts/fault_inject.py 로 주입해 high-cpu·slow-response 알림을 확인.",
        "재현 환경은 localhost 이며, 실제 고객망(방화벽·프록시·다중 서버)에서의 검증은 하지 못했습니다.",
    ])
    st += [P("4. 직접 겪고 고친 문제", "h1"),
           table([
               ["문제", "원인", "해결"],
               ["서비스가 멈추면 slow-response 알림이 계속 FIRING 으로 남음", "다운된 대상은 latency_ms 가 측정되지 않아 '정상 복귀' 순간이 없음", "대상은 확인됐는데 지표만 없으면 RESOLVED 처리, 테스트 추가"],
               ["쿠버네티스 Pod 가 기동하지 못함", "Deployment 에 command 누락. YAML 구조 테스트로는 잡히지 않았음", "GitHub Actions 의 임시 kind 클러스터 배포에서 발견해 수정"],
               ["위반 2회 → 지표 소실 → 위반 1회가 '3회 연속'으로 합산될 위험", "지표가 사라질 때 연속 카운트를 초기화하지 않음", "대상은 확인됐는데 지표가 없으면 카운트 0 으로 초기화"],
               ["이상 탐지에서 급등이 이어지면 둘째 값부터 z 가 작아짐", "급등 값이 기준(평균)을 끌어올림", "z 가 큰 값은 기준 윈도우에 학습하지 않도록 변경(freeze_z)"],
           ], [56, 56, 58])]
    st += [PageBreak()]
    # ---- 5. 이상 탐지 & 검증
    st += [P("5. 이상 탐지(AI 활용 연습)", "h1"),
           P("고정 임계치만으로는 '평소보다 갑자기 튀는' 변화를 잡기 어려워, 지표별 최근 값의 평균·표준편차 대비 z-score 를 계산하는 "
             "기능을 추가했습니다. 결과는 <b>cpu_percent_zscore</b>, <b>latency_ms_zscore</b> 같은 새 지표로 만들어 기존 알림 규칙으로 평가하므로 "
             "알림 엔진을 바꾸지 않았습니다(cpu-anomaly, latency-anomaly 규칙)."),
           table([
               ["항목", "내용"],
               ["방식", "이동 윈도우(기본 30개) 평균·표준편차, 최소 10개가 쌓이면 판단 시작, 표준편차 하한(min_std)으로 사소한 변화 부풀림 방지"],
               ["테스트", "충분히 쌓이기 전 무출력 / 급등만 큰 z / 대상·지표별 분리 / 잘못된 설정 거부 / 급등 지속 시 기존 엔진이 FIRING (5개)"],
               ["솔직한 한계", "<b>머신러닝이 아니라 기초 통계</b>입니다. 와치텍이 소개하는 AIOps 의 예측·자동 대응은 구현하지 않았습니다. "
                          "재시작하면 기준이 초기화되고, 이상값은 학습하지 않으므로 영구적인 수준 변화는 계속 알림이 납니다."],
           ], [26, 144]),
           P("6. 검증 결과", "h1"),
           table([
               ["구분", "결과", "범위"],
               ["로컬 테스트", "28개 실행, 전부 통과 (Windows, Python 3.14)", "실제 로컬 TCP·HTTP 서버를 띄워 측정, 모킹 최소화"],
               ["GitHub Actions", f"커밋 {CODE_COMMIT} 에서 8개 작업 모두 성공", "tests(Python 3.10~3.14), bash(shellcheck+실행), docker, kubernetes(kind)"],
               ["Docker", "빌드 → 실행 → /healthz → UID 1000(비 root) → 인증 401/200 확인", "일회용 Ubuntu 러너"],
               ["Kubernetes", "kind 배포, Pod Ready, 자체 점검 up=1, NetworkPolicy 허용/차단과 정책 삭제 대조", "임시 kind 클러스터"],
           ], [30, 78, 62]),
           P(f"CI 실행 기록: {CI_RUN}", "cap"),
           P("7. 한계와 다음 단계", "h1")]
    st += bullets([
        "단일 호스트·단일 프로세스 구조이고 SQLite 라 대규모에는 맞지 않습니다. 대시보드 인증은 선택형 Basic 이며 HTTPS·계정 권한은 구현하지 않았습니다.",
        "토폴로지·트래픽 분석, 로그 수집(SIEM), 서비스 수준 관리 등 와치올의 나머지 영역은 구현하지 않았습니다.",
        "확장한다면: SNMP 수집, 다중 서버 에이전트, 알림 억제(점검 시간), HTTPS 와 사용자 권한, Prometheus 형식 제공 순으로 진행하겠습니다.",
        "운영 클러스터(EKS/GKE 등), Ingress, 영구 저장소, kindnet 외 CNI 에서의 동작은 검증하지 못했습니다.",
    ])
    doc.build(st, onFirstPage=page_deco, onLaterPages=page_deco)
    print("ok", OUT / "mini-watchall_포트폴리오.pdf")


if __name__ == "__main__":
    main(sys.argv[1])
