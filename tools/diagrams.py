"""문서용 다이어그램(구조도·순서도·ERD)을 PNG 로 그리는 모듈.

[이 파일이 하는 일] matplotlib 로 박스와 화살표를 그려 docs/deliverables/img/*.png 를 만든다.
[입력] 없음 (좌표와 문구는 이 파일에 직접 정의)
[출력] PNG 이미지 5개 — arch / flow_main / flow_alert / flow_support / erd
[연결되는 파일] tools/build_docs.py 가 이 이미지를 PDF·PPTX 에 삽입한다.

왜 이미지로 그리는가: PDF 와 PPTX 두 형식에 똑같은 그림을 넣어야 하는데, 이미지(PNG)는
어디서나 동일하게 보이고 별도 그림 도구(Visio 등) 없이 코드로 재현할 수 있기 때문이다.

[좌표를 읽는 법 — 처음 보는 분을 위한 설명]
이 파일의 그림은 "가로 x, 세로 y" 숫자 좌표 위에 도형을 올려 그린다.
- 왼쪽 아래가 (0, 0) 이고, x 는 오른쪽으로, y 는 "위쪽"으로 커진다. (화면 좌표와 달리 위로 갈수록 큰 값이다.)
- _box(ax, 25, 85, 40, 10, ...) 는 "중심이 (25, 85)이고 가로 40, 세로 10 인 상자"라는 뜻이다.
- _arrow(ax, (25, 80), (25, 71)) 는 "(25, 80) 에서 (25, 71) 로 향하는 화살표"(아래쪽으로)라는 뜻이다.
숫자들은 눈으로 보며 조정한 값이라 "정답"이 있는 값이 아니다. 도형이 겹치지 않게 배치하려고 정했다.
"""
# 타입 힌트를 문자열처럼 미뤄 해석. (이 파일에서는 힌트를 거의 쓰지 않지만 다른 파일과 형식을 맞춘다.)
from __future__ import annotations

import os  # 폴더 만들기(os.makedirs)와 파일 경로 합치기(os.path.join)에 사용

import matplotlib  # 파이썬의 대표적인 그래프·그림 라이브러리. 여기서는 도형 그리기에 쓴다(pip install matplotlib).

matplotlib.use("Agg")  # 화면 창 없이 파일로만 그리는 백엔드 (서버·자동화 환경에서 필수). pyplot 을 불러오기 "전에" 지정해야 한다.
# 아래 import 들이 위의 matplotlib.use() 호출 뒤에 있어야 해서 일부러 순서를 어겼다. noqa: E402 는 "이 줄은 규칙 위반 경고를 무시"하라는 표시다.
import matplotlib.pyplot as plt  # noqa: E402  # pyplot: 그림(fig)과 좌표 영역(ax)을 만드는 인터페이스
from matplotlib import font_manager  # noqa: E402  # 글꼴을 등록·관리하는 도구
# patches = 도형 부품들. FancyArrowPatch(화살표), FancyBboxPatch(둥근 사각형), Polygon(다각형=마름모), Rectangle(사각형)
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Polygon, Rectangle  # noqa: E402

# 한글이 깨지지 않도록 Windows 기본 한글 글꼴(맑은 고딕)을 등록한다.
# (matplotlib 기본 글꼴에는 한글이 없어 그냥 쓰면 글자가 네모(□)로 나온다. 이 경로는 Windows 전용이라 다른 OS 에서는 바꿔야 한다.)
_FONT = "C:/Windows/Fonts/malgun.ttf"        # 보통 굵기
_FONT_BOLD = "C:/Windows/Fonts/malgunbd.ttf"  # 굵은 글씨
font_manager.fontManager.addfont(_FONT)
font_manager.fontManager.addfont(_FONT_BOLD)
plt.rcParams["font.family"] = "Malgun Gothic"   # rcParams = matplotlib 전체 기본 설정. 이후 모든 글자에 이 글꼴을 쓴다.
plt.rcParams["axes.unicode_minus"] = False  # 마이너스 기호가 네모로 깨지는 문제 방지

