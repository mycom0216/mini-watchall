"""포트폴리오를 PPTX(편집 가능)와 HWPX(한글용 개방형 포맷)로도 만든다.

사용: python tools/build_portfolio_formats.py
전제: tools/build_portfolio.py 로 docs/portfolio/arch.png, dashboard.png 가 이미 만들어져 있어야 한다.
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

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "portfolio"
SKELETON = ROOT / "docs" / "deliverables" / "20261216_watchtek" / "assets" / "hwpx_skeleton.hwpx"
FONT = "맑은 고딕"
NAVY, BLUE, PALE, INK = RGBColor(0x15, 0x32, 0x4B), RGBColor(0x24, 0x77, 0xA8), RGBColor(0xEA, 0xF2, 0xF6), RGBColor(0x26, 0x37, 0x46)
REPO = "https://github.com/mycom0216/mini-watchall"
CI_RUN = "https://github.com/mycom0216/mini-watchall/actions/runs/49942754161"

# ---------------------------------------------------------------- 내용(PDF 와 동일한 사실)
SUMMARY = [
    ("한 줄 소개", "서버 자원과 네트워크 상태를 주기적으로 수집해 임계치 초과를 알리고 웹 대시보드로 보여 주는 모니터링 도구"),
    ("사용 언어", "Python(수집·알림·웹), Bash(리눅스 점검), YAML(쿠버네티스), SQL(SQLite), HTML/JavaScript(대시보드)"),
    ("핵심 기능", "서버 자원·TCP·HTTP·DNS 점검, 연속 N회 위반 알림, 웹훅, 자산·예방점검 이력, 통계 기반 이상 탐지"),
    ("검증", "단위·통합 테스트 28개 통과, GitHub Actions 8개 작업 성공(커밋 816e66d)"),
    ("범위의 한계", "학습용 구현입니다. 고객망·운영 클러스터에서 돌려 본 것은 아니며, 와치텍 제품 기능을 재현한 것이 아닙니다."),
]
MAPPING = [
    ["공고·소개서의 요구", "프로젝트에서 한 일", "근거(저장소)"],
    ["서버 기초", "CPU·메모리·디스크 수집, 임계치 알림, 리눅스 서버 점검 스크립트", "collectors.py, scripts/linux/server_check.sh"],
    ["네트워크 기초", "TCP 연결·지연, HTTP 상태·응답시간, DNS 조회 시간 점검", "collectors.py, tests/test_all.py"],
    ["쿠버네티스 기초", "Deployment·Service·ConfigMap·NetworkPolicy 작성, 임시 kind 클러스터 배포 확인", "k8s/, .github/workflows/ci.yml"],
    ["보안 기초", "기본 127.0.0.1 바인딩, SQL 바인딩, 경로 조작·XSS 방어, 비밀값 환경변수 분리, 비 root 컨테이너", "webapp.py, storage.py, k8s/20-deployment.yaml"],
    ["유지보수·장애 대응", "장애 3종 재현과 원인 분석·대응 절차서", "docs/RUNBOOK.md, scripts/fault_inject.py"],
    ["설치·초기 설정·고객 교육", "사전 환경 점검, 설치 가이드, 비전문가용 사용 안내", "scripts/precheck.py, docs/INSTALL.md, docs/CUSTOMER_GUIDE.md"],
    ["IT 자산·예방점검 (와치올 영역)", "감시 대상 자산 등록, 점검 이력 저장과 대시보드 표시", "storage.py(assets, inspections)"],
    ["AI 활용 / AIOps", "이동 윈도우 z-score 기반 이상 탐지(기초 통계, 머신러닝 아님)", "anomaly.py, tests/test_all.py"],
]
INTRO = ("신입 IT 엔지니어 채용안내의 담당업무(구축·설치·초기 설정, 환경 점검, 유지보수·장애 대응, 고객 교육)와 자격요건"
         "(네트워크·서버·쿠버네티스·보안 중 1개 이상 기초 기술)을 작은 프로젝트로 직접 연습해 보려고 만들었습니다. "
         "회사소개서가 소개하는 통합 운영 관리 영역 중 혼자 구현할 수 있는 기초 부분만 골랐습니다.")
DESIGN = [
    "연속 N회 위반 후 알림(for_count): 일시적 스파이크마다 알리면 알림 피로가 생겨 진짜 장애를 놓칠 수 있습니다.",
    "상태 기계로 중복 억제: 장애가 길어져도 FIRING은 1번, 복구 RESOLVED도 1번만 통지합니다.",
    "실패도 데이터: 대상이 죽어도 예외로 끝내지 않고 up=0 을 저장해 그래프·알림·사후 분석에 씁니다.",
    "ICMP ping 대신 TCP connect: 관리자 권한이 필요 없고 실제 서비스 포트가 열려 있는지를 봅니다. 한계는 HTTP 점검으로 보완했습니다.",
    "수집·저장·알림 분리: 모듈이 Sample 만 주고받아 테스트가 쉽습니다. 저장소 교체 지점은 storage.py 한 곳입니다.",
]
SCENARIO = [
    "서비스 중단: 약 20초(2회 연속 실패) 뒤 service-down FIRING, 서비스가 살아나면 RESOLVED.",
    "CPU 부하·응답 지연: scripts/fault_inject.py 로 주입해 high-cpu·slow-response 알림을 확인.",
    "재현 환경은 localhost 이며, 실제 고객망에서의 검증은 하지 못했습니다.",
]
CAPTION = ("대시보드 캡처(이 개발 PC에서 직접 실행). 장애 재현용 가짜 서비스를 멈췄다 켜서 FIRING→RESOLVED 가 기록된 상태이고, "
           "local 카드에 이상 탐지 지표(cpu_percent_zscore)가 함께 표시됩니다. 닫힌 포트(59999)는 일부러 둔 예시용 장애 대상입니다.")
PROBLEMS = [
    ["문제", "원인", "해결"],
    ["서비스가 멈추면 slow-response 알림이 계속 FIRING 으로 남음", "다운된 대상은 latency_ms 가 측정되지 않아 '정상 복귀' 순간이 없음", "대상은 확인됐는데 지표만 없으면 RESOLVED 처리, 테스트 추가"],
    ["쿠버네티스 Pod 가 기동하지 못함", "Deployment 에 command 누락. YAML 구조 테스트로는 잡히지 않았음", "GitHub Actions 의 임시 kind 클러스터 배포에서 발견해 수정"],
    ["위반 2회 → 지표 소실 → 위반 1회가 '3회 연속'으로 합산될 위험", "지표가 사라질 때 연속 카운트를 초기화하지 않음", "대상은 확인됐는데 지표가 없으면 카운트 0 으로 초기화"],
    ["이상 탐지에서 급등이 이어지면 둘째 값부터 z 가 작아짐", "급등 값이 기준(평균)을 끌어올림", "z 가 큰 값은 기준 윈도우에 학습하지 않도록 변경(freeze_z)"],
]
ANOMALY_INTRO = ("고정 임계치만으로는 '평소보다 갑자기 튀는' 변화를 잡기 어려워, 지표별 최근 값의 평균·표준편차 대비 z-score 를 계산하는 기능을 추가했습니다. "
                 "결과는 cpu_percent_zscore, latency_ms_zscore 같은 새 지표로 만들어 기존 알림 규칙으로 평가하므로 알림 엔진을 바꾸지 않았습니다.")
ANOMALY = [
    ["항목", "내용"],
    ["방식", "이동 윈도우(기본 30개) 평균·표준편차, 최소 10개가 쌓이면 판단 시작, 표준편차 하한(min_std)으로 사소한 변화 부풀림 방지"],
    ["테스트", "충분히 쌓이기 전 무출력 / 급등만 큰 z / 대상·지표별 분리 / 잘못된 설정 거부 / 급등 지속 시 기존 엔진이 FIRING (5개)"],
    ["솔직한 한계", "머신러닝이 아니라 기초 통계입니다. 와치텍이 소개하는 AIOps 의 예측·자동 대응은 구현하지 않았습니다. 재시작하면 기준이 초기화되고, 이상값은 학습하지 않으므로 영구적인 수준 변화는 계속 알림이 납니다."],
]
VERIFY = [
    ["구분", "결과", "범위"],
    ["로컬 테스트", "28개 실행, 전부 통과 (Windows, Python 3.14)", "실제 로컬 TCP·HTTP 서버를 띄워 측정, 모킹 최소화"],
    ["GitHub Actions", "커밋 816e66d 에서 8개 작업 모두 성공", "tests(Python 3.10~3.14), bash(shellcheck+실행), docker, kubernetes(kind)"],
    ["Docker", "빌드 → 실행 → /healthz → UID 1000(비 root) → 인증 401/200 확인", "일회용 Ubuntu 러너"],
    ["Kubernetes", "kind 배포, Pod Ready, 자체 점검 up=1, NetworkPolicy 허용/차단과 정책 삭제 대조", "임시 kind 클러스터"],
]
LIMITS = [
    "단일 호스트·단일 프로세스 구조이고 SQLite 라 대규모에는 맞지 않습니다. 대시보드 인증은 선택형 Basic 이며 HTTPS·계정 권한은 구현하지 않았습니다.",
    "토폴로지·트래픽 분석, 로그 수집(SIEM), 서비스 수준 관리 등 와치올의 나머지 영역은 구현하지 않았습니다.",
    "확장한다면: SNMP 수집, 다중 서버 에이전트, 알림 억제(점검 시간), HTTPS 와 사용자 권한, Prometheus 형식 제공 순으로 진행하겠습니다.",
    "운영 클러스터(EKS/GKE 등), Ingress, 영구 저장소, kindnet 외 CNI 에서의 동작은 검증하지 못했습니다.",
]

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


def build_pptx() -> Path:
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[6])
    add_text(s, 0.9, 1.2, 11, 1.0, "mini-watchall", 44, True, NAVY)
    add_text(s, 0.9, 2.3, 11, 0.6, "서버·네트워크 통합 모니터링 프로젝트 포트폴리오", 22, False, RGBColor(0x5C, 0x6B, 0x78))
    add_text(s, 0.9, 3.0, 11, 0.5, "지원 분야: IT 엔지니어(신입) · 네트워크 / 서버 / 쿠버네티스 / 보안", 16)
    add_text(s, 0.9, 3.5, 11, 0.5, "저장소: " + REPO, 14)
    add_table(s, [list(r) for r in SUMMARY], [2.0, 9.6], x=0.9, y=4.3, size=12, header=False)

    s = new_slide(prs, "1. 만든 이유와 직무 연결")
    add_text(s, 0.6, 1.1, 12.1, 1.0, INTRO, 13)
    add_table(s, MAPPING[:5], [3.0, 5.6, 3.5], y=2.2, size=11)
    s = new_slide(prs, "1. 만든 이유와 직무 연결 (이어서)")
    add_table(s, [MAPPING[0]] + MAPPING[5:], [3.0, 5.6, 3.5], y=1.4, size=11)

    s = new_slide(prs, "2. 구조")
    s.shapes.add_picture(str(OUT / "arch.png"), Inches(1.4), Inches(1.15), height=Inches(5.3))
    add_text(s, 0.6, 6.5, 12, 0.5, "한 주기: 수집 → (선택) z-score 추가 → SQLite 저장 → 알림 규칙 평가. 웹 서버는 저장소를 읽기만 합니다.", 12)

    s = new_slide(prs, "2. 설계에서 신경 쓴 점")
    add_bullets(s, 0.7, 1.4, 11.9, DESIGN, 16, 12)

    s = new_slide(prs, "3. 실행 화면")
    s.shapes.add_picture(str(OUT / "dashboard.png"), Inches(0.6), Inches(1.2), height=Inches(5.6))
    add_text(s, 7.2, 1.2, 5.6, 1.9, CAPTION, 11)
    add_text(s, 7.2, 3.2, 5.6, 0.4, "장애 재현 시나리오(docs/RUNBOOK.md)", 13, True, BLUE)
    add_bullets(s, 7.2, 3.6, 5.6, SCENARIO, 12, 6)

    s = new_slide(prs, "4. 직접 겪고 고친 문제")
    add_table(s, PROBLEMS, [4.1, 4.0, 4.0], y=1.4, size=12)

    s = new_slide(prs, "5. 이상 탐지(AI 활용 연습)")
    add_text(s, 0.6, 1.1, 12.1, 1.2, ANOMALY_INTRO, 13)
    add_table(s, ANOMALY, [2.0, 10.1], y=2.5, size=12)

    s = new_slide(prs, "6. 검증 결과")
    add_table(s, VERIFY, [2.0, 5.8, 4.3], y=1.4, size=12)
    add_text(s, 0.6, 5.2, 12, 0.4, "CI 실행 기록: " + CI_RUN, 11)

    s = new_slide(prs, "7. 한계와 다음 단계")
    add_bullets(s, 0.7, 1.4, 11.9, LIMITS, 16, 12)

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


def hwpx_blocks() -> list[tuple[str, str]]:
    b: list[tuple[str, str]] = [("title", "mini-watchall 포트폴리오"), ("subtitle", "서버·네트워크 통합 모니터링 프로젝트"),
                                ("body", "지원 분야: IT 엔지니어(신입) · 네트워크 / 서버 / 쿠버네티스 / 보안"), ("body", "저장소: " + REPO)]
    b += [("heading", "프로젝트 요약")]
    for k, v in SUMMARY:
        b += [("subheading", k), ("sub", v)]

    def tbl(rows):
        """표 한 행 = 굵은 제목 줄 하나 + 나머지 칸을 '머리글: 내용' 들여쓴 줄로."""
        head = rows[0]
        for r in rows[1:]:
            b.append(("subheading", r[0]))
            b.extend(("sub", f"{h}: {c}") for h, c in zip(head[1:], r[1:]))

    b += [("heading", "1. 만든 이유와 직무 연결"), ("body", INTRO)]
    tbl(MAPPING)
    b += [("heading", "2. 구조"), ("body", "한 주기: 수집 → (선택) z-score 추가 → SQLite 저장 → 알림 규칙 평가. 웹 서버는 저장소를 읽기만 합니다. (구조도는 PDF·PPTX 판에 있습니다.)"),
          ("subheading", "설계에서 신경 쓴 점")]
    b += [("bullet", t) for t in DESIGN]
    b += [("heading", "3. 실행 화면"), ("body", CAPTION + " (화면 이미지는 PDF·PPTX 판에 있습니다.)"), ("subheading", "장애 재현 시나리오")]
    b += [("bullet", t) for t in SCENARIO]
    b += [("heading", "4. 직접 겪고 고친 문제")]
    tbl(PROBLEMS)
    b += [("heading", "5. 이상 탐지(AI 활용 연습)"), ("body", ANOMALY_INTRO)]
    tbl(ANOMALY)
    b += [("heading", "6. 검증 결과")]
    tbl(VERIFY)
    b += [("body", "CI 실행 기록: " + CI_RUN), ("heading", "7. 한계와 다음 단계")]
    b += [("bullet", t) for t in LIMITS]
    return b


def build_hwpx() -> Path:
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
    for kind, text in hwpx_blocks():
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
    print(build_pptx())
    print(build_hwpx())