# 색상 팔레트 (문서 전체에서 같은 의미는 같은 색)
# "#dbeafe" 는 16진수 RGB 색 표기(빨강·초록·파랑을 각각 00~ff 로). 순서도 관례를 따라 모양과 색으로 도형의 뜻을 구분한다.
C_PROC = "#dbeafe"   # 처리(Process): 연한 파랑
C_DEC = "#fef3c7"    # 판단(Decision): 연한 노랑
C_TERM = "#dcfce7"   # 시작/끝(Terminator): 연한 초록
C_DATA = "#fce7f3"   # 데이터 저장소: 연한 분홍
C_EDGE = "#1e3a8a"   # 테두리/화살표: 진한 파랑


def _canvas(w: float, h: float):
    """가로 w, 세로 h(단위: 임의 좌표) 크기의 빈 도화지를 만든다.

    반환: (fig, ax). fig = 그림 전체(저장 단위), ax = 그 안의 좌표 영역(도형을 올리는 곳).
    함수 이름이 _ 로 시작하는 것은 "이 파일 안에서만 쓰는 도우미 함수"라는 파이썬 관례다.
    """
    # figsize 는 인치 단위. 좌표 w,h 를 14 로 나눈 크기로 잡고, dpi=200(인치당 200픽셀)으로 선명하게 저장한다.
    # 좌표 14 칸 = 1 인치. 도화지를 작게 잡을수록 같은 글자 크기(pt)가 그림 안에서 "상대적으로 크게" 보인다.
    # (처음에는 10칸=1인치였는데, 문서에 넣으려고 줄이면 글자가 너무 작아 읽을 수 없어서 PowerPoint 에서 확인 후 바꿨다.)
    fig, ax = plt.subplots(figsize=(w / 14, h / 14), dpi=200)
    ax.set_xlim(0, w)  # 가로 좌표 범위
    ax.set_ylim(0, h)  # 세로 좌표 범위
    ax.axis("off")     # 눈금과 테두리 숨김(순서도에는 필요 없다)
    ax.set_aspect("equal")  # 가로·세로 눈금 비율을 같게 해서 정사각형이 찌그러지지 않게 한다
    return fig, ax


def _box(ax, cx, cy, w, h, text, kind="proc", fs=9):
    """도형 하나를 중심(cx, cy)에 그린다. kind: proc(사각)/dec(마름모)/term(둥근)/data(분홍 사각).

    cx, cy : 도형 중심 좌표 / w, h : 가로·세로 크기 / text : 안에 쓸 글 / fs : 글자 크기(font size)
    순서도 규칙: 마름모 = "예/아니오 판단", 둥근 사각형 = 시작·끝, 사각형 = 처리, 분홍 = 데이터 저장.
    """
    if kind == "dec":
        # 마름모 = 위·오른쪽·아래·왼쪽 네 꼭짓점을 차례로 이은 다각형. (cx, cy + h/2) 는 "중심에서 위로 반 높이" 지점이다.
        ax.add_patch(Polygon([(cx, cy + h / 2), (cx + w / 2, cy), (cx, cy - h / 2), (cx - w / 2, cy)],
                             closed=True, fc=C_DEC, ec=C_EDGE, lw=1.2))  # fc=채움색, ec=테두리색, lw=선 굵기
    elif kind == "term":
        # 둥근 사각형: 좌표는 "왼쪽 아래 모서리" 기준이라 중심에서 반 너비·반 높이를 뺀다. 모서리 둥글기를 높이의 절반으로 해 알약 모양을 만든다.
        ax.add_patch(FancyBboxPatch((cx - w / 2, cy - h / 2), w, h, boxstyle="round,pad=0,rounding_size=%s" % (h / 2),
                                    fc=C_TERM, ec=C_EDGE, lw=1.2))
    else:
        color = C_DATA if kind == "data" else C_PROC  # "A if 조건 else B": 데이터면 분홍, 아니면 파랑
        ax.add_patch(Rectangle((cx - w / 2, cy - h / 2), w, h, fc=color, ec=C_EDGE, lw=1.2))
    # 글은 도형 중심에 가운데 정렬(ha=가로, va=세로)로 쓴다. linespacing=줄 간격 배율(여러 줄일 때 답답하지 않게).
    ax.text(cx, cy, text, ha="center", va="center", fontsize=fs, linespacing=1.3)


def _arrow(ax, p1, p2, label="", fs=8, rad=0.0):
    """p1 에서 p2 로 화살표를 그린다. label 은 화살표 중간에 붙는 글(예: 예/아니오).

    p1, p2 : (x, y) 좌표 쌍 / rad : 0 이면 직선, 0 이 아니면 그 정도로 휜 곡선(다른 도형을 피해 갈 때 사용).
    """
    ax.add_patch(FancyArrowPatch(p1, p2, arrowstyle="-|>", mutation_scale=12, color=C_EDGE, lw=1.2,
                                 connectionstyle=f"arc3,rad={rad}"))  # "-|>" = 끝에 채워진 화살촉, arc3 = 곡선 방식
    if label:
        # 글은 화살표 중간점(두 점의 평균)에서 오른쪽·위로 2만큼 띄워 선과 겹치지 않게 한다. 빨간 굵은 글씨로 눈에 띄게 한다.
        ax.text((p1[0] + p2[0]) / 2 + 2, (p1[1] + p2[1]) / 2 + 2, label, fontsize=fs, color="#b91c1c", fontweight="bold")


def _poly(ax, pts, label="", fs=8, label_at=0):
    """꺾인 선: pts 의 점들을 선으로 잇고 마지막 구간에만 화살촉을 단다(다른 도형을 피해 돌아가는 연결선용).

    pts : 지나갈 점들의 목록 / label_at : 라벨을 붙일 구간 번호(0 = 첫 구간)
    """
    # zip(pts[:-2], pts[1:-1]) = 마지막 구간을 뺀 "앞쪽 구간들"의 (시작점, 끝점) 쌍. 이 구간들은 화살촉 없이 선만 긋는다.
    for a, b in zip(pts[:-2], pts[1:-1]):
        ax.plot([a[0], b[0]], [a[1], b[1]], color=C_EDGE, lw=1.2)
    _arrow(ax, pts[-2], pts[-1])  # 마지막 구간은 화살표로(방향을 보여 준다)
    if label:
        a, b = pts[label_at], pts[label_at + 1]
        ax.text((a[0] + b[0]) / 2 + 2, (a[1] + b[1]) / 2 + 2, label, fontsize=fs, color="#b91c1c", fontweight="bold")


def _save(fig, outdir, name):
    """그림을 outdir/name 으로 PNG 저장하고 경로를 돌려준다. 저장 후 fig 를 닫아 메모리를 반납한다."""
    path = os.path.join(outdir, name)
    # bbox_inches="tight": 그림 바깥의 쓸데없는 여백을 잘라낸다. facecolor="white": 배경을 흰색으로(투명이면 PPTX 에서 검게 보일 수 있다).
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)  # 닫지 않으면 그림이 계속 메모리에 쌓인다(5장이라 문제는 작지만 좋은 습관)
    return path


# ---------------------------------------------------------------------------
def arch(outdir):
    """시스템 구성도: 수집 스레드 → SQLite → 웹 서버 → 브라우저."""
    fig, ax = _canvas(160, 100)
    # 왼쪽 열: 설정 → 수집 스레드 → 알림 엔진 / 가운데 열: DB, 웹훅 / 오른쪽 열: 웹 서버, 브라우저, 점검 대상
    _box(ax, 25, 85, 40, 10, "config.json\n(대상·규칙)", "data")
    _box(ax, 25, 62, 44, 18, "수집 스레드 (__main__.py)\ncollectors.py 측정\n→ 저장 → 알림 평가", "proc")
    _box(ax, 25, 33, 44, 14, "alerts.py\n임계치 규칙·상태 기계", "proc")
    _box(ax, 80, 62, 36, 18, "SQLite (storage.py)\nmetrics · alerts\nassets · inspections", "data")
    _box(ax, 80, 33, 36, 14, "웹훅 (선택)\nSlack/Teams 호환", "proc")
    _box(ax, 128, 62, 38, 18, "웹 서버 (webapp.py)\nJSON API + 정적 HTML", "proc")
    _box(ax, 128, 33, 38, 14, "브라우저 대시보드\n(5초마다 폴링)", "term")
    _box(ax, 128, 88, 38, 10, "대상: 서버 자원 · TCP\nHTTP · DNS", "term", 8)
    _box(ax, 80, 12, 44, 10, "precheck.py → inspections (예방점검)", "proc", 8)
    # 화살표: 각 좌표는 위 상자들의 가장자리에 맞춰 정했다(상자 안으로 파고들지 않게).
    _arrow(ax, (25, 80), (25, 71))
    _arrow(ax, (25, 53), (25, 40))
    _arrow(ax, (47, 62), (62, 62), "저장")
    _arrow(ax, (47, 33), (62, 33), "알림")
    _arrow(ax, (110, 62), (80 + 18, 62))  # DB 오른쪽 가장자리(80+18)로 향하는 화살표: 웹 서버가 DB 를 "읽는다"
    _arrow(ax, (128, 53), (128, 40), "JSON")
    _arrow(ax, (128, 83), (47, 66), "측정", rad=0.18)  # 점검 대상 → 수집 스레드. 가운데 상자를 피하도록 살짝 휘게(rad) 그림
    # precheck → SQLite: 웹훅 상자(x 62~98)를 관통하지 않도록, 웹훅 상자와 브라우저 상자(x 109~) 사이의 빈 틈(x=106)을 타고 올라간다.
    _poly(ax, [(102, 12), (106, 12), (106, 56), (98, 56)])
    return _save(fig, outdir, "arch.png")


def flow_main(outdir):
    """순서도 1: 수집 주기 전체 흐름 (__main__.py collect_loop)."""
    fig, ax = _canvas(120, 200)
    # 위에서 아래로 흐르는 한 줄 구조. y 좌표가 192 → 8 로 내려간다(위쪽이 큰 값).
    _box(ax, 60, 192, 40, 9, "시작 (python -m miniwatch)", "term")
    _box(ax, 60, 174, 56, 10, "config.json 읽기 · DB 열기 · 자산 등록", "proc")
    _box(ax, 60, 156, 56, 10, "수집 스레드 + 웹 서버 시작", "proc")
    _box(ax, 60, 138, 56, 10, "서버 자원·TCP·HTTP·DNS 점검 수행", "proc")
    _box(ax, 60, 120, 56, 10, "측정값(Sample)을 DB 에 저장", "data")
    _box(ax, 60, 100, 56, 14, "상태가 바뀐 규칙이 있는가?", "dec")
    _box(ax, 100, 80, 36, 10, "알림 이력 기록\n+ 로그 + 웹훅", "proc", 8)
    _box(ax, 60, 62, 56, 14, "마지막 정리 후 1시간 지났는가?", "dec")
    _box(ax, 100, 44, 36, 10, "보관기간 지난\n측정값 삭제", "proc", 8)
    _box(ax, 60, 26, 56, 10, "남은 시간만큼 대기 (interval_sec)", "proc")
    _box(ax, 60, 8, 40, 9, "Ctrl+C → 종료", "term")
    # 위쪽 직선 구간: (시작점, 끝점) 쌍을 목록으로 만들어 반복문으로 한꺼번에 그린다(같은 모양 코드를 반복하지 않으려고).
    for a, b in [((60, 187), (60, 179)), ((60, 169), (60, 161)), ((60, 151), (60, 143)),
                 ((60, 133), (60, 125)), ((60, 115), (60, 107))]:
        _arrow(ax, a, b)
    _arrow(ax, (88, 100), (100, 85), "예")        # 판단 1 의 "예" 갈래 → 알림 기록
    _arrow(ax, (60, 93), (60, 69), "아니오")      # 판단 1 의 "아니오" 갈래 → 다음 판단으로 곧장
    _arrow(ax, (100, 75), (80, 65), rad=-0.2)    # 알림 기록 후 두 번째 판단으로 합류(곡선)
    _arrow(ax, (88, 62), (100, 49), "예")
    _arrow(ax, (60, 55), (60, 31), "아니오")
    _arrow(ax, (100, 39), (80, 28), rad=-0.2)
    _arrow(ax, (60, 21), (60, 13))
    ax.text(63, 16.5, "종료 신호", fontsize=8, color="#b91c1c", fontweight="bold")   # 상자 가장자리와 겹치지 않게 화살표 오른쪽에 직접 쓴다
    # 왼쪽으로 돌아 올라가는 꺾인 화살표 = "다음 주기": 대기가 끝나면 다시 '점검 수행' 단계로 되돌아간다(반복문 표현).
    _poly(ax, [(32, 26), (14, 26), (14, 138), (32, 138)], "다음 주기", label_at=1)
    return _save(fig, outdir, "flow_main.png")


def flow_alert(outdir):
    """순서도 2: 알림 상태 기계 (alerts.py evaluate)."""
    fig, ax = _canvas(160, 150)
    # 왼쪽 열 = "정상 값" 경로, 오른쪽 열 = "위반" 경로. alerts.py 의 if/else 구조와 같은 모양이다.
    _box(ax, 40, 142, 50, 9, "측정값 1건 (규칙·대상)", "term")
    _box(ax, 40, 122, 50, 14, "규칙을 위반했는가?\n(예: cpu > 85)", "dec")
    _box(ax, 105, 122, 40, 10, "연속 위반 횟수 +1", "proc", 8)
    _box(ax, 105, 100, 44, 14, "횟수 ≥ for_count\n이고 FIRING 아님?", "dec", 8)
    _box(ax, 105, 76, 40, 10, "FIRING 이벤트 발생", "proc", 8)
    _box(ax, 40, 100, 40, 10, "연속 횟수를 0 으로", "proc", 8)
    _box(ax, 40, 78, 44, 14, "이미 FIRING 이었는가?", "dec", 8)
    _box(ax, 40, 54, 40, 10, "RESOLVED 이벤트 발생", "proc", 8)
    _box(ax, 105, 40, 44, 14, "FIRING 중인데 지표가\n사라졌고 대상은 확인됨?", "dec", 7)
    _box(ax, 105, 16, 40, 10, "RESOLVED (지표 소실)", "proc", 8)
    _box(ax, 50, 8, 50, 9, "다음 측정값으로", "term")
    _arrow(ax, (40, 137), (40, 129))
    _arrow(ax, (65, 122), (85, 122), "예")
    _arrow(ax, (40, 115), (40, 105), "아니오")
    _arrow(ax, (105, 117), (105, 107))
    _arrow(ax, (105, 93), (105, 81), "예")
    _arrow(ax, (40, 95), (40, 85))
    _arrow(ax, (40, 71), (40, 59), "예")
    _poly(ax, [(18, 78), (8, 78), (8, 8), (25, 8)], "아니오", label_at=0)  # "이미 FIRING 이었나?" 의 아니오 → 맨 아래로 돌아감
    _poly(ax, [(127, 100), (150, 100), (150, 8), (75, 8)], "아니오(유지·무알림)", label_at=1)  # 아직 횟수 부족/이미 FIRING 이면 아무 이벤트 없이 끝
    _arrow(ax, (105, 71), (105, 47))
    _arrow(ax, (105, 33), (105, 21), "예")
    # "아니오" 갈래: 화살촉 없는 짧은 선 + 글자. (예전 코드의 `... if False else ...` 불필요한 분기를 정리했다. 동작은 같다.)
    ax.plot([127, 150], [40, 40], color=C_EDGE, lw=1.2)
    ax.text(129, 42, "아니오", fontsize=8, color="#b91c1c", fontweight="bold")
    _arrow(ax, (40, 49), (40, 12.5))
    _arrow(ax, (85, 16), (72, 12.5))
    return _save(fig, outdir, "flow_alert.png")


def flow_support(outdir):
    """순서도 3: 현장 기술지원 업무 흐름 (공고의 담당 업무 ①~⑤)."""
    fig, ax = _canvas(170, 120)
    xs = [18, 51, 85, 119, 152]  # 다섯 상자의 가로 중심 좌표(같은 높이에 가로로 나란히)
    labels = ["① 요구사항 분석\n구축 방향 협의\n(INSTALL 0장)", "② 납품·설치\n초기 설정\n(INSTALL 2장)",
              "③ 환경 점검\n기술 검토\n(precheck.py)", "④ 유지보수\n정기점검·장애 대응\n(RUNBOOK)",
              "⑤ 문의 대응\n고객 교육\n(CUSTOMER_GUIDE)"]
    for x, t in zip(xs, labels):  # zip = 두 목록을 짝지어 (좌표, 글) 한 쌍씩 꺼낸다
        _box(ax, x, 80, 28, 22, t, "proc", 8)
    for a, b in zip(xs, xs[1:]):  # xs[1:] = 첫 원소를 뺀 목록 → (1번,2번), (2번,3번)... 이웃한 상자끼리 화살표로 잇는다
        _arrow(ax, (a + 14, 80), (b - 14, 80))  # 14 = 상자 너비(28)의 절반: 오른쪽 가장자리 → 다음 상자 왼쪽 가장자리
    # 마름모는 가장자리 쪽 폭이 좁아 글이 삐져나오기 쉽다 → 마름모를 크게(96×26) 하고 글을 3줄로 짧게 나눠 안에 들어가게 한다.
    _box(ax, 85, 38, 96, 26, "장애 발생?\n→ 대시보드 알림 확인 → 지표 대조\n→ 원인 범위 좁힘 → 조치 → RESOLVED 확인", "dec", 8)
    _arrow(ax, (119, 69), (104, 46))   # ④ 유지보수 상자에서 마름모 오른쪽 위 가장자리로
    _arrow(ax, (85, 25), (85, 15), "기록·보고")
    _box(ax, 85, 10, 40, 9, "고객 보고 · 재발 방지", "term", 8)
    return _save(fig, outdir, "flow_support.png")


def erd(outdir):
    """ERD: assets / metrics / alerts / inspections 네 테이블과 관계.

    ERD(Entity Relationship Diagram, 개체-관계 다이어그램) = 데이터베이스의 표(테이블)와 표 사이의 관계를 그린 그림.
    PK(Primary Key) = 행을 구분하는 고유 키, FK(Foreign Key) = 다른 표의 PK 를 가리키는 칸.
    """
    fig, ax = _canvas(170, 110)

    def table(x, y, name, cols, w=44, color="#e0f2fe"):
        """표 모양 엔터티를 그린다. cols: [(칼럼명, 타입, 키표시)]. 왼쪽 위 모서리가 (x, y).

        함수 안에 함수를 둔 이유: ax 를 매번 넘기지 않아도 바깥 함수의 변수(ax)를 그대로 쓸 수 있어서(클로저).
        높이는 "제목줄 8 + 칼럼 하나당 6" 으로 계산해 칼럼 수에 맞춰 자동으로 커진다.
        """
        h = 8 + 6 * len(cols)
        ax.add_patch(Rectangle((x, y - h), w, h, fc="white", ec=C_EDGE, lw=1.3))   # 표 바깥 테두리(흰 바탕)
        ax.add_patch(Rectangle((x, y - 8), w, 8, fc=color, ec=C_EDGE, lw=1.3))     # 맨 위 제목줄(색칠)
        ax.text(x + w / 2, y - 4, name, ha="center", va="center", fontsize=10, fontweight="bold")
        for i, (c, t, k) in enumerate(cols):  # enumerate = 번호(i)와 값(칼럼 정보)을 함께 꺼낸다. (c, t, k) 로 한 번에 풀어 받는다.
            yy = y - 8 - 6 * (i + 0.5)  # i 번째 칼럼 줄의 세로 중앙
            # f"{k:<3}{c}" : 키 표시(PK/FK*)를 3칸 폭 왼쪽 정렬로 쓰고 칼럼명을 붙인다. 키 칸은 굵게 표시한다.
            ax.text(x + 2, yy, f"{k:<3}{c}", fontsize=8, va="center", fontweight="bold" if k else "normal")
            ax.text(x + w - 2, yy, t, fontsize=8, va="center", ha="right", color="#475569")  # 타입은 오른쪽 끝에 회색으로
        return (x, y, w, h)

    # 칼럼 정의는 miniwatch/storage.py 의 _SCHEMA 와 반드시 같아야 한다(문서와 코드가 어긋나지 않게).
    table(4, 104, "assets (감시 대상)", [("target", "TEXT", "PK"), ("kind", "TEXT", ""),
                                       ("description", "TEXT", ""), ("registered_ts", "REAL", "")])
    table(62, 104, "metrics (측정값)", [("ts", "REAL", ""), ("target", "TEXT", "FK*"), ("name", "TEXT", ""),
                                      ("value", "REAL", "")], color="#dcfce7")
    table(62, 56, "alerts (알림 이력)", [("id", "INTEGER", "PK"), ("ts", "REAL", ""), ("rule", "TEXT", ""),
                                       ("target", "TEXT", "FK*"), ("state", "TEXT", ""),
                                       ("severity", "TEXT", ""), ("message", "TEXT", "")], color="#fee2e2")
    table(118, 104, "inspections (예방점검)", [("id", "INTEGER", "PK"), ("ts", "REAL", ""), ("run_id", "TEXT", ""),
                                             ("item", "TEXT", ""), ("level", "TEXT", ""),
                                             ("detail", "TEXT", "")], color="#fef3c7")
    # 관계선: assets 1 ── N metrics, assets 1 ── N alerts (논리적 관계)
    # "1 : N" = assets 한 줄에 metrics/alerts 여러 줄이 대응한다는 뜻(한 대상에 측정값·알림이 여러 개).
    _arrow(ax, (48, 87), (62, 87))
    ax.text(49, 89, "1", fontsize=9, fontweight="bold")
    ax.text(57, 89, "N", fontsize=9, fontweight="bold")
    _poly(ax, [(26, 72), (26, 27), (62, 27)])  # assets 아래로 내려와 alerts 로 꺾여 들어가는 선(metrics 표를 피해 돌아간다)
    ax.text(28, 68, "1", fontsize=9, fontweight="bold")
    ax.text(55, 29, "N", fontsize=9, fontweight="bold")
    # 각주는 alerts 표(x 62 이상)와 겹치지 않도록 왼쪽 영역(x 4~58)에 맞게 짧은 줄로 나눠 쓴다.
    ax.text(4, 22, "* FK* = 논리적 외래키\n  (SQLite FOREIGN KEY 제약은 걸지 않음:\n  대상이 삭제·변경돼도 과거 측정·알림\n  이력을 보존하기 위함)\n* inspections 는 다른 테이블과 독립.",
            fontsize=8, color="#475569", va="top", linespacing=1.4)
    return _save(fig, outdir, "erd.png")


def build_all(outdir):
    """그림 5장을 모두 그려 {함수이름: 파일경로} 사전으로 돌려준다. (예: {"arch": ".../arch.png", ...})

    이 사전의 키(arch, flow_main ...)가 content.py 의 ("img", "키", ...) 블록과 연결된다.
    """
    os.makedirs(outdir, exist_ok=True)  # 폴더가 없으면 만든다(이미 있어도 오류 없음: exist_ok=True)
    # {키: 값 for ...} = 사전 컴프리헨션. f.__name__ 은 함수의 이름 문자열("arch" 등)이다.
    return {f.__name__: f(outdir) for f in (arch, flow_main, flow_alert, flow_support, erd)}


# 이 파일을 직접 실행했을 때만 그림을 그린다(다른 파일이 import 할 때는 실행되지 않는 파이썬 관용구).
if __name__ == "__main__":
    print(build_all("docs/deliverables/img"))
